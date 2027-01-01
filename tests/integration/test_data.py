import json
import sqlite3
import stat
import subprocess
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from devbrain.application.memories import NewMemory
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import DevBrainError, ValidationError
from devbrain.domain.memory import MemoryStatus, MemoryType, RelationType, SourceType
from devbrain.evaluation.runner import evaluate, to_markdown
from devbrain.infrastructure.diagnostics import check_database, check_environment
from devbrain.infrastructure.files import LocalProjectFiles
from devbrain.infrastructure.git import list_files, renames

NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
Make = Callable[[str], Workspace]


def fill(workspace: Workspace) -> tuple[str, str]:
    rule = NewMemory(
        "Навігація",
        "Use FlowStacks",
        MemoryType.DECISION,
        SourceType.USER_CONFIRMED,
        reason="Coordinators",
        details={"alternatives": ["NavigationStack"]},
    )
    first = workspace.memories.remember(rule, verified=True).memory
    session = NewMemory("Session", "Worked on links", MemoryType.EPISODIC)
    second = workspace.memories.remember(session).memory
    workspace.review.relate(first.id, second.id, RelationType.RELATED_TO)
    deleted = workspace.memories.remember(NewMemory("Gone", "gone")).memory
    workspace.memories.delete(deleted.id)
    return first.id, second.id


def test_own_export_moves_everything_current(make_workspace: Make) -> None:
    source, target = make_workspace("source"), make_workspace("target")
    first, second = fill(source)
    data = json.loads(json.dumps(source.transfer.export_data()))
    report = target.transfer.import_data(data, trusted=True)
    assert (report.added, report.skipped) == (2, 0)
    moved, original = target.memories.get(first), source.memories.get(first)
    assert (moved.verified, moved.details, moved.updated_at) == (
        True,
        original.details,
        original.updated_at,
    )
    assert [memory.id for _, memory in target.review.related(first)] == [second]
    hits = target.memories.search("навігації").hits
    assert [(hit.memory.id, hit.related_to) for hit in hits] == [(first, ""), (second, first)]
    assert target.memories.history(first)[0].change == "imported"
    again = target.transfer.import_data(data, trusted=True)
    assert (again.added, again.skipped) == (0, 2)


def test_foreign_export_cannot_vouch_for_itself(make_workspace: Make) -> None:
    source, target = make_workspace("source"), make_workspace("target")
    first, second = fill(source)
    data = source.transfer.export_data()
    future = (datetime.now(UTC) + timedelta(days=900)).isoformat()
    for item in data["memories"]:
        item["updated_at"] = future
    data["memories"][0]["content"] = "Use \x1b[2JFlow\u202eStacks\U000e0041 ghp_" + "a1" * 18
    target.transfer.import_data(data, trusted=False)
    rule = target.memories.get(first)
    assert (rule.verified, rule.status) == (False, MemoryStatus.CANDIDATE)
    assert rule.source_type is SourceType.UNVERIFIED_ASSUMPTION
    assert rule.content == "Use [2JFlowStacks [REDACTED]"
    assert rule.updated_at <= datetime.now(UTC)
    assert target.memories.get(second).status is MemoryStatus.ARCHIVED
    assert target.context.overview().memory_ids == ()


@pytest.mark.parametrize(
    "change",
    [
        lambda data: data.update(format="other"),
        lambda data: data.update(version=99),
        lambda data: data.update(memories={}),
        lambda data: data["memories"][1].update(id="../../x"),
        lambda data: data["memories"][1].update(type="unknown"),
        lambda data: data["memories"][1].update(title=5),
        lambda data: data["memories"][1].update(tags="text"),
        lambda data: data["memories"][1].update(importance=float("nan")),
        lambda data: data["memories"][1].update(updated_at="2026-01-01"),
        lambda data: data["memories"].append(None),
        lambda data: data["relationships"].append({"source_id": "x"}),
    ],
)
def test_broken_export_adds_nothing(
    make_workspace: Make, change: Callable[[dict[str, Any]], None]
) -> None:
    source, target = make_workspace("source"), make_workspace("target")
    fill(source)
    data = source.transfer.export_data()
    change(data)
    with pytest.raises(ValidationError):
        target.transfer.import_data(data, trusted=True)
    assert target.memories.everything() == []


def test_markdown_export_is_readable(workspace: Workspace) -> None:
    first, _ = fill(workspace)
    text = workspace.transfer.export_markdown()
    for part in ("## Decision", "### Навігація", "**Reason:** Coordinators", first):
        assert part in text
    assert "NavigationStack" in text
    assert "Gone" not in text


def test_backup_and_restore_keep_history(workspace: Workspace) -> None:
    first, _ = fill(workspace)
    backup = workspace.backups.create(NOW)
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert workspace.backups.newest() == backup
    workspace.memories.purge(first, confirmed=True)
    later = workspace.memories.remember(NewMemory("Later", "later")).memory
    previous = workspace.backups.restore(backup, NOW + timedelta(seconds=1))
    assert workspace.memories.get(first).verified
    assert len(workspace.memories.history(first)) == 1
    assert not workspace.memories.exists(later.id)
    workspace.backups.restore(previous, NOW + timedelta(seconds=2))
    assert workspace.memories.exists(later.id)
    assert workspace.memories.search("later").hits


def test_older_backup_is_brought_up_to_date(workspace: Workspace) -> None:
    first, _ = fill(workspace)
    backup = workspace.backups.create(NOW)
    with closing(sqlite3.connect(backup)) as db:
        db.executescript(
            "DROP TABLE background_jobs; DROP TABLE indexed_files; DROP TABLE memory_dependencies;"
            "ALTER TABLE memories DROP COLUMN branch; ALTER TABLE memories DROP COLUMN expires_at;"
            "ALTER TABLE memories DROP COLUMN stale_reason;"
            "PRAGMA user_version = 3;"
        )
    workspace.backups.restore(backup, NOW + timedelta(seconds=1))
    assert workspace.memories.exists(first)
    assert workspace.jobs.recent(1) == []


