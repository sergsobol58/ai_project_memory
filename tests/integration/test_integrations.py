import json
import stat
import tomllib
from pathlib import Path

import pytest
from mcp import Client

from devbrain.application.integrations import InstallState, IntegrationService, Launch
from devbrain.application.memories import NewMemory
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import StorageError, ValidationError
from devbrain.domain.memory import MemoryType, SourceType
from devbrain.integrations import INTEGRATIONS
from devbrain.presentation.mcp import create_server

LAUNCH = Launch("/opt/my tools/devbrain", ("--home", "/data/мозок"))
AGENTS = sorted(INTEGRATIONS)


@pytest.fixture
def root(workspace: Workspace) -> Path:
    return workspace.project.root


@pytest.fixture
def service(application: Application, workspace: Workspace, root: Path) -> IntegrationService:
    return application.integrations(workspace.project, root)


def install(service: IntegrationService, agent: str, launch: Launch = LAUNCH) -> None:
    service.apply(service.plan_install(INTEGRATIONS[agent], launch))


def uninstall(service: IntegrationService, agent: str) -> None:
    service.apply(service.plan_removal(INTEGRATIONS[agent], LAUNCH))


@pytest.mark.parametrize("agent", AGENTS)
def test_install_and_uninstall_leave_no_trace(
    service: IntegrationService, root: Path, agent: str
) -> None:
    integration = INTEGRATIONS[agent]
    assert service.state(integration, LAUNCH) is InstallState.ABSENT
    install(service, agent)
    assert service.state(integration, LAUNCH) is InstallState.INSTALLED
    assert service.plan_install(integration, LAUNCH) == []
    assert service.state(integration, Launch("devbrain")) is InstallState.OUTDATED
    uninstall(service, agent)
    assert list(root.iterdir()) == []


@pytest.mark.parametrize("agent", AGENTS)
def test_planning_writes_nothing(service: IntegrationService, root: Path, agent: str) -> None:
    assert service.plan_install(INTEGRATIONS[agent], LAUNCH)
    assert list(root.iterdir()) == []


def test_claude_settings_of_others_survive(service: IntegrationService, root: Path) -> None:
    mcp = '{\n    "mcpServers": {"other": {"command": "x", "env": {"KEY": "v"}}}\n}'
    settings = (
        '{"model": "opus", "hooks": {"SessionStart": [{"matcher": "startup", '
        '"hooks": [{"type": "command", "command": "echo hi"}]}], "Stop": []}}'
    )
    (root / ".claude").mkdir()
    (root / ".mcp.json").write_text(mcp)
    (root / ".claude/settings.json").write_text(settings)
    install(service, "claude")
    servers = json.loads((root / ".mcp.json").read_text())["mcpServers"]
    assert servers["other"] == {"command": "x", "env": {"KEY": "v"}}
    assert servers["devbrain"]["args"] == ["--home", "/data/мозок", "serve"]
    data = json.loads((root / ".claude/settings.json").read_text())
    assert data["model"] == "opus"
    ours = data["hooks"]["SessionStart"][1]["hooks"][0]["command"]
    assert ours == "'/opt/my tools/devbrain' --home '/data/мозок' hook session-start"
    uninstall(service, "claude")
    assert (root / ".mcp.json").read_text() == mcp
    assert (root / ".claude/settings.json").read_text() == settings


def test_edits_made_after_install_are_kept(service: IntegrationService, root: Path) -> None:
    install(service, "claude")
    file = root / ".mcp.json"
    data = json.loads(file.read_text())
    data["mcpServers"]["later"] = {"command": "y"}
    file.write_text(json.dumps(data))
    install(service, "claude", Launch("devbrain"))
    assert set(json.loads(file.read_text())["mcpServers"]) == {"later", "devbrain"}
    uninstall(service, "claude")
    assert json.loads(file.read_text()) == {"mcpServers": {"later": {"command": "y"}}}


