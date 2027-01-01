"""Goes through unconfirmed knowledge with the developer, one memory at a time."""

from collections import Counter
from collections.abc import Sequence
from typing import Annotated

import typer

from devbrain.application.review import Findings
from devbrain.bootstrap import Workspace
from devbrain.domain.errors import NotFoundError, VersionConflictError
from devbrain.domain.memory import Memory, MemoryStatus, MemoryType
from devbrain.presentation.state import State
from devbrain.presentation.views import memory_preview, memory_text

_ANSWERS = ("verify", "archive", "skip", "quit")


def review(
    ctx: typer.Context,
    memory_type: Annotated[list[MemoryType] | None, typer.Option("--type", "-t")] = None,
) -> None:
    """Go through unconfirmed memories one by one: verify, archive or skip each.

    Stale memories come first, then unverified active ones, then candidates. Session summaries
    are left out unless you ask with `--type episodic`. Without a terminal, and with --json,
    this only lists what waits.
    """
    state: State = ctx.obj
    workspace = state.open()
    waiting = workspace.review.unconfirmed(memory_type or ())
    if not waiting or state.json_output or not state.interactive:
        state.table([memory_preview(memory) for memory in waiting])
        return
    done = go_through(workspace, waiting)
    left = len(waiting) - done["verify"] - done["archive"] - done["settled"]
    state.emit(None, f"{done['verify']} verified, {done['archive']} archived, {left} left")


def go_through(workspace: Workspace, waiting: Sequence[Memory]) -> Counter[str]:
    """Every answer is saved at once, so stopping early loses nothing."""
    done: Counter[str] = Counter()
    for number, memory in enumerate(waiting, 1):
        try:
            answer = _decide(workspace, memory.id, f"[{number}/{len(waiting)}]")
        except NotFoundError:  # erased by somebody else meanwhile
            answer = "settled"
        done[answer] += 1
        if answer == "quit":
            break
    return done


def _decide(workspace: Workspace, memory_id: str, place: str) -> str:
    while True:
        memory = workspace.memories.get(memory_id)
        if not memory.needs_review:
            return "settled"
        findings = workspace.review.compare(memory)
        _say(f"\n{place} {memory_text(memory)}")
        _show(findings)
        answer = _ask()
        try:
            if answer == "verify":
                verified = workspace.memories.verify(memory_id, memory.version)
                _report(findings, workspace.review.after_change(verified))
            elif answer == "archive":
                # Choosing it here, with the text in view, is the confirmation.
                workspace.memories.archive(memory_id, memory.version, confirmed=True)
        except VersionConflictError:
            _say("It was changed while you were reading, so nothing was saved. It now says:")
            continue
        return answer


def _ask() -> str:
    while True:
        given = typer.prompt(
            "[v]erify, [a]rchive, [s]kip, [q]uit", default="skip", show_default=False, err=True
        )
        given = given.strip().lower()
        for answer in _ANSWERS:
            if given in (answer, answer[0]):
                return answer
        _say("Please answer v, a, s or q. Enter alone skips.")


def _show(findings: Findings) -> None:
    for pair in findings.conflicts:
        trust = "verified" if pair.second.verified else "unverified"
        _say(f'  Contradicts {trust} "{pair.second.title}" ({pair.second.id}): {pair.reason}')
    for pair in findings.duplicates:
        _say(f'  Similar to "{pair.second.title}" ({pair.second.id}): {pair.reason}')


def _report(before: Findings, after: Findings) -> None:
    """What verifying did to the memories that say the opposite."""
    active = {p.second.id for p in before.conflicts if p.second.status is MemoryStatus.ACTIVE}
    for pair in after.conflicts:
        other = pair.second
        if other.status is MemoryStatus.STALE and other.id in active:
            _say(f'  Marked stale: "{other.title}"')
        elif other.verified:
            _say(
                f'  "{other.title}" is verified too. Keep one: devbrain supersede <old-id> <new-id>'
            )


def _say(text: str) -> None:
    # Where the question goes, so that both stay together when the output is redirected.
    typer.echo(text, err=True)
