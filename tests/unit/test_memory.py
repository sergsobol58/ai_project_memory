from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from devbrain.application.memories import RankingWeights, rank
from devbrain.application.ports import TextMatch
from devbrain.domain.errors import ConfirmationRequiredError, ValidationError
from devbrain.domain.memory import (
    Memory,
    MemoryStatus,
    MemoryType,
    SourceType,
    initial_status,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LATER = NOW + timedelta(days=1)
MEMORY = Memory(
    id="m1",
    project_id="p1",
    type=MemoryType.DECISION,
    title="Navigation",
    content="Use FlowStacks",
    source_type=SourceType.USER_CONFIRMED,
    status=MemoryStatus.ACTIVE,
    created_at=NOW,
    updated_at=NOW,
)


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "  "},
        {"content": ""},
        {"title": "x" * 201},
        {"content": "x" * 20_001},
        {"importance": 1.1},
        {"tags": ("",)},
        {"tags": tuple(map(str, range(51)))},
    ],
)
def test_invalid_fields_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        replace(MEMORY, **bad)  # type: ignore[arg-type]


def test_generated_knowledge_starts_as_candidate() -> None:
    assert initial_status(SourceType.AGENT_GENERATED) is MemoryStatus.CANDIDATE
    assert initial_status(SourceType.UNVERIFIED_ASSUMPTION) is MemoryStatus.CANDIDATE
    assert initial_status(SourceType.USER_CONFIRMED) is MemoryStatus.ACTIVE


def test_edit_makes_a_new_unverified_version() -> None:
    verified = MEMORY.verify(NOW)
    with pytest.raises(ConfirmationRequiredError):
        verified.edit({"content": "Use NavigationStack"}, LATER, confirmed=False)
    edited = verified.edit({"content": "Use NavigationStack"}, LATER, confirmed=True)
    assert (edited.version, edited.verified, edited.updated_at) == (3, False, LATER)
    assert verified.content == "Use FlowStacks"


@pytest.mark.parametrize("changes", [{}, {"verified": True}, {"status": "active"}, {"id": "x"}])
def test_edit_cannot_bypass_the_lifecycle(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        MEMORY.edit(changes, LATER, confirmed=True)


def test_transitions() -> None:
    archived = MEMORY.move_to(MemoryStatus.ARCHIVED, LATER, confirmed=False)
    assert archived.verify(LATER).status is MemoryStatus.ACTIVE
    with pytest.raises(ValidationError):
        archived.move_to(MemoryStatus.STALE, LATER, confirmed=True)
    deleted = MEMORY.move_to(MemoryStatus.DELETED, LATER, confirmed=False)
    with pytest.raises(ValidationError):
        deleted.verify(LATER)
    with pytest.raises(ValidationError):
        deleted.edit({"title": "x"}, LATER, confirmed=True)
    with pytest.raises(ConfirmationRequiredError):
        MEMORY.verify(NOW).move_to(MemoryStatus.SUPERSEDED, LATER, confirmed=False)


def test_ranking_prefers_verified_and_current() -> None:
    guess = replace(MEMORY, id="guess", source_type=SourceType.AGENT_GENERATED)
    verified = replace(MEMORY, id="verified", verified=True)
    stale = replace(MEMORY, id="stale", status=MemoryStatus.STALE)
    hits = rank([TextMatch(m, 2.0) for m in (stale, guess, verified)], NOW, RankingWeights())
    assert [hit.memory.id for hit in hits] == ["verified", "guess", "stale"]
    assert hits[0].score == pytest.approx(sum(hits[0].parts.values()))
    assert rank([], NOW, RankingWeights()) == []


def test_ranking_keeps_strong_relevance_ahead_of_trust() -> None:
    weak = replace(MEMORY, id="weak", verified=True, importance=1.0)
    strong = replace(MEMORY, id="strong", source_type=SourceType.AGENT_GENERATED)
    hits = rank([TextMatch(weak, 1.0), TextMatch(strong, 10.0)], NOW, RankingWeights())
    assert hits[0].memory.id == "strong"