def test_codex_keeps_comments_and_writes_valid_toml(
    service: IntegrationService, root: Path
) -> None:
    file = root / ".codex/config.toml"
    file.parent.mkdir()
    original = '# mine\nmodel = "x"\n\n[mcp_servers.other]\ncommand = "y"\n'
    file.write_text(original)
    install(service, "codex")
    assert file.read_text().startswith(original)
    servers = tomllib.loads(file.read_text())["mcp_servers"]
    assert servers["devbrain"] == {
        "command": LAUNCH.command,
        "args": ["--home", "/data/мозок", "serve"],
    }
    file.write_text(file.read_text() + "\n[later]\na = 1\n")
    uninstall(service, "codex")
    assert tomllib.loads(file.read_text()) == tomllib.loads(original + "[later]\na = 1\n")
    assert "# mine" in file.read_text()


@pytest.mark.parametrize(
    ("agent", "path", "text"),
    [
        ("claude", ".mcp.json", "{broken"),
        ("claude", ".mcp.json", "[]"),
        ("claude", ".mcp.json", '{"mcpServers": []}'),
        ("claude", ".claude/skills/recall/SKILL.md", "my own skill"),
        ("codex", ".codex/config.toml", '[mcp_servers.devbrain]\ncommand = "mine"\n'),
        ("codex", ".codex/config.toml", "broken ="),
    ],
)
def test_files_that_cannot_be_edited_stop_everything(
    service: IntegrationService, root: Path, agent: str, path: str, text: str
) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)
    with pytest.raises(ValidationError):
        install(service, agent)
    files = [file for file in root.rglob("*") if file.is_file()]
    assert files == [root / path]
    assert files[0].read_text() == text


def test_failed_write_undoes_earlier_ones(service: IntegrationService, root: Path) -> None:
    (root / ".claude").mkdir(mode=0o500)
    try:
        with pytest.raises(StorageError):
            install(service, "claude")
        assert not (root / ".mcp.json").exists()
    finally:
        (root / ".claude").chmod(0o700)


def test_failed_record_undoes_the_files(
    application: Application, workspace: Workspace, service: IntegrationService, root: Path
) -> None:
    folder = application.database_path(workspace.project).parent
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o500)
    try:
        with pytest.raises(StorageError):
            install(service, "claude")
        assert list(root.iterdir()) == []
    finally:
        folder.chmod(0o700)


def test_links_out_of_the_project_are_refused(
    service: IntegrationService, root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    (root / ".mcp.json").symlink_to(outside)
    with pytest.raises(ValidationError, match="outside"):
        install(service, "claude")
    assert outside.read_text() == "{}"


def test_records_are_private(
    application: Application, workspace: Workspace, service: IntegrationService
) -> None:
    install(service, "claude")
    file = application.database_path(workspace.project).with_name("integrations.json")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_overview_shows_reviewed_knowledge_and_recent_work(workspace: Workspace) -> None:
    save = workspace.memories.remember
    rule = save(
        NewMemory("iOS", "16+", MemoryType.CONSTRAINT, SourceType.USER_CONFIRMED), verified=True
    ).memory
    save(NewMemory("Guess", "maybe", MemoryType.DECISION))
    for number in range(3):
        save(
            NewMemory(
                f"Task {number}",
                "done",
                MemoryType.EPISODIC,
                details={"unresolved": [f"question {number}"]},
            )
        )
    built = workspace.context.overview()
    assert rule.id in built.memory_ids
    assert len(built.memory_ids) == 3
    assert "Guess" not in built.markdown
    assert "Task 0" not in built.markdown
    assert "Unresolved: question 2" in built.markdown
    assert workspace.context.overview(200).tokens <= 200


async def test_session_summary_and_review_tools(workspace: Workspace) -> None:
    async with Client(create_server(lambda: workspace)) as client:
        saved = await client.call_tool(
            "save_session_summary",
            {"task": "Fix login", "completed": "Added an actor", "unresolved": ["Test it"]},
        )
        assert not saved.is_error
        review = await client.call_tool("review_memories", {})
    assert review.structured_content is not None
    assert [m["title"] for m in review.structured_content["candidates"]] == ["Fix login"]
    assert review.structured_content["conflicts"] == []
