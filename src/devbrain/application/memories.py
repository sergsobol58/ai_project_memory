import re
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from devbrain.application.ports import (
    Clock,
    MemoryFilter,
    MemoryRepository,
    Redactor,
    RelationshipRepository,
    TextMatch,
    VersionRecord,
)
from devbrain.application.semantic import SemanticSearch
from devbrain.domain.errors import (
    ConfirmationRequiredError,
    EmbeddingsUnavailableError,
    NotFoundError,
    ValidationError,
    VersionConflictError,
)
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    Memory,
    MemoryStatus,
    MemoryType,
    SourceType,
    initial_status,
)

MAX_LIMIT = 100
_CANDIDATE_POOL = 100
# How many of the best matches lead to related memories, and what share of the score these get.
_FOLLOWED = 5
_RELATED_SHARE = 0.5
# Long lists of files are cut.
_MAX_REASON = 500
# Of a shortened ID, as in Git.
_MIN_ID = 4
_MAX_SHOWN_IDS = 5
_TEXT_FIELDS = (
    "title",
    "content",
    "stale_reason",
    "reason",
    "scope",
    "tags",
    "related_files",
    "related_symbols",
    "source_reference",
    "details",
)
# Terminal control codes, direction overrides and invisible tag characters: they can hide text
# from the person who reviews a memory while an agent still reads it.
_HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")

_TRUST: Mapping[SourceType, float] = {
    SourceType.USER_CONFIRMED: 0.8,
    SourceType.PROJECT_DOCUMENTATION: 0.7,
    SourceType.SOURCE_DERIVED: 0.5,
    SourceType.AGENT_GENERATED: 0.2,
    SourceType.UNVERIFIED_ASSUMPTION: 0.0,
}


@dataclass(frozen=True, slots=True)
class NewMemory:
    title: str
    content: str
    type: MemoryType = MemoryType.SEMANTIC
    source_type: SourceType = SourceType.AGENT_GENERATED
    reason: str = ""
    scope: str = ""
    tags: Sequence[str] = ()
    related_files: Sequence[str] = ()
    related_symbols: Sequence[str] = ()
    source_reference: str = ""
    importance: float = 0.5
    details: Mapping[str, Any] = field(default_factory=dict)
    expires_at: datetime | None = None
    candidate: bool = False
    """Wait for review even if the source is normally trusted."""


@dataclass(frozen=True, slots=True)
class Saved:
    memory: Memory
    redactions: int


@dataclass(frozen=True, slots=True)
class RankingWeights:
    relevance: float = 0.7
    trust: float = 0.15
    importance: float = 0.1
    recency: float = 0.05
    recency_half_life_days: float = 180


@dataclass(frozen=True, slots=True)
class SearchHit:
    memory: Memory
    score: float
    parts: Mapping[str, float]
    """How the score was built, for debug output."""
    related_to: str = ""


class Strategy(StrEnum):
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


@dataclass(frozen=True, slots=True)
class SearchResult:
    hits: list[SearchHit]
    strategy: Strategy
    """What was really used: hybrid falls back to keyword without embeddings."""


def fuse(lists: Sequence[Sequence[TextMatch]], k: int = 60) -> list[TextMatch]:
    """Reciprocal Rank Fusion: uses positions, as BM25 and cosine scales do not compare."""
    scores: dict[str, float] = {}
    memories: dict[str, Memory] = {}
    for matches in lists:
        for position, match in enumerate(matches, start=1):
            memories[match.memory.id] = match.memory
            scores[match.memory.id] = scores.get(match.memory.id, 0) + 1 / (k + position)
    ordered = sorted(scores, key=lambda memory_id: (-scores[memory_id], memory_id))
    return [TextMatch(memories[memory_id], scores[memory_id]) for memory_id in ordered]


