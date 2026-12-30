"""The memory entity and its lifecycle rules."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from devbrain.domain.errors import ConfirmationRequiredError, ValidationError

MAX_TITLE = 200
MAX_TEXT = 20_000
MAX_DETAILS = 40_000
MAX_ITEMS = 50
MAX_ITEM = 500


class MemoryType(StrEnum):
    PROJECT = "project"
    ARCHITECTURE = "architecture"
    DECISION = "decision"
    CONSTRAINT = "constraint"
    SEMANTIC = "semantic"
    EPISODIC = "episodic"
    PROCEDURE = "procedure"
    ERROR = "error"
    PREFERENCE = "preference"
    REJECTED_SOLUTION = "rejected_solution"


class MemoryStatus(StrEnum):
    CANDIDATE = "candidate"
    ACTIVE = "active"
    STALE = "stale"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"
    DELETED = "deleted"


class SourceType(StrEnum):
    USER_CONFIRMED = "user_confirmed"
    PROJECT_DOCUMENTATION = "project_documentation"
    SOURCE_DERIVED = "source_derived"
    AGENT_GENERATED = "agent_generated"
    UNVERIFIED_ASSUMPTION = "unverified_assumption"


class RelationType(StrEnum):
    RELATED_TO = "related_to"
    DEPENDS_ON = "depends_on"
    CONTRADICTS = "contradicts"
    SUPERSEDES = "supersedes"
    EXPLAINS = "explains"
    CAUSED_BY = "caused_by"
    RESOLVED_BY = "resolved_by"
    APPLIES_TO = "applies_to"
    DERIVED_FROM = "derived_from"


CURRENT_STATUSES = frozenset({MemoryStatus.CANDIDATE, MemoryStatus.ACTIVE, MemoryStatus.STALE})

_S = MemoryStatus
_TRANSITIONS: Mapping[MemoryStatus, frozenset[MemoryStatus]] = {
    _S.CANDIDATE: frozenset({_S.ACTIVE, _S.SUPERSEDED, _S.ARCHIVED, _S.DELETED}),
    _S.ACTIVE: frozenset({_S.STALE, _S.SUPERSEDED, _S.ARCHIVED, _S.DELETED}),
    _S.STALE: frozenset({_S.ACTIVE, _S.SUPERSEDED, _S.ARCHIVED, _S.DELETED}),
    _S.SUPERSEDED: frozenset({_S.ARCHIVED, _S.DELETED}),
    _S.ARCHIVED: frozenset({_S.ACTIVE, _S.DELETED}),
    _S.DELETED: frozenset(),
}

EDITABLE_FIELDS = frozenset(
    {
        "title",
        "content",
        "reason",
        "scope",
        "tags",
        "related_files",
        "related_symbols",
        "source_reference",
        "importance",
        "details",
        "expires_at",
    }
)


def _text_size(value: Any) -> int:
    if isinstance(value, Mapping):
        return sum(_text_size(key) + _text_size(item) for key, item in value.items())
    if isinstance(value, list | tuple):
        return sum(map(_text_size, value))
    return len(str(value))


def initial_status(source: SourceType) -> MemoryStatus:
    """Generated or assumed knowledge waits for review; the rest is active at once."""
    if source in (SourceType.AGENT_GENERATED, SourceType.UNVERIFIED_ASSUMPTION):
        return MemoryStatus.CANDIDATE
    return MemoryStatus.ACTIVE


@dataclass(frozen=True, slots=True)
class Memory:
    id: str
    project_id: str
    type: MemoryType
    title: str
    content: str
    source_type: SourceType
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    reason: str = ""
    scope: str = ""
    tags: tuple[str, ...] = ()
    related_files: tuple[str, ...] = ()
    related_symbols: tuple[str, ...] = ()
    source_reference: str = ""
    importance: float = 0.5
    verified: bool = False
    version: int = 1
    last_validated_at: datetime | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    branch: str = ""
    """Where it was saved; empty outside Git."""
    expires_at: datetime | None = None
    stale_reason: str = ""
    """Why it may be outdated; empty unless it is stale."""

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValidationError("title must not be empty")
        if len(self.title) > MAX_TITLE:
            raise ValidationError(f"title is longer than {MAX_TITLE} characters")
        if not self.content.strip():
            raise ValidationError("content must not be empty")
        for name in ("content", "reason", "scope", "source_reference", "branch", "stale_reason"):
            if len(getattr(self, name)) > MAX_TEXT:
                raise ValidationError(f"{name} is longer than {MAX_TEXT} characters")
        for name in ("tags", "related_files", "related_symbols"):
            items = getattr(self, name)
            if len(items) > MAX_ITEMS:
                raise ValidationError(f"{name} has more than {MAX_ITEMS} items")
            if any(not item.strip() or len(item) > MAX_ITEM for item in items):
                raise ValidationError(f"{name} items must have 1 to {MAX_ITEM} characters")
        if _text_size(self.details) > MAX_DETAILS:
            raise ValidationError(f"details hold more than {MAX_DETAILS} characters")
        if not 0 <= self.importance <= 1:
            raise ValidationError("importance must be between 0 and 1")

    @property
    def needs_review(self) -> bool:
        """Whether the user has not confirmed it, or something it relies on has changed."""
        unconfirmed = not self.verified or self.status is MemoryStatus.STALE
        return unconfirmed and self.status in CURRENT_STATUSES

    def edit(self, changes: Mapping[str, Any], now: datetime, *, confirmed: bool) -> "Memory":
        """Return the next version. Editing verified knowledge needs confirmation."""
        if unknown := set(changes) - EDITABLE_FIELDS:
            raise ValidationError(f"cannot change: {', '.join(sorted(unknown))}")
        if not changes:
            raise ValidationError("no changes given")
        if self.status is MemoryStatus.DELETED:
            raise ValidationError("a deleted memory cannot be changed")
        self._require_confirmation(confirmed, "changing")
        return replace(self, **changes, version=self.version + 1, updated_at=now, verified=False)

    def verify(self, now: datetime) -> "Memory":
        if self.status is not MemoryStatus.ACTIVE:
            self._check_transition(MemoryStatus.ACTIVE)
        expired = self.expires_at is not None and self.expires_at <= now
        return replace(
            self,
            status=MemoryStatus.ACTIVE,
            expires_at=None if expired else self.expires_at,
            stale_reason="",
            verified=True,
            last_validated_at=now,
            updated_at=now,
            version=self.version + 1,
        )

    def move_to(
        self, status: MemoryStatus, now: datetime, *, confirmed: bool, stale_reason: str = ""
    ) -> "Memory":
        self._check_transition(status)
        self._require_confirmation(confirmed, f"moving to {status}")
        return replace(
            self,
            status=status,
            stale_reason=stale_reason,
            updated_at=now,
            version=self.version + 1,
        )

    def _check_transition(self, status: MemoryStatus) -> None:
        if status not in _TRANSITIONS[self.status]:
            raise ValidationError(f"a memory cannot go from {self.status} to {status}")

    def _require_confirmation(self, confirmed: bool, action: str) -> None:
        if self.verified and not confirmed:
            raise ConfirmationRequiredError(
                f"memory {self.id} is verified; {action} needs the user's explicit confirmation"
            )
