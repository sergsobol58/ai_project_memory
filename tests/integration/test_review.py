from collections.abc import Callable
from pathlib import Path

import pytest
from mcp import Client

from devbrain.application.memories import NewMemory
from devbrain.bootstrap import Workspace
from devbrain.domain.errors import ConfirmationRequiredError, NotFoundError, ValidationError
from devbrain.domain.memory import Memory, MemoryStatus, RelationType, SourceType
from devbrain.presentation.mcp import create_server


def save(workspace: Workspace, title: str, content: str, **extra: object) -> Memory:
    new = NewMemory(title, content, source_type=SourceType.USER_CONFIRMED, **extra)  # type: ignore[arg-type]
    return workspace.memories.remember(new, verified=True).memory


def test_conflict_keeps_verified_memory_until_resolved(workspace: Workspace) -> None:
    old = save(workspace, "Navigation", "Use FlowStacks for navigation")
    new = workspace.memories.remember(
        NewMemory("Navigation change", "Replace FlowStacks with NavigationStack")
    ).memory
    findings = workspace.review.after_change(new)
    assert [pair.second.id for pair in findings.conflicts] == [old.id]
    assert workspace.memories.get(old.id) == old
    assert len(workspace.review.conflicts()) == 1
    with pytest.raises(ConfirmationRequiredError):
        workspace.review.supersede(old.id, new.id, confirmed=False)
    workspace.review.supersede(old.id, new.id, confirmed=True)
    assert workspace.memories.get(old.id).status is MemoryStatus.SUPERSEDED
    assert workspace.review.conflicts() == []
    kinds = {relation.type for relation, _ in workspace.review.related(new.id)}
    assert kinds & {RelationType.SUPERSEDES, RelationType.CONTRADICTS}


def test_near_duplicates_are_reported_not_merged(workspace: Workspace) -> None:
    first = save(workspace, "Navigation", "Use FlowStacks for navigation")
    second = save(workspace, "Navigation", "Navigation: use FlowStacks for all navigation")
    save(workspace, "Billing", "StoreKit 2 validates purchases")
    [pair] = workspace.review.duplicates()
    assert {pair.first.id, pair.second.id} == {first.id, second.id}
    assert workspace.review.conflicts() == []


def test_same_statement_with_other_numbers_is_a_conflict(workspace: Workspace) -> None:
    first = save(workspace, "Session length", "Sessions expire after 15 minutes")
    second = save(workspace, "Session length", "Sessions expire after 60 minutes")
    findings = workspace.review.after_change(second)
    assert [pair.second.id for pair in findings.conflicts] == [first.id]
    assert "60 against 15" in findings.conflicts[0].reason
    assert findings.duplicates == []
    reworded = save(workspace, "Session length", "A session expires after 15 minutes, 2 warnings")
    assert first.id in {p.second.id for p in workspace.review.after_change(reworded).duplicates}


def test_relationships_follow_depth_and_vanish_with_a_memory(workspace: Workspace) -> None:
    a, b, c = (save(workspace, name, name) for name in ("aaa", "bbb", "ccc"))
    workspace.review.relate(b.id, a.id, RelationType.DERIVED_FROM)
    workspace.review.relate(c.id, b.id, RelationType.CAUSED_BY)
    assert [m.title for _, m in workspace.review.related(a.id)] == ["bbb"]
    assert [m.title for _, m in workspace.review.related(a.id, 2)] == ["bbb", "ccc"]
    with pytest.raises(ValidationError):
        workspace.review.relate(a.id, a.id, RelationType.RELATED_TO)
    with pytest.raises(NotFoundError):
        workspace.review.relate(a.id, "missing", RelationType.RELATED_TO)
    workspace.memories.purge(b.id, confirmed=True)
    assert workspace.review.related(a.id) == []


@pytest.fixture
def source(workspace: Workspace) -> Path:
    file = workspace.project.root / "Coordinator.swift"
    file.write_text("class AppCoordinator {}")
    return file


def test_deleted_file_makes_memory_stale_and_verifying_restores_it(
    workspace: Workspace, source: Path
) -> None:
    memory = save(workspace, "Flow", "Owned here", related_files=[source.name])
    workspace.review.track_files(memory)
    assert workspace.review.check_files() == []
    source.unlink()
    [item] = workspace.review.check_files()
    assert item.marked
    assert "gone" in item.reason
    stale = workspace.memories.get(memory.id)
    assert stale.status is MemoryStatus.STALE
    assert stale.content == memory.content
    restored = workspace.memories.verify(memory.id)
    workspace.review.track_files(restored)
    assert workspace.review.check_files() == []


@pytest.mark.parametrize(
    ("symbols", "text", "marked"),
    [
        ([], "class AppCoordinator { }", True),
        (["AppCoordinator"], "class AppCoordinator { let x = 1 }", False),
        (["AppCoordinator"], "class Router {}", True),
    ],
)
def test_changed_file_is_judged_by_its_symbols(
    workspace: Workspace, source: Path, symbols: list[str], text: str, marked: bool
) -> None:
    memory = save(workspace, "F", "x", related_files=[source.name], related_symbols=symbols)
    workspace.review.track_files(memory)
    source.write_text(text)
    [item] = workspace.review.check_files()
    assert item.marked is marked
    expected = MemoryStatus.STALE if marked else MemoryStatus.ACTIVE
    assert workspace.memories.get(memory.id).status is expected


def test_files_outside_the_project_are_never_read(workspace: Workspace, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("secret")
    (workspace.project.root / "link.txt").symlink_to(tmp_path / "secret.txt")
    paths = ["../secret.txt", str(tmp_path / "secret.txt"), "link.txt", "bad\0name"]
    memory = save(workspace, "Paths", "x", related_files=paths)
    workspace.review.track_files(memory)
    (tmp_path / "secret.txt").write_text("changed")
    assert workspace.review.check_files() == []


def test_conflicts_do_not_cross_projects(make_workspace: Callable[[str], Workspace]) -> None:
    one, two = make_workspace("one"), make_workspace("two")
    save(one, "A", "Use Realm")
    assert not two.review.after_change(save(two, "B", "Avoid Realm")).conflicts


async def test_agent_is_told_about_conflicts_but_cannot_resolve_them(workspace: Workspace) -> None:
    old = save(workspace, "Database", "Use Realm")
    async with Client(create_server(lambda: workspace, advanced=True)) as client:
        saved = await client.call_tool("save_memory", {"title": "DB", "content": "Avoid Realm"})
        assert saved.structured_content is not None
        assert saved.structured_content["possible_conflicts"][0]["id"] == old.id
        found = await client.call_tool("find_conflicts", {})
        assert found.structured_content is not None
        assert len(found.structured_content["results"]) == 1
        arguments = {
            "source_id": saved.structured_content["id"],
            "target_id": old.id,
            "relationship": "supersedes",
        }
        assert (await client.call_tool("relate_memories", arguments)).is_error
        solved = await client.call_tool(
            "save_error_solution", {"error": "E1", "root_cause": "race", "solution": "actor"}
        )
        assert not solved.is_error
    assert workspace.memories.get(old.id) == old