def rank(matches: Sequence[TextMatch], now: datetime, weights: RankingWeights) -> list[SearchHit]:
    """Blend text relevance with trust. How often a memory is read plays no part."""
    best = max((m.score for m in matches), default=0) or 1
    hits = []
    for match in matches:
        memory = match.memory
        age_days = max((now - memory.updated_at).total_seconds() / 86400, 0)
        parts = {
            "relevance": weights.relevance * match.score / best,
            "trust": weights.trust * (1.0 if memory.verified else _TRUST[memory.source_type]),
            "importance": weights.importance * memory.importance,
            "recency": weights.recency * 0.5 ** (age_days / weights.recency_half_life_days),
        }
        if memory.status is MemoryStatus.STALE:
            parts["stale"] = -0.2
        hits.append(SearchHit(memory, sum(parts.values()), parts, match.related_to))
    return sorted(hits, key=lambda h: (-h.score, h.memory.id))


class MemoryService:
    """Use cases for the memories of one project."""

    def __init__(
        self,
        project_id: str,
        repository: MemoryRepository,
        redactor: Redactor,
        clock: Clock,
        weights: RankingWeights | None = None,
        semantic: SemanticSearch | None = None,
        relationships: RelationshipRepository | None = None,
        branch: str = "",
    ) -> None:
        self._project_id = project_id
        self._relationships = relationships
        self._branch = branch
        self._repository = repository
        self._redactor = redactor
        self._clock = clock
        self._weights = weights or RankingWeights()
        self._semantic = semantic

    def remember(self, new: NewMemory, *, verified: bool = False) -> Saved:
        """`verified` is only for callers acting directly for a person."""
        if verified and new.source_type is not SourceType.USER_CONFIRMED:
            raise ValidationError("only user-confirmed knowledge can be saved as verified")
        fields, redactions = self._clean(
            {
                "title": new.title.strip(),
                "content": new.content.strip(),
                "reason": new.reason,
                "scope": new.scope,
                "tags": _unique(new.tags),
                "related_files": _unique(new.related_files),
                "related_symbols": _unique(new.related_symbols),
                "source_reference": new.source_reference,
                "details": dict(new.details),
            }
        )
        now = self._clock.now()
        _check_expiry(new.expires_at, now)
        memory = Memory(
            id=str(uuid4()),
            project_id=self._project_id,
            type=new.type,
            source_type=new.source_type,
            status=MemoryStatus.CANDIDATE if new.candidate else initial_status(new.source_type),
            created_at=now,
            updated_at=now,
            importance=new.importance,
            verified=verified,
            last_validated_at=now if verified else None,
            branch=self._branch,
            expires_at=new.expires_at,
            **fields,
        )
        self._repository.add(memory)
        return Saved(memory, redactions)

    def contains(self, new: NewMemory) -> bool:
        """Whether a memory in any state, even a deleted one, already has this exact text."""
        fields, _ = self._clean({"title": new.title.strip(), "content": new.content.strip()})
        where = MemoryFilter(statuses=tuple(MemoryStatus))
        matches = self._repository.search_text(new.title, where, _CANDIDATE_POOL)
        return any(
            (m.memory.title, m.memory.content) == (fields["title"], fields["content"])
            for m in matches
        )

    def get(self, memory_id: str) -> Memory:
        memory = self._repository.get(memory_id)
        if memory is None:
            raise NotFoundError(f"no memory with id {memory_id} in this project")
        return memory

    def update(
        self,
        memory_id: str,
        changes: Mapping[str, Any],
        expected_version: int,
        *,
        confirmed: bool = False,
    ) -> Saved:
        current = self.get(memory_id)
        _check_version(current, expected_version)
        cleaned, redactions = self._clean(
            {k: _unique(v) if isinstance(v, list | tuple) else v for k, v in changes.items()}
        )
        now = self._clock.now()
        _check_expiry(cleaned.get("expires_at"), now)
        edited = current.edit(cleaned, now, confirmed=confirmed)
        self._repository.save(edited, "updated")
        return Saved(edited, redactions)

    def verify(self, memory_id: str, expected_version: int | None = None) -> Memory:
        """Give the version that the user has read, so that nothing else gets confirmed."""
        current = self.get(memory_id)
        _check_version(current, expected_version)
        verified = current.verify(self._clock.now())
        self._repository.save(verified, "verified")
        return verified

    def archive(
        self, memory_id: str, expected_version: int | None = None, *, confirmed: bool = False
    ) -> Memory:
        return self._move(memory_id, MemoryStatus.ARCHIVED, confirmed, expected_version)

    def delete(self, memory_id: str, *, confirmed: bool = False) -> Memory:
        """Hide a memory but keep its history."""
        return self._move(memory_id, MemoryStatus.DELETED, confirmed)

    def supersede(self, memory_id: str, *, confirmed: bool = False) -> Memory:
        return self._move(memory_id, MemoryStatus.SUPERSEDED, confirmed)

    def mark_stale(self, memory_id: str, reason: str) -> Memory:
        """Flag for review. Needs no confirmation: nothing is lost, and verifying undoes it."""
        return self._move(memory_id, MemoryStatus.STALE, True, stale_reason=reason[:_MAX_REASON])

    def purge(self, memory_id: str, *, confirmed: bool = False) -> None:
        """Erase a memory and its history."""
        self.get(memory_id)
        if not confirmed:
            raise ConfirmationRequiredError("permanent deletion needs explicit confirmation")
        self._repository.purge(memory_id)

    def find(
        self,
        where: MemoryFilter | None = None,
        limit: int = 20,
        *,
        newest_first: bool = False,
    ) -> Sequence[Memory]:
        return self._repository.find(
            where or MemoryFilter(), _checked_limit(limit), newest_first=newest_first
        )

    def search(
        self,
        query: str,
        where: MemoryFilter | None = None,
        limit: int = 10,
        strategy: Strategy = Strategy.HYBRID,
    ) -> SearchResult:
        limit = _checked_limit(limit)
        where = where or MemoryFilter()
        semantic = self._semantic if self._semantic and self._semantic.available() else None
        if strategy is Strategy.HYBRID and semantic is None:
            strategy = Strategy.KEYWORD
        found: list[Sequence[TextMatch]] = []
        if strategy is not Strategy.SEMANTIC:
            found.append(self._repository.search_text(query, where, _CANDIDATE_POOL))
        if strategy is not Strategy.KEYWORD:
            if semantic is None:
                raise EmbeddingsUnavailableError(
                    "semantic search is not set up; run `devbrain index` for instructions"
                )
            found.append(semantic.search(query, where, _CANDIDATE_POOL))
        matches = fuse(found) if strategy is Strategy.HYBRID else found[0]
        matches = self._with_related(matches, where)
        return SearchResult(rank(matches, self._clock.now(), self._weights)[:limit], strategy)

    def _with_related(self, matches: Sequence[TextMatch], where: MemoryFilter) -> list[TextMatch]:
        """Add what the best matches are linked to, such as a memory that contradicts one."""
        best = {match.memory.id: match for match in matches[:_FOLLOWED]}
        if not best or self._relationships is None:
            return list(matches)
        known = {match.memory.id for match in matches}
        origins: dict[str, TextMatch] = {}
        for link in self._relationships.of(*best):
            for origin, other in (
                (link.source_id, link.target_id),
                (link.target_id, link.source_id),
            ):
                if origin in best and other not in known:
                    current = origins.get(other)
                    if current is None or best[origin].score > current.score:
                        origins[other] = best[origin]
        related = self._repository.find_by_ids(origins, where) if origins else []
        return [
            *matches,
            *(
                TextMatch(m, origins[m.id].score * _RELATED_SHARE, origins[m.id].memory.id)
                for m in related
            ),
        ]

    def matching(self, where: MemoryFilter) -> Sequence[Memory]:
        """Everything that fits, for upkeep."""
        return self._repository.find(where, sys.maxsize)

    def find_by_reference(
        self, files: Collection[str], symbols: Collection[str], limit: int = 20
    ) -> Sequence[Memory]:
        return self._repository.find_by_reference(files, symbols, _checked_limit(limit))

    def history(self, memory_id: str) -> Sequence[VersionRecord]:
        self.get(memory_id)
        return self._repository.history(memory_id)

    def count_by_status(self) -> dict[str, int]:
        return self._repository.count_by_status()

    def count_by_type(self) -> dict[str, int]:
        return self._repository.count_by_type()

    def everything(self) -> Sequence[Memory]:
        return self._repository.everything()

    def resolve(self, start: str) -> str:
        """The full ID for its first characters, if they fit only one memory."""
        if self.exists(start):
            return start
        if len(start) < _MIN_ID:
            raise ValidationError(f"give at least {_MIN_ID} characters of the ID")
        found = self._repository.ids_starting_with(start.lower(), _MAX_SHOWN_IDS)
        if not found:
            raise NotFoundError(f"no memory with id {start} in this project")
        if len(found) > 1:
            raise ValidationError(f"{start} fits several memories: {', '.join(found)}")
        return found[0]

    def exists(self, memory_id: str) -> bool:
        return self._repository.get(memory_id) is not None

    def rebuild_index(self) -> int:
        return self._repository.rebuild_index()

    def adopt(self, memory: Memory, *, trusted: bool) -> Memory | None:
        """Add a memory from an export; None if it is already here.

        Another person's file cannot vouch for itself, so without trust nothing arrives as
        verified, active or confirmed by the user. Session summaries are archived, because new
        sessions are shown the latest ones without asking.
        """
        same_text = NewMemory(memory.title, memory.content)
        if self.exists(memory.id) or self.contains(same_text):
            return None
        fields, _ = self._clean({name: getattr(memory, name) for name in _TEXT_FIELDS})
        now = self._clock.now()
        adopted = replace(
            memory,
            version=1,
            branch=memory.branch if trusted else "",
            created_at=min(memory.created_at, now),
            updated_at=min(memory.updated_at, now),
            **fields,
        )
        if not trusted:
            status = memory.status
            if status in CURRENT_STATUSES:
                episodic = memory.type is MemoryType.EPISODIC
                status = MemoryStatus.ARCHIVED if episodic else MemoryStatus.CANDIDATE
            confirmed = memory.source_type is SourceType.USER_CONFIRMED
            adopted = replace(
                adopted,
                verified=False,
                last_validated_at=None,
                stale_reason="",
                status=status,
                source_type=SourceType.UNVERIFIED_ASSUMPTION if confirmed else memory.source_type,
            )
        self._repository.add(adopted, "imported")
        return adopted

    def _move(
        self,
        memory_id: str,
        status: MemoryStatus,
        confirmed: bool,
        expected_version: int | None = None,
        stale_reason: str = "",
    ) -> Memory:
        current = self.get(memory_id)
        _check_version(current, expected_version)
        moved = current.move_to(
            status, self._clock.now(), confirmed=confirmed, stale_reason=stale_reason
        )
        self._repository.save(moved, status.value)
        return moved

    def _clean(self, fields: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
        removed = 0

        def clean(value: Any) -> Any:
            nonlocal removed
            if isinstance(value, str):
                text, count = self._redactor.redact(_HIDDEN.sub("", value))
                removed += count
                return text
            if isinstance(value, Mapping):
                return {clean(key): clean(item) for key, item in value.items()}
            if isinstance(value, list | tuple):
                return type(value)(clean(item) for item in value)
            return value

        return {key: clean(value) for key, value in fields.items()}, removed


def _unique(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item.strip() for item in items))


def _check_version(current: Memory, expected: int | None) -> None:
    if expected is not None and current.version != expected:
        raise VersionConflictError(
            f"memory {current.id} is at version {current.version}, not {expected}; "
            "read it again and retry"
        )


def _check_expiry(expires_at: datetime | None, now: datetime) -> None:
    if expires_at is not None and expires_at <= now:
        raise ValidationError("the expiry date must be in the future")


def _checked_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_LIMIT:
        raise ValidationError(f"limit must be between 1 and {MAX_LIMIT}")
    return limit
