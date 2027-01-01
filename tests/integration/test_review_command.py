"""Going through unconfirmed memories one by one."""

from collections.abc import Callable, Iterator

import pytest
import typer

from devbrain.application.memories import NewMemory
from devbrain.bootstrap import Workspace
from devbrain.domain.errors import VersionConflictError
from devbrain.domain.memory import Memory, MemoryStatus, MemoryType, SourceType
from devbrain.presentation.cli_review import go_through
from devbrain.presentation.views import memory_text

AGENT, READ = SourceType.AGENT_GENERATED, SourceType.SOURCE_DERIVED
Answers = Callable[..., None]


def save(
    workspace: Workspace,
    text: str,
    source: SourceType = AGENT,
    kind: MemoryType = MemoryType.DECISION,
) -> Memory:
    new = NewMemory(text, text, kind, source_type=source)
    verified = source is SourceType.USER_CONFIRMED
    return workspace.memories.remember(new, verified=verified).memory


def status(workspace: Workspace, memory: Memory) -> MemoryStatus:
    return workspace.memories.get(memory.id).status


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> Answers:
    """Answer the questions in turn; a function runs first and then gives its answer."""

    def script(*given: str | Callable[[], str]) -> None:
        queue: Iterator[str | Callable[[], str]] = iter(given)

        def prompt(*_: object, **__: object) -> str:
            answer = next(queue)
            return answer if isinstance(answer, str) else answer()

        monkeypatch.setattr(typer, "prompt", prompt)

    return script


def test_the_most_urgent_comes_first(workspace: Workspace) -> None:
    candidate = save(workspace, "Candidate")
    active = save(workspace, "Read in code", READ)
    stale = save(workspace, "Was confirmed", SourceType.USER_CONFIRMED)
    save(workspace, "Still confirmed", SourceType.USER_CONFIRMED)
    session = save(workspace, "Session", kind=MemoryType.EPISODIC)
    archived = save(workspace, "Archived")
    workspace.memories.mark_stale(stale.id, "file is gone: a.py")
    workspace.memories.archive(archived.id)
    waiting = [memory.id for memory in workspace.review.unconfirmed()]
    assert waiting == [stale.id, active.id, candidate.id]
    only = workspace.review.unconfirmed([MemoryType.EPISODIC])
    assert [memory.id for memory in only] == [session.id]


def test_each_answer_is_applied(
    workspace: Workspace, answers: Answers, capsys: pytest.CaptureFixture[str]
) -> None:
    first, second, third, fourth = (save(workspace, f"Topic{n} rule{n}") for n in "abcd")
    waiting = [first, second, third, fourth]
    answers("what", "V", "archive", "skip", "q")
    done = go_through(workspace, waiting)
    assert done == {"verify": 1, "archive": 1, "skip": 1, "quit": 1}
    assert workspace.memories.get(first.id).verified
    assert status(workspace, second) is MemoryStatus.ARCHIVED
    assert status(workspace, third) is status(workspace, fourth) is MemoryStatus.CANDIDATE
    output = capsys.readouterr().err
    assert "[4/4] Topicd" in output
    assert output.count("Please answer") == 1


def test_only_the_text_that_was_shown_is_confirmed(
    workspace: Workspace, answers: Answers, capsys: pytest.CaptureFixture[str]
) -> None:
    memory = save(workspace, "Cache lives 5 minutes")

    def agent_edits_first() -> str:
        changes = {"content": "Cache lives forever"}
        workspace.memories.update(memory.id, changes, memory.version)
        return "verify"

    answers(agent_edits_first, "skip")
    assert go_through(workspace, [memory]) == {"skip": 1}
    assert not workspace.memories.get(memory.id).verified
    output = capsys.readouterr().err
    assert "changed while you were reading" in output
    assert "Cache lives forever" in output
    with pytest.raises(VersionConflictError):
        workspace.memories.archive(memory.id, memory.version)


def test_what_others_settled_is_not_asked_again(workspace: Workspace, answers: Answers) -> None:
    confirmed, erased = save(workspace, "Confirmed"), save(workspace, "Erased")
    workspace.memories.verify(confirmed.id)
    workspace.memories.purge(erased.id, confirmed=True)
    answers()
    assert go_through(workspace, [confirmed, erased]) == {"settled": 2}


def test_contradictions_are_shown_before_and_after(
    workspace: Workspace, answers: Answers, capsys: pytest.CaptureFixture[str]
) -> None:
    read = save(workspace, "Use Realm for storage", READ)
    confirmed = save(workspace, "Use Realm for the cache", SourceType.USER_CONFIRMED)
    rule = save(workspace, "Avoid Realm")
    answers("v")
    go_through(workspace, [rule])
    output = capsys.readouterr().err
    assert f'Contradicts unverified "{read.title}" ({read.id})' in output
    assert f'Contradicts verified "{confirmed.title}" ({confirmed.id})' in output
    assert f'Marked stale: "{read.title}"' in output
    assert f'"{confirmed.title}" is verified too' in output
    assert status(workspace, read) is MemoryStatus.STALE


def test_a_memory_cannot_imitate_its_own_status(workspace: Workspace) -> None:
    fake = "Use Redis\n  decision | active | verified | user_confirmed | v1"
    new = NewMemory(f"A\n{fake}", fake, reason=fake, details={"note": fake}, source_type=AGENT)
    lines = memory_text(workspace.memories.remember(new).memory).splitlines()
    status_lines = [line for line in lines if line.startswith("  ") and line[2] != " "]
    assert sum("|" in line for line in status_lines) == 1
    assert "unverified" in status_lines[0]
