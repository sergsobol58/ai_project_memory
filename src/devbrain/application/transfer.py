"""Moves memories between projects and computers as JSON, or to Markdown for reading."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from devbrain.application.memories import MemoryService
from devbrain.application.ports import Clock, Relationship, RelationshipRepository
from devbrain.application.review import ReviewService
from devbrain.domain.errors import ValidationError
from devbrain.domain.memory import Memory, MemoryStatus, MemoryType, RelationType, SourceType

FORMAT = "devbrain-export"
FORMAT_VERSION = 1


@dataclass(frozen=True, slots=True)
class ImportReport:
    added: int
    skipped: int
    """Already here, by ID or by exact text."""


class TransferService:
    def __init__(
        self,
        project_id: str,
        project_name: str,
        memories: MemoryService,
        relationships: RelationshipRepository,
        review: ReviewService,
        clock: Clock,
    ) -> None:
        self._project_id = project_id
        self._project_name = project_name
        self._memories = memories
        self._relationships = relationships
        self._review = review
        self._clock = clock

    def export_data(self) -> dict[str, Any]:
        """Everything except deleted memories and earlier versions."""
        memories = self._memories.everything()
        known = {memory.id for memory in memories}
        relations = {
            relation
            for memory in memories
            for relation in self._relationships.of(memory.id)
            if {relation.source_id, relation.target_id} <= known
        }
        ordered = sorted(relations, key=lambda r: (r.source_id, r.target_id, r.type))
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "project": self._project_name,
            "exported_at": self._clock.now().isoformat(),
            "memories": [_to_data(memory) for memory in memories],
            "relationships": [
                {"source_id": r.source_id, "target_id": r.target_id, "type": r.type.value}
                for r in ordered
            ],
        }

    def export_markdown(self) -> str:
        lines = [f"# Project memory: {self._project_name}"]
        memories = self._memories.everything()
        for kind in MemoryType:
            group = [memory for memory in memories if memory.type is kind]
            if group:
                lines += ["", f"## {kind.value.replace('_', ' ').capitalize()}"]
            for memory in group:
                lines += ["", *_to_markdown(memory)]
        return "\n".join(lines) + "\n"

    def import_data(self, data: Any, *, trusted: bool) -> ImportReport:
        """Check the form of the whole file before saving anything from it."""
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValidationError("this is not a DevBrain export")
        if data.get("version") != FORMAT_VERSION:
            raise ValidationError(f"export version {data.get('version')} is not supported")
        memories = [_from_data(item, self._project_id) for item in _list(data, "memories")]
        relations = [_relationship(item) for item in _list(data, "relationships")]
        added = 0
        for memory in memories:
            adopted = self._memories.adopt(memory, trusted=trusted)
            if adopted is not None:
                self._review.track(adopted)
                added += 1
        for relation in relations:
            if self._memories.exists(relation.source_id) and self._memories.exists(
                relation.target_id
            ):
                self._relationships.add(relation, self._clock.now())
        return ImportReport(added, len(memories) - added)


def _to_data(memory: Memory) -> dict[str, Any]:
    return {
        "id": memory.id,
        "type": memory.type.value,
        "title": memory.title,
        "content": memory.content,
        "reason": memory.reason,
        "scope": memory.scope,
        "tags": list(memory.tags),
        "related_files": list(memory.related_files),
        "related_symbols": list(memory.related_symbols),
        "source_type": memory.source_type.value,
        "source_reference": memory.source_reference,
        "importance": memory.importance,
        "status": memory.status.value,
        "verified": memory.verified,
        "version": memory.version,
        "details": dict(memory.details),
        "branch": memory.branch,
        "expires_at": memory.expires_at and memory.expires_at.isoformat(),
        "stale_reason": memory.stale_reason,
        "created_at": memory.created_at.isoformat(),
        "updated_at": memory.updated_at.isoformat(),
        "last_validated_at": memory.last_validated_at and memory.last_validated_at.isoformat(),
    }


def _from_data(data: Any, project_id: str) -> Memory:
    try:
        validated, expires = data.get("last_validated_at"), data.get("expires_at")
        return Memory(
            id=str(UUID(data["id"])),
            project_id=project_id,
            type=MemoryType(data["type"]),
            title=_text(data, "title"),
            content=_text(data, "content"),
            reason=_text(data, "reason"),
            scope=_text(data, "scope"),
            tags=_texts(data, "tags"),
            related_files=_texts(data, "related_files"),
            related_symbols=_texts(data, "related_symbols"),
            source_type=SourceType(data["source_type"]),
            source_reference=_text(data, "source_reference"),
            importance=float(data.get("importance", 0.5)),
            status=MemoryStatus(data["status"]),
            verified=data.get("verified") is True,
            version=1,  # earlier versions stay in the project they come from
            details=dict(data.get("details") or {}),
            branch=_text(data, "branch"),
            expires_at=_moment(expires) if expires else None,
            stale_reason=_text(data, "stale_reason"),
            created_at=_moment(data["created_at"]),
            updated_at=_moment(data["updated_at"]),
            last_validated_at=_moment(validated) if validated else None,
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValidationError(f"the export holds an invalid memory: {error!r}") from error


def _relationship(data: Any) -> Relationship:
    try:
        return Relationship(
            str(UUID(data["source_id"])), str(UUID(data["target_id"])), RelationType(data["type"])
        )
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValidationError(f"the export holds an invalid relationship: {error!r}") from error


def _list(data: Mapping[str, Any], key: str) -> Sequence[Any]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValidationError(f'"{key}" in the export is not a list')
    return value


def _text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise TypeError(f"{key} is not text")
    return value


def _texts(data: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TypeError(f"{key} is not a list of texts")
    return tuple(value)


def _moment(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("a time has no time zone")
    return moment.astimezone(UTC)


def _to_markdown(memory: Memory) -> list[str]:
    trust = "verified" if memory.verified else "unverified"
    lines = [
        f"### {' '.join(memory.title.split())}",
        "",
        f"*{memory.status}, {trust}, {memory.source_type}, updated {memory.updated_at:%Y-%m-%d}*",
        "",
        memory.content,
    ]
    if memory.stale_reason:
        lines += ["", f"**Possibly outdated:** {memory.stale_reason}"]
    if memory.reason:
        lines += ["", f"**Reason:** {memory.reason}"]
    for key, value in memory.details.items():
        text = "; ".join(map(str, value)) if isinstance(value, list | tuple) else str(value)
        lines += ["", f"**{str(key).replace('_', ' ').capitalize()}:** {text}"]
    if memory.related_files:
        lines += ["", f"**Files:** {', '.join(memory.related_files)}"]
    source = f"; {memory.source_reference}" if memory.source_reference else ""
    return [*lines, "", f"**Source:** memory {memory.id}{source}"]
