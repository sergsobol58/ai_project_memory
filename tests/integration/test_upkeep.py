"""Links in search, outdated knowledge, merging, branches, commits and retention."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from devbrain.application.memories import NewMemory
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import ConfirmationRequiredError, NotFoundError, ValidationError
from devbrain.domain.memory import Memory, MemoryStatus, MemoryType, RelationType, SourceType
from devbrain.infrastructure.sqlite.database import Database, load_migrations
from devbrain.infrastructure.sqlite.memories import SqliteMemoryRepository
from devbrain.presentation.views import hit_view, memory_preview, memory_text

Git = Callable[..., None]
DAY = timedelta(days=1)
STALE, ACTIVE = MemoryStatus.STALE, MemoryStatus.ACTIVE


def save(
    workspace: Workspace,
    title: str,
    content: str = "",
    source: SourceType = SourceType.USER_CONFIRMED,
    **extra: object,
) -> Memory:
    new = NewMemory(title, content or title, source_type=source, **extra)  # type: ignore[arg-type]
    verified = source is SourceType.USER_CONFIRMED
    memory = workspace.memories.remember(new, verified=verified).memory
    workspace.review.after_change(memory)
    return memory


def status(workspace: Workspace, memory: Memory) -> MemoryStatus:
    return workspace.memories.get(memory.id).status


def age(application: Application, workspace: Workspace, memory: Memory, days: int) -> None:
    moment = (datetime.now(UTC) - days * DAY).isoformat()
    with application.database(workspace.project).write() as db:
        db.execute("UPDATE memories SET updated_at = ? WHERE id = ?", (moment, memory.id))


# Search


def test_search_follows_links_of_the_best_matches(workspace: Workspace) -> None:
    found = save(workspace, "Payment screen")
    linked = save(workspace, "Receipts expire", type=MemoryType.CONSTRAINT)
    hidden = save(workspace, "Old rule")
    for other in (linked, hidden):
        workspace.review.relate(found.id, other.id, RelationType.DEPENDS_ON)
    workspace.memories.archive(hidden.id, confirmed=True)
    first, second = workspace.memories.search("payment").hits
    assert (first.memory.id, first.related_to) == (found.id, "")
    assert (second.memory.id, second.related_to) == (linked.id, found.id)
    assert second.score < first.score
    assert hit_view(second)["related_to"] == found.id
    only = MemoryFilter(types=(MemoryType.SEMANTIC,))
    assert [hit.memory.id for hit in workspace.memories.search("payment", only).hits] == [found.id]
    assert linked.id in workspace.context.build("payment").memory_ids


# Outdated knowledge


def test_verified_knowledge_outdates_what_contradicts_it(workspace: Workspace) -> None:
    read = save(workspace, "Use Realm for storage", source=SourceType.SOURCE_DERIVED)
    guess = save(workspace, "Use Realm for drafts", source=SourceType.AGENT_GENERATED)
    confirmed = save(workspace, "Use Realm for the cache")
    rule = workspace.memories.remember(
        NewMemory("Avoid Realm", "Avoid Realm", source_type=SourceType.USER_CONFIRMED),
        verified=True,
    ).memory
    findings = workspace.review.after_change(rule)
    reasons = {pair.second.id: pair.reason for pair in findings.conflicts}
    assert reasons.keys() == {read.id, guess.id, confirmed.id}
    assert "marked stale" in reasons[read.id]
    assert status(workspace, read) is STALE
    assert status(workspace, guess) is MemoryStatus.CANDIDATE
    assert status(workspace, confirmed) is ACTIVE


def test_only_the_quoted_part_of_a_document_matters(workspace: Workspace) -> None:
    file = workspace.project.root / "README.md"
    file.write_bytes(b"## Constraints\r\niOS 16\r\nSwift 6\r\n")
    source = SourceType.PROJECT_DOCUMENTATION
    memory = save(workspace, "Limits", "iOS 16\nSwift 6", source, related_files=["README.md"])
    file.write_text("Something new\n\n## Constraints\niOS 16\nSwift 6\n")
    assert workspace.review.check() == []
    file.write_text("## Constraints\niOS 17\nSwift 6\n")
    [item] = workspace.review.check()
    assert item.marked
    assert status(workspace, memory) is STALE


def lock(workspace: Workspace, **versions: str) -> None:
    pins = [{"identity": n, "state": {"version": v}} for n, v in versions.items()]
    (workspace.project.root / "Package.resolved").write_text(json.dumps({"pins": pins}))


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        ({"flowstacks": "1.2.0"}, {"flowstacks": "1.9.4"}, None),
        ({"flowstacks": "1.2.0"}, {"flowstacks": "2.0.0"}, "flowstacks 1.2.0 -> 2.0.0"),
        ({"flowstacks": "0.4.1"}, {"flowstacks": "0.5.0"}, "flowstacks 0.4.1 -> 0.5.0"),
        ({"flowstacks": "1.2.0"}, {"nuke": "1.0.0"}, "dependency is gone: flowstacks"),
        ({"flowstacks": "1.2.0", "nuke": "1.0.0"}, {"flowstacks": "1.2.0", "nuke": "9.0"}, None),
        ({"flowstacks": "1.2.0"}, {}, None),
    ],
)
def test_dependency_versions(
    workspace: Workspace, before: dict[str, str], after: dict[str, str], reason: str | None
) -> None:
    lock(workspace, **before)
    memory = save(workspace, "Use FlowStacks.")
    assert workspace.review.check() == []
    lock(workspace, **after)
    found = workspace.review.check()
    assert [item.marked for item in found] == ([True] if reason else [])
    if reason:
        assert reason in found[0].reason
        workspace.review.after_change(workspace.memories.verify(memory.id))
        assert workspace.review.check() == []


def test_expired_knowledge_needs_a_new_check(
    application: Application, workspace: Workspace
) -> None:
    soon = datetime.now(UTC) + DAY
    known = save(workspace, "Beta server is slow", expires_at=soon)
    guess = save(workspace, "Beta uses 2 nodes", source=SourceType.AGENT_GENERATED, expires_at=soon)
    save(workspace, "Beta has no end date")
    assert workspace.review.check() == []
    past = (datetime.now(UTC) - DAY).isoformat()
    with application.database(workspace.project).write() as db:
        db.execute("UPDATE memories SET expires_at = ? WHERE expires_at IS NOT NULL", (past,))
    assert {item.memory.id for item in workspace.review.check()} == {known.id, guess.id}
    assert status(workspace, known) is STALE
    assert status(workspace, guess) is MemoryStatus.ARCHIVED
    renewed = workspace.memories.verify(known.id)
    assert (renewed.status, renewed.expires_at) == (ACTIVE, None)
    with pytest.raises(ValidationError, match="future"):
        save(workspace, "Late", expires_at=datetime.now(UTC) - DAY)


def test_the_reason_stays_until_somebody_confirms(workspace: Workspace) -> None:
    file = workspace.project.root / "a.py"
    file.write_text("x")
    memory = save(workspace, "Limits are in a.py", related_files=["a.py"])
    file.unlink()
    workspace.review.check()
    marked = workspace.memories.get(memory.id)
    assert (marked.status, marked.stale_reason) == (STALE, "file is gone: a.py")
    assert "possibly outdated: file is gone: a.py" in workspace.context.build("limits").markdown
    assert "Possibly outdated: file is gone: a.py" in memory_text(marked)
    assert memory_preview(marked)["stale_reason"] == "file is gone: a.py"
    changes = {"content": "Limits are in b.py"}
    edited = workspace.memories.update(memory.id, changes, marked.version, confirmed=True).memory
    assert edited.stale_reason
    assert workspace.memories.verify(memory.id).stale_reason == ""
    assert workspace.memories.history(memory.id)[1].memory.stale_reason == "file is gone: a.py"


def test_the_reason_names_the_contradiction(workspace: Workspace) -> None:
    read = save(workspace, "Use Realm for storage", source=SourceType.SOURCE_DERIVED)
    save(workspace, "Avoid Realm")
    reason = workspace.memories.get(read.id).stale_reason
    assert reason == 'contradicts verified "Avoid Realm": opposite statements about realm'
    archived = workspace.memories.archive(read.id)
    assert archived.stale_reason == ""


def test_the_reason_moves_with_an_export(make_workspace: Callable[[str], Workspace]) -> None:
    source = make_workspace("source")
    memory = save(source, "Known")
    source.memories.mark_stale(memory.id, "file is gone: a.py")
    data = json.loads(json.dumps(source.transfer.export_data()))
    assert "file is gone: a.py" in source.transfer.export_markdown()
    for name, trusted, expected in (("own", True, "file is gone: a.py"), ("other", False, "")):
        target = make_workspace(name)
        target.transfer.import_data(data, trusted=trusted)
        assert target.memories.get(memory.id).stale_reason == expected


# Shortened IDs


def test_shortened_ids(workspace: Workspace) -> None:
    one, two = "abcd1111-0000", "abcd2222-0000"
    for memory_id in (one, two):
        memory = replace(save(workspace, f"Text {memory_id}"), id=memory_id, title=memory_id)
        workspace.memories.adopt(replace(memory, content=memory_id), trusted=True)
    resolve = workspace.memories.resolve
    assert (resolve(one), resolve("abcd1"), resolve("ABCD2")) == (one, one, two)
    with pytest.raises(ValidationError, match=f"several memories: {one}, {two}"):
        resolve("abcd")
    with pytest.raises(ValidationError, match="at least 4"):
        resolve("abc")
    for unknown in ("abce", "%%%%", "____"):
        with pytest.raises(NotFoundError):
            resolve(unknown)


# Merging


def test_merge_keeps_what_both_knew(workspace: Workspace) -> None:
    kept = save(workspace, "Use FlowStacks for navigation", tags=["ui"], details={"a": "kept"})
    extra: dict[str, Any] = {
        "tags": ["nav", "ui"],
        "related_files": ["App.swift"],
        "reason": "Coordinators",
    }
    details = {"a": "other", "b": "new"}
    source = SourceType.AGENT_GENERATED
    double = save(workspace, "FlowStacks for navigation", source=source, details=details, **extra)
    with pytest.raises(ConfirmationRequiredError):
        workspace.review.merge(kept.id, double.id, confirmed=False)
    with pytest.raises(ValidationError, match="verified"):
        workspace.review.merge(double.id, kept.id, confirmed=True)
    merged = workspace.review.merge(kept.id, double.id, confirmed=True)
    assert (merged.tags, merged.related_files) == (("ui", "nav"), ("App.swift",))
    assert (merged.reason, merged.details) == ("Coordinators", {"a": "kept", "b": "new"})
    assert (merged.content, merged.verified, merged.status) == (kept.content, True, ACTIVE)
    assert status(workspace, double) is MemoryStatus.SUPERSEDED
    assert [memory.id for _, memory in workspace.review.related(kept.id)] == [double.id]


def test_contradictions_cannot_be_merged(workspace: Workspace) -> None:
    first = save(workspace, "Sessions expire after 15 minutes")
    second = save(workspace, "Sessions expire after 60 minutes")
    with pytest.raises(ValidationError, match="contradict"):
        workspace.review.merge(first.id, second.id, confirmed=True)
    with pytest.raises(ValidationError, match="itself"):
        workspace.review.merge(first.id, first.id, confirmed=True)
    assert workspace.memories.get(first.id) == first


# Branches and commits


@pytest.fixture
def repository(application: Application, tmp_path: Path, git: Git) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "commit", "--allow-empty", "-m", "Start\n\nDecision: use SQLite for storage")
    application.projects.initialize(root)
    return root


def test_knowledge_from_another_branch_is_labelled(
    application: Application, repository: Path, git: Git
) -> None:
    main = application.open(repository)
    agent = SourceType.AGENT_GENERATED
    episodic = MemoryType.EPISODIC
    save(main, "Main session", source=agent, type=episodic)
    git(repository, "checkout", "-b", "experiment")
    branch = application.open(repository)
    guess = save(branch, "Cache uses actors", source=agent)
    save(branch, "Cache is confirmed", "Cache holds 5 items")
    for name in ("Older work", "Latest work"):
        save(branch, name, source=agent, type=episodic)
    assert guess.branch == "experiment"
    assert "from branch" not in branch.context.build("cache").markdown
    assert "Main session" not in branch.context.overview().markdown
    context = main.context.build("cache").markdown
    assert context.count("from branch experiment") == 1
    overview = main.context.overview().markdown
    assert "Main session" in overview
    assert "Latest work" in overview
    assert "Older work" not in overview


def test_commits_are_read_once(application: Application, repository: Path, git: Git) -> None:
    workspace = application.open(repository)
    first = workspace.scanner.scan()
    assert (first.commits, first.added) == (1, 1)
    [memory] = workspace.memories.find()
    assert (memory.content, memory.type) == ("use SQLite for storage", MemoryType.DECISION)
    assert (memory.status, memory.details) == (MemoryStatus.CANDIDATE, {"commit": "Start"})
    assert memory.source_reference.startswith("commit:")
    workspace.memories.purge(memory.id, confirmed=True)
    assert workspace.scanner.scan().commits == 0
    message = "More\n\nРішення: кеш живе 5 хвилин\nDecision: yes\n@devbrain constraint: iOS 16"
    git(repository, "commit", "--allow-empty", "-m", message)
    assert workspace.scanner.scan().added == 2
    assert {m.content for m in workspace.memories.find()} == {"кеш живе 5 хвилин", "iOS 16"}
    assert len(workspace.scanner.commit_candidates(1)) == 2
    assert len(workspace.scanner.commit_candidates(9)) == 3
    with application.database(workspace.project).write() as db:
        db.execute("UPDATE indexed_files SET content_hash = ?", ("0" * 40,))
    assert workspace.scanner.scan().commits == 2


def test_project_without_git_has_no_commits(workspace: Workspace) -> None:
    assert workspace.scanner.scan().commits == 0
    assert save(workspace, "A").branch == ""


# Retention


def with_rules(application: Application, text: str) -> None:
    (application.home / "config.toml").write_text(f"[retention]\n{text}\n")


def test_nothing_is_cleaned_up_by_default(application: Application, workspace: Workspace) -> None:
    old = save(workspace, "Old", source=SourceType.AGENT_GENERATED)
    age(application, workspace, old, 5000)
    assert workspace.cleanup.plan().empty


def test_cleanup_follows_the_rules(application: Application, workspace: Workspace) -> None:
    agent, episodic = SourceType.AGENT_GENERATED, MemoryType.EPISODIC
    memories = {
        "deleted": save(workspace, "Deleted"),
        "deleted lately": save(workspace, "Deleted lately"),
        "candidate": save(workspace, "Candidate", source=agent),
        "new candidate": save(workspace, "New candidate", source=agent),
        "session": save(workspace, "Session", source=agent, type=episodic),
        "kept session": save(workspace, "Kept session", type=episodic),
        "verified": save(workspace, "Verified"),
    }
    for name in ("deleted", "deleted lately"):
        workspace.memories.delete(memories[name].id, confirmed=True)
    for name in ("deleted", "candidate", "session", "kept session", "verified"):
        age(application, workspace, memories[name], 40)
    backups = [workspace.backups.create(datetime(2026, 1, day, tzinfo=UTC)) for day in (1, 2, 3)]
    with_rules(
        application, "deleted_days = 30\ncandidate_days = 30\nsession_days = 30\nbackups = 2"
    )
    fresh = application.open(workspace.project.root)
    plan = fresh.cleanup.plan()
    assert [memory.title for memory in plan.erase] == ["Deleted"]
    assert {memory.title for memory in plan.archive} == {"Candidate", "Session"}
    assert list(plan.backups) == backups[:1]
    jobs = application.worker(workspace.project.root)
    jobs.schedule(timedelta(0))
    messages = {result.kind.value: result.message for result in jobs.run_due()}
    assert messages["clean_up"] == "1 erased, 2 archived, 1 backups removed"
    assert not fresh.memories.exists(memories["deleted"].id)
    assert status(fresh, memories["candidate"]) is MemoryStatus.ARCHIVED
    assert status(fresh, memories["verified"]) is ACTIVE
    assert fresh.backups.all() == backups[1:]
    assert fresh.cleanup.plan().empty


def test_a_repository_cannot_set_retention(application: Application, workspace: Workspace) -> None:
    folder = workspace.project.root / ".devbrain"
    folder.mkdir()
    (folder / "config.toml").write_text("[retention]\ndeleted_days = 1\n")
    with pytest.raises(ValidationError, match="only allowed in"):
        application.open(workspace.project.root)


# Older databases


@pytest.mark.parametrize("version", [4, 5])
def test_data_from_before_these_columns_stays_readable(tmp_path: Path, version: int) -> None:
    path = tmp_path / "memory.db"
    old = Database(path, load_migrations()[:version])
    now = datetime.now(UTC).isoformat()
    row = {
        **dict.fromkeys(("reason", "scope", "source_reference"), ""),
        **dict.fromkeys(("tags", "related_files", "related_symbols"), "[]"),
        **{"id": "a", "project_id": "p", "type": "decision", "title": "T", "content": "x"},
        **{"source_type": "user_confirmed", "importance": 0.5, "status": "active", "details": "{}"},
        **{"verified": 1, "version": 1, "created_at": now, "updated_at": now},
        "last_validated_at": None,
    }
    with old.write() as db:
        names = ", ".join(row)
        db.execute(f"INSERT INTO memories ({names}) VALUES (:{', :'.join(row)})", row)
        db.execute(
            "INSERT INTO memory_versions VALUES ('a', 1, 'created', ?, ?)", (now, json.dumps(row))
        )
    repository = SqliteMemoryRepository(Database(path, load_migrations()), "p")
    memory = repository.get("a")
    assert memory is not None
    assert (memory.branch, memory.expires_at, memory.stale_reason) == ("", None, "")
    assert repository.history("a")[0].memory == memory
