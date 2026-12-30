"""Real processes: the installed command, and MCP clients over stdio."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, StdioServerParameters

COMMAND = str(Path(sys.executable).with_name("devbrain"))


def cli(directory: Path, *args: str, code: int = 0) -> str:
    result = subprocess.run(
        [COMMAND, "-C", str(directory), *args],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
    )
    assert result.returncode == code, result.stderr
    return result.stdout if code == 0 else result.stderr


def server(directory: Path) -> StdioServerParameters:
    env = {"DEVBRAIN_HOME": os.environ["DEVBRAIN_HOME"], "PATH": os.environ["PATH"]}
    return StdioServerParameters(command=COMMAND, args=["-C", str(directory), "serve"], env=env)


async def call(client: Client, tool: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return dict(result.structured_content or {})


@pytest.fixture
def project(tmp_path: Path) -> Path:
    directory = tmp_path / "project"
    directory.mkdir()
    cli(directory, "init")
    return directory


async def test_decision_survives_a_server_restart(project: Path) -> None:
    async with Client(server(project)) as client:
        saved = await call(
            client, "save_decision", title="Navigation", decision="FlowStacks", reason="Flows"
        )
    async with Client(server(project)) as client:
        found = await call(client, "get_decisions")
    assert [item["id"] for item in found["results"]] == [saved["id"]]


async def test_two_running_clients_share_knowledge(project: Path) -> None:
    async with Client(server(project)) as first, Client(server(project)) as second:
        saved = await call(first, "save_memory", title="Cache", content="Use Redis")
        seen = await call(second, "get_memory", memory_id=saved["id"])
        mine = await call(first, "get_memory", memory_id=saved["id"])
    assert seen == mine
    assert json.loads(cli(project, "--json", "search", "redis"))[0]["id"] == saved["id"]


async def test_uninitialized_project_gives_advice_and_recovers(tmp_path: Path) -> None:
    async with Client(server(tmp_path)) as client:
        result = await client.call_tool("list_memories", {})
        assert result.is_error
        assert "devbrain init" in str(result.content)
        cli(tmp_path, "init")
        assert await call(client, "list_memories")


def test_cli_life_of_a_memory(project: Path) -> None:
    created = json.loads(cli(project, "--json", "remember", "Use MVVM", "--type", "architecture"))
    memory_id = created["id"]
    assert created["verified"]
    assert "Use MVVM" in cli(project, "recall", "mvvm")
    assert memory_id in cli(project, "list", "--type", "architecture")
    assert "Use MVVM" in cli(project, "context", "mvvm screens", "--budget", "1000")
    assert "--yes" in cli(project, "update", memory_id, "--content", "Use TCA", code=6)
    cli(project, "update", memory_id, "--content", "Use TCA", "--yes")
    cli(project, "verify", memory_id)
    history = json.loads(cli(project, "--json", "show", memory_id, "--history"))["history"]
    assert [item["change"] for item in history] == ["created", "updated", "verified"]
    cli(project, "archive", memory_id, "--yes")
    assert "Nothing found" in cli(project, "search", "tca")
    assert "--yes" in cli(project, "delete", memory_id, "--permanent", code=6)
    cli(project, "delete", memory_id, "--permanent", "--yes")
    cli(project, "show", memory_id, code=4)


def test_cli_exit_codes(project: Path, tmp_path: Path) -> None:
    assert "devbrain init" in cli(tmp_path, "status", code=3)
    cli(project, "remember", " ", code=1)
    cli(project, "list", "--type", "nonsense", code=2)
    assert json.loads(cli(project, "--json", "status"))["memories"] == {}
    assert list(project.iterdir()) == []


def test_cli_extract_previews_then_saves_once(project: Path) -> None:
    document = project / "NOTES.md"
    document.write_text("# App\n## Constraints\niOS 16\n")
    assert "constraint" in cli(project, "extract", str(document))
    assert "Nothing found" in cli(project, "list")
    for _ in range(2):
        cli(project, "extract", str(document), "--save")
    [row] = json.loads(cli(project, "--json", "list"))
    assert (row["status"], row["verified"]) == ("candidate", False)
    cli(project, "verify", row["id"])
    document.unlink()
    assert row["id"] in cli(project, "stale", "--check")


def run_hook(directory: Path, stdin: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [COMMAND, "hook", "session-start"],
        cwd=directory,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_session_hook_prints_context_and_never_fails(project: Path, tmp_path: Path) -> None:
    payload = json.dumps({"hook_event_name": "SessionStart", "cwd": str(project)})
    assert run_hook(tmp_path, payload).stdout == ""
    cli(project, "remember", "iOS 16 or later", "--type", "constraint")
    output = json.loads(run_hook(tmp_path, payload).stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    assert "iOS 16 or later" in output["additionalContext"]
    for stdin in ("", "not json", "[]", '{"cwd": "/missing"}'):
        result = run_hook(tmp_path, stdin)
        assert (result.returncode, result.stdout) == (0, "")


def test_cli_connects_and_disconnects_an_agent(project: Path) -> None:
    assert "+" in cli(project, "integrations", "install", "claude", "--dry-run")
    assert list(project.iterdir()) == []
    assert "--yes" in cli(project, "integrations", "install", "claude", code=6)
    cli(project, "integrations", "install", "claude", "--yes")
    server = json.loads((project / ".mcp.json").read_text())["mcpServers"]["devbrain"]
    assert server["args"] == ["--home", os.environ["DEVBRAIN_HOME"], "serve"]
    assert "claude   installed" in cli(project, "integrations", "list")
    cli(project, "integrations", "uninstall", "claude", "--yes")
    assert list(project.iterdir()) == []
    cli(project, "integrations", "install", "emacs", code=1)


def test_worker_runs_once_and_stops_on_request(project: Path) -> None:
    assert "check_files: 0 marked stale" in cli(project, "worker", "--once")
    assert "done" in cli(project, "jobs")
    process = subprocess.Popen(
        [COMMAND, "-C", str(project), "worker"], stderr=subprocess.PIPE, text=True
    )
    try:
        assert process.stderr is not None
        assert "background" in process.stderr.readline()
        process.terminate()
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()
        process.communicate()


async def test_server_does_background_work_when_enabled(project: Path) -> None:
    (project / "README.md").write_text("## Constraints\niOS 16\n")
    (project / ".devbrain").mkdir()
    (project / ".devbrain" / "config.toml").write_text(
        "[worker]\nenabled = true\n[memory]\nauto_extract = true\n"
    )
    async with Client(server(project)) as client:
        for _ in range(50):
            found = await call(client, "search_memory", query="iOS")
            if found["results"]:
                break
            await asyncio.sleep(0.1)
    assert found["results"][0]["content"] == "iOS 16"


def test_data_commands(project: Path, tmp_path: Path) -> None:
    cli(project, "remember", "Use FlowStacks", "--type", "decision")
    backup, export = tmp_path / "copy.db", tmp_path / "export.json"
    cli(project, "backup", "-o", str(backup))
    cli(project, "export", "-o", str(export))
    assert "already exists" in cli(project, "export", "-o", str(export), code=1)
    assert "### Use FlowStacks" in cli(project, "export", "--format", "markdown")
    other = tmp_path / "other"
    other.mkdir()
    cli(other, "init")
    assert "1 added" in cli(other, "import", str(export))
    assert json.loads(cli(other, "--json", "stats"))["by_status"] == {"candidate": 1}
    assert "--yes" in cli(project, "restore", str(backup), code=6)
    assert "Restored" in cli(project, "restore", str(backup), "--yes")
    assert "Indexed 1" in cli(project, "reindex")
    checks = json.loads(cli(project, "--json", "doctor"))
    assert all(check["ok"] for check in checks)
    (tmp_path / "plain").mkdir()
    cli(tmp_path / "plain", "doctor", code=1)


@pytest.mark.parametrize("form", ["markdown", "json"])
def test_eval_reports_in_both_formats(tmp_path: Path, form: str) -> None:
    report = cli(tmp_path, "eval", "--scale", "100", "--format", form)
    if form == "json":
        assert json.loads(report)["latency"]
    else:
        assert "## Retrieval" in report


def test_verbose_shows_the_trace_of_an_error(project: Path) -> None:
    assert "Traceback" not in cli(project, "show", "missing", code=4)
    trace = cli(project, "--verbose", "show", "missing", code=4)
    assert "Traceback" in trace
    assert "memory.db" in trace


def test_upkeep_commands(project: Path) -> None:
    def remember(text: str, *options: str) -> str:
        return str(json.loads(cli(project, "--json", "remember", text, *options))["id"])

    first = remember("Use FlowStacks for navigation", "--expires", "2999-01-01")
    second = remember("FlowStacks for navigation", "--tag", "ui")
    assert "Expires: 2999-01-01" in cli(project, "show", first)
    assert "--yes" in cli(project, "merge", first, second, code=6)
    assert "is merged into" in cli(project, "merge", first, second, "--yes")
    assert json.loads(cli(project, "--json", "show", first))["tags"] == ["ui"]
    assert "future" in cli(project, "remember", "x", "--expires", "2001-01-01", code=1)
    assert "Nothing to clean up" in cli(project, "cleanup")
    assert "--commits" in cli(project, "extract", code=1)
    assert "Nothing found" in cli(project, "extract", "--commits", "5")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_review_in_a_terminal(project: Path) -> None:
    import pty

    for text in ("Use Redis for sessions", "Prefer actors", "Colours follow the theme"):
        cli(project, "remember", text, "--source", "agent_generated")
    listed = json.loads(cli(project, "--json", "review"))
    assert len(listed) == 3
    assert listed[0]["id"] in cli(project, "review")

    keyboard, terminal = pty.openpty()
    try:
        os.write(keyboard, b"v\na\n\n")
        result = subprocess.run(
            [COMMAND, "-C", str(project), "review"],
            stdin=terminal,
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        os.close(keyboard)
        os.close(terminal)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1 verified, 1 archived, 1 left"
    assert "[3/3]" in result.stderr
    assert [item["id"] for item in json.loads(cli(project, "--json", "review"))] == [
        listed[2]["id"]
    ]


def test_commands_accept_shortened_ids(project: Path) -> None:
    def remember(text: str) -> str:
        return str(json.loads(cli(project, "--json", "remember", text))["id"])

    (project / "a.py").write_text("x")
    first, second = remember("Use Redis for sessions"), remember("Colours follow the theme")
    third = json.loads(cli(project, "--json", "remember", "Limits", "--file", "a.py"))["id"]
    (project / "a.py").unlink()
    assert "file is gone: a.py" in cli(project, "stale", "--check")
    assert "file is gone: a.py" in cli(project, "show", third[:8])
    assert f"Verified {third}" in cli(project, "verify", third[:8])
    assert "Nothing found" in cli(project, "stale")
    cli(project, "update", first[:8], "--tag", "cache", "--yes")
    assert "Saved" in cli(project, "link", first[:8], "related_to", second[:8])
    assert first in cli(project, "supersede", first[:8], second[:8], "--yes")
    assert "full ID" in cli(project, "delete", second[:8], "--permanent", "--yes", code=1)
    assert second in cli(project, "delete", second[:8], "--yes")
    assert third in cli(project, "archive", third[:8], "--yes")
    assert "no memory" in cli(project, "show", "ffffffff-none", code=4)