def test_unusable_backups_change_nothing(make_workspace: Make, tmp_path: Path) -> None:
    workspace, other = make_workspace("one"), make_workspace("two")
    first, _ = fill(workspace)
    fill(other)
    text, empty, newer = (tmp_path / name for name in ("text.db", "empty.db", "newer.db"))
    text.write_text("not a database " * 100)
    empty.touch()
    other_backup = other.backups.create(NOW)
    workspace.backups.create(NOW, newer)
    with closing(sqlite3.connect(newer)) as db:
        db.execute("PRAGMA user_version = 99")
    for file in (text, empty, newer, other_backup, tmp_path / "missing.db", tmp_path):
        with pytest.raises(DevBrainError):
            workspace.backups.restore(file, NOW)
    with pytest.raises(ValidationError, match="already exists"):
        workspace.backups.create(NOW, newer)
    assert workspace.memories.get(first).verified
    assert workspace.backups.newest() is None


def test_reindex_repairs_the_text_index(application: Application, workspace: Workspace) -> None:
    first, _ = fill(workspace)
    database = application.database(workspace.project)
    assert check_database(database).ok
    with database.write() as db:
        db.execute("DELETE FROM memories_fts")
    assert "reindex" in check_database(database).detail
    assert workspace.memories.rebuild_index() == 3
    assert check_database(database).ok
    assert workspace.memories.search("FlowStacks").hits[0].memory.id == first
    assert workspace.semantic.rebuild() == 0


def test_open_data_folder_is_reported(application: Application, workspace: Workspace) -> None:
    fill(workspace)
    assert all(check.ok for check in check_environment(application.home))
    application.home.chmod(0o755)
    [failed] = [check for check in check_environment(application.home) if not check.ok]
    assert "chmod 700" in failed.detail


def test_oversized_details_are_refused(workspace: Workspace) -> None:
    with pytest.raises(ValidationError, match="details"):
        workspace.memories.remember(NewMemory("T", "x", details={"a": ["x" * 30_000] * 2}))


def test_about_lists_only_the_asked_types(workspace: Workspace) -> None:
    first, _ = fill(workspace)
    assert workspace.context.about([MemoryType.DECISION]).memory_ids == (first,)
    assert workspace.memories.count_by_type() == {"decision": 1, "episodic": 1}


def test_settings_of_a_repository_cannot_start_programs(
    tmp_path: Path, git: Callable[..., None]
) -> None:
    root, marker = tmp_path / "repo", tmp_path / "started"
    root.mkdir()
    program = tmp_path / "program.sh"
    program.write_text(f"#!/bin/sh\necho x >> '{marker}'\nexit 1\n")
    program.chmod(0o755)
    git(root, "init", "-b", "main")
    (root / "a.txt").write_text("".join(f"line {n}\n" for n in range(50)))
    git(root, "add", ".")
    git(root, "commit", "-m", "first")
    blob = git_output(root, "rev-parse", "HEAD:a.txt")
    git(root, "mv", "a.txt", "b.txt")
    (root / "b.txt").write_text((root / "b.txt").read_text() + "more\n")
    git(root, "commit", "-am", "move")
    # A partial clone whose missing object would be fetched with the program above.
    (root / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    for key, value in {
        "core.repositoryFormatVersion": "1",
        "extensions.partialClone": "origin",
        "remote.origin.promisor": "true",
        "remote.origin.url": str(root),
        "remote.origin.uploadpack": str(program),
        "core.fsmonitor": str(program),
    }.items():
        git(root, "config", key, value)
    assert list_files(root, ["*.txt"], []) == ["b.txt"]
    assert renames(root) == []
    assert not marker.exists()


def git_output(root: Path, *args: str) -> str:
    command = ["git", "-C", str(root), *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("is_git", [True, False])
def test_document_patterns_stay_inside_and_respect_exclusions(
    tmp_path: Path, git: Callable[..., None], is_git: bool
) -> None:
    root = tmp_path / "docs-project"
    for name in ("a.md", "private/b.md", "private/deep/c.md", "notes/d.md", "ignored.md"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x")
    (tmp_path / "outside.md").write_text("x")
    (root / ".gitignore").write_text("ignored.md\n")
    (root / ".devbrainignore").write_text("/private\n../x\n")
    if is_git:
        git(root, "init")
    found = LocalProjectFiles(root).find(["**/*.md", "../outside.md", "/a.md", " ", "\0"])
    assert found == ["a.md", *([] if is_git else ["ignored.md"]), "notes/d.md"]


def test_evaluation_runs_without_a_model(tmp_path: Path) -> None:
    report = evaluate(tmp_path / "no-models", 100)
    assert list(report["retrieval"]) == ["keyword"]
    assert report["isolation"]["results from another project"] == 0
    assert report["context"]["over budget"] == 0
    assert report["context"]["items with a source"] == 1
    assert report["outdated"]["accuracy"] == 1
    text = to_markdown(report)
    assert all(f"## {name.capitalize()}" in text for name in report)


def test_deleted_memories_are_not_exported(workspace: Workspace) -> None:
    fill(workspace)
    statuses = {item["status"] for item in workspace.transfer.export_data()["memories"]}
    assert statuses == {"active", "candidate"}
    assert len(workspace.memories.find(MemoryFilter(statuses=(MemoryStatus.DELETED,)))) == 1
