import socket
import sqlite3
import stat
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from devbrain.application.memories import NewMemory
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import (
    ConfirmationRequiredError,
    NotFoundError,
    ProjectNotInitializedError,
    StorageError,
    ValidationError,
    VersionConflictError,
)
from devbrain.domain.memory import MemoryStatus, MemoryType, SourceType
from devbrain.infrastructure.sqlite import database as database_module
from devbrain.infrastructure.sqlite.database import Database, load_migrations

USER = SourceType.USER_CONFIRMED


def titles(workspace: Workspace, query: str) -> list[str]:
    return [hit.memory.title for hit in workspace.memories.search(query).hits]


def test_round_trip_keeps_every_field(workspace: Workspace) -> None:
    new = NewMemory(
        title="Навігація",
        content="Use FlowStacks",
        type=MemoryType.DECISION,
        source_type=USER,
        reason="Coordinators",
        scope="navigation",
        tags=["swift", "swift", " ui "],
        related_files=["App/AppCoordinator.swift"],
        related_symbols=["AppCoordinator"],
        source_reference="commit:abc123",
        importance=0.9,
        details={"alternatives": ["NavigationStack"]},
    )
    saved = workspace.memories.remember(new, verified=True).memory
    assert workspace.memories.get(saved.id) == saved
    assert saved.tags == ("swift", "ui")


@pytest.mark.parametrize(
    "query",
    [
        "навігації",
        "навігацію у застосунку",
        "coordinator",
        "AppCoordinator",
        "flowstack",
        "alternatives NavigationStack",
        'navigation" OR (',
    ],
)
def test_search_finds_by_any_indexed_text(workspace: Workspace, query: str) -> None:
    workspace.memories.remember(
        NewMemory(
            title="Навігація застосунку",
            content="Use FlowStacks with AppCoordinator",
            scope="navigation",
            details={"alternatives": ["NavigationStack"]},
        )
    )
    workspace.memories.remember(NewMemory(title="Billing", content="StoreKit 2"))
    assert titles(workspace, query) == ["Навігація застосунку"]


def test_filters(workspace: Workspace) -> None:
    memories = workspace.memories
    memories.remember(NewMemory("A", "cache rule", MemoryType.CONSTRAINT, tags=["x"], scope="net"))
    memories.remember(NewMemory("B", "cache note", tags=["y"]))
    found = memories.search("cache", MemoryFilter(types=(MemoryType.CONSTRAINT,))).hits
    assert [hit.memory.title for hit in found] == ["A"]
    assert [m.title for m in memories.find(MemoryFilter(tags=("y",)))] == ["B"]
    assert [m.title for m in memories.find(MemoryFilter(scope="net"))] == ["A"]
    with pytest.raises(ValidationError):
        memories.find(limit=0)


def test_updates_keep_history_and_refresh_the_index(workspace: Workspace) -> None:
    memories = workspace.memories
    memory = memories.remember(NewMemory("Cache", "Use Redis", source_type=USER)).memory
    memories.update(memory.id, {"content": "Use Memcached"}, 1)
    assert titles(workspace, "redis") == []
    assert titles(workspace, "memcached") == ["Cache"]
    history = memories.history(memory.id)
    assert [(r.version, r.change, r.memory.content) for r in history] == [
        (1, "created", "Use Redis"),
        (2, "updated", "Use Memcached"),
    ]
    with pytest.raises(VersionConflictError):
        memories.update(memory.id, {"content": "Lost update"}, 1)
    assert memories.get(memory.id).content == "Use Memcached"


def test_verified_memory_is_protected(workspace: Workspace) -> None:
    memories = workspace.memories
    memory = memories.remember(NewMemory("A", "fact", source_type=USER), verified=True).memory
    for action in (
        lambda: memories.update(memory.id, {"content": "poisoned"}, 1),
        lambda: memories.archive(memory.id),
        lambda: memories.delete(memory.id),
        lambda: memories.purge(memory.id),
    ):
        with pytest.raises(ConfirmationRequiredError):
            action()
    assert memories.get(memory.id) == memory
    with pytest.raises(ValidationError):
        memories.remember(NewMemory("B", "guess"), verified=True)


def test_hidden_statuses_are_not_retrieved(workspace: Workspace) -> None:
    memories = workspace.memories
    archived = memories.remember(NewMemory("Archived", "cache")).memory
    deleted = memories.remember(NewMemory("Deleted", "cache")).memory
    memories.archive(archived.id)
    memories.delete(deleted.id)
    assert titles(workspace, "cache") == []
    assert memories.find() == []
    assert memories.get(deleted.id).status is MemoryStatus.DELETED
    assert memories.count_by_status() == {"archived": 1, "deleted": 1}


def test_purge_leaves_nothing_in_the_file(application: Application, workspace: Workspace) -> None:
    memories = workspace.memories
    memory = memories.remember(NewMemory("Gone", "zebrafinch")).memory
    memories.purge(memory.id, confirmed=True)
    with pytest.raises(NotFoundError):
        memories.get(memory.id)
    path = application.database_path(workspace.project)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        assert db.execute("SELECT count(*) FROM memory_versions").fetchone()[0] == 0
    assert b"zebrafinch" not in path.read_bytes()


def test_secrets_never_reach_the_database(application: Application, workspace: Workspace) -> None:
    secret = "ghp_" + "a1" * 18
    saved = workspace.memories.remember(
        NewMemory("Token", f"Use {secret}", tags=[secret], details={"a": [{"b": secret}]})
    )
    assert saved.redactions == 3
    workspace.memories.update(saved.memory.id, {"reason": secret}, 1)
    folder = application.database_path(workspace.project).parent
    assert all(secret.encode() not in file.read_bytes() for file in folder.iterdir())


def test_projects_are_isolated(make_workspace: Callable[[str], Workspace]) -> None:
    one, two = make_workspace("one"), make_workspace("two")
    memory = one.memories.remember(NewMemory("Secret plan", "only in one")).memory
    assert titles(two, "secret plan only one") == []
    assert two.memories.find() == []
    assert memory.id not in two.context.build("secret plan").memory_ids
    for action in (
        lambda: two.memories.get(memory.id),
        lambda: two.memories.delete(memory.id, confirmed=True),
        lambda: two.memories.history(memory.id),
    ):
        with pytest.raises(NotFoundError):
            action()


def test_worktrees_and_subdirectories_share_memory(
    application: Application, tmp_path: Path, git: Callable[..., None]
) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    git(repo, "init", "-b", "main")
    git(repo, "commit", "--allow-empty", "-m", "first")
    git(repo, "worktree", "add", "-b", "feature", str(tmp_path / "tree"))
    project, created = application.projects.initialize(repo)
    assert created
    assert application.projects.initialize(tmp_path / "tree") == (project, False)
    assert application.projects.resolve(repo / "src").id == project.id
    location = application.projects.locate(tmp_path / "tree")
    assert location.branch == "feature"
    assert location.commit


def test_git_environment_cannot_redirect_detection(
    application: Application,
    tmp_path: Path,
    git: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        git(tmp_path / name, "init")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "b" / ".git"))
    assert application.projects.locate(tmp_path / "a").root == (tmp_path / "a").resolve()


def test_reading_never_creates_a_project(application: Application, tmp_path: Path) -> None:
    with pytest.raises(ProjectNotInitializedError, match="devbrain init"):
        application.open(tmp_path)


def test_moved_directory_can_be_linked(application: Application, tmp_path: Path) -> None:
    (tmp_path / "old").mkdir()
    project, _ = application.projects.initialize(tmp_path / "old")
    (tmp_path / "old").rename(tmp_path / "new")
    application.projects.link(tmp_path / "new", project.id)
    assert application.projects.resolve(tmp_path / "new").id == project.id
    (tmp_path / "other").mkdir()
    application.projects.initialize(tmp_path / "other")
    with pytest.raises(ValidationError):
        application.projects.link(tmp_path / "other", project.id)


def test_concurrent_writers_lose_nothing(application: Application, workspace: Workspace) -> None:
    # The database file does not exist yet, so the tasks also race to create it.
    assert not application.database_path(workspace.project).exists()

    def write(number: int) -> None:
        # A separate Application per task stands in for a separate agent process.
        other = Application(application.home).open(workspace.project.root)
        other.memories.remember(NewMemory(f"n{number}", "parallel"))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(write, range(40)))
    assert len(workspace.memories.find(limit=100)) == 40


def test_files_are_private(application: Application, workspace: Workspace) -> None:
    workspace.memories.remember(NewMemory("A", "b"))
    path = application.database_path(workspace.project)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(application.home.stat().st_mode) == 0o700


def test_failed_migration_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with pytest.raises(StorageError), Database(path, ["CREATE TABLE a (x); BROKEN;"]).read():
        pass
    with Database(path, ["CREATE TABLE a (x);"]).read() as db:
        assert db.execute("SELECT count(*) FROM a").fetchone()[0] == 0


def test_newer_schema_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    migrations = load_migrations()
    with Database(path, [*migrations, "CREATE TABLE future (x);"]).read():
        pass
    with pytest.raises(StorageError, match="newer"), Database(path, migrations).read():
        pass


def test_core_work_needs_no_network(workspace: Workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    memory = workspace.memories.remember(NewMemory("Navigation", "Use FlowStacks")).memory
    workspace.review.after_change(memory)
    assert titles(workspace, "navigation") == ["Navigation"]
    assert workspace.context.build("navigation").memory_ids == (memory.id,)


def test_a_new_database_waits_for_another_process(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    # Readers may still enter, and that is when SQLite gives up at once instead of waiting.
    release = threading.Timer(0.3, other.execute, ["COMMIT"])
    release.start()
    try:
        with Database(path, load_migrations()).read() as db:
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        release.join()
        other.close()


def test_a_database_that_stays_locked_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database_module, "_BUSY_TIMEOUT_SECONDS", 0.2)
    path = tmp_path / "memory.db"
    with closing(sqlite3.connect(path, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        with (
            pytest.raises(StorageError, match="locked"),
            Database(path, load_migrations()).read(),
        ):
            pass
