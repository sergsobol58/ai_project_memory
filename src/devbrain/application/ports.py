"""Interfaces the application needs. Infrastructure implements them."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from devbrain.domain.memory import CURRENT_STATUSES, Memory, MemoryStatus, MemoryType, RelationType
from devbrain.domain.project import Project, ProjectLocation


@dataclass(frozen=True, slots=True)
class MemoryFilter:
    types: Collection[MemoryType] = ()
    statuses: Collection[MemoryStatus] = CURRENT_STATUSES
    tags: Collection[str] = ()
    scope: str | None = None
    updated_before: datetime | None = None
    expired_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class TextMatch:
    memory: Memory
    score: float
    """Higher is better. Comparable only within one result list."""
    related_to: str = ""
    """The match that led here, if the query itself did not."""


@dataclass(frozen=True, slots=True)
class VersionRecord:
    version: int
    change: str
    changed_at: datetime
    memory: Memory


class MemoryRepository(Protocol):
    def add(self, memory: Memory, change: str = "created") -> None: ...

    def get(self, memory_id: str) -> Memory | None: ...

    def ids_starting_with(self, start: str, limit: int) -> Sequence[str]: ...

    def save(self, memory: Memory, change: str) -> None:
        """Store the next version; fail if another writer stored it first."""

    def purge(self, memory_id: str) -> None: ...

    def find(
        self, where: MemoryFilter, limit: int, *, newest_first: bool = False
    ) -> Sequence[Memory]:
        """Verified and important first, unless asked for the newest."""

    def find_by_ids(self, ids: Collection[str], where: MemoryFilter) -> Sequence[Memory]: ...

    def search_text(self, query: str, where: MemoryFilter, limit: int) -> Sequence[TextMatch]: ...

    def find_by_reference(
        self, files: Collection[str], symbols: Collection[str], limit: int
    ) -> Sequence[Memory]: ...

    def history(self, memory_id: str) -> Sequence[VersionRecord]: ...

    def count_by_status(self) -> dict[str, int]: ...

    def count_by_type(self) -> dict[str, int]:
        """Current memories only."""

    def everything(self) -> Sequence[Memory]:
        """All memories that are not deleted."""

    def rebuild_index(self) -> int: ...


@dataclass(frozen=True, slots=True)
class Relationship:
    source_id: str
    target_id: str
    type: RelationType

    def other(self, memory_id: str) -> str:
        return self.target_id if memory_id == self.source_id else self.source_id


class RelationshipRepository(Protocol):
    def add(self, relationship: Relationship, now: datetime) -> None: ...

    def of(self, *memory_ids: str) -> Sequence[Relationship]: ...

    def with_type(self, kind: RelationType) -> Sequence[Relationship]: ...


class Tracker(Protocol):
    """Remembers a state by name, such as file hashes, from when a memory was last confirmed."""

    def store(self, memory_id: str, states: Mapping[str, str]) -> None: ...

    def all(self) -> Mapping[str, Mapping[str, str]]: ...


class ProjectFiles(Protocol):
    def fingerprint(self, path: str) -> str | None:
        """Hash of the contents, or None when there is no such file in the project."""

    def mention(self, paths: Collection[str], text: str) -> bool: ...

    def moved_to(self, path: str) -> str | None:
        """Where a missing file went, if the project's history tells."""


class ProjectDependencies(Protocol):
    def versions(self) -> Mapping[str, str]:
        """Locked versions of direct dependencies, by lower-case name with hyphens."""


@dataclass(frozen=True, slots=True)
class Commit:
    id: str
    message: str


class ProjectHistory(Protocol):
    def commits(self, after: str | None = None) -> Sequence[Commit]:
        """Recent commits, oldest first; only those after a known one if it is given."""


class BackupStore(Protocol):
    def all(self) -> Sequence[Path]:
        """Oldest first."""

    def remove(self, path: Path) -> None: ...


class ProjectDocuments(Protocol):
    def find(self, patterns: Sequence[str]) -> Sequence[str]: ...

    def fingerprint(self, path: str) -> str | None: ...

    def read(self, path: str) -> str | None: ...


class DocumentIndex(Protocol):
    """Which version of each document was already read."""

    def all(self) -> Mapping[str, str]: ...

    def store(self, path: str, content_hash: str) -> None: ...


class EmbeddingProvider(Protocol):
    @property
    def model(self) -> str: ...

    def available(self) -> bool:
        """Whether embedding works now, without a download."""

    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


class VectorIndex(Protocol):
    def clear(self) -> None: ...

    def pending(self, model: str, limit: int) -> Sequence[Memory]:
        """Current memories whose text has no up-to-date vector from this model."""

    def store(self, model: str, items: Sequence[tuple[Memory, Sequence[float]]]) -> None: ...

    def search(
        self,
        model: str,
        vector: Sequence[float],
        where: MemoryFilter,
        limit: int,
        min_similarity: float,
    ) -> Sequence[TextMatch]: ...


class ProjectRegistry(Protocol):
    def find(self, identity: str) -> Project | None: ...

    def get(self, project_id: str) -> Project | None: ...

    def add(self, project: Project, identity: str) -> Project:
        """Register, or return the project another process registered first."""

    def link(self, project_id: str, identity: str) -> None: ...


class ProjectLocator(Protocol):
    def locate(self, directory: Path) -> ProjectLocation: ...


class Redactor(Protocol):
    def redact(self, text: str) -> tuple[str, int]:
        """Return the text without secrets, and how many were removed."""


class Clock(Protocol):
    def now(self) -> datetime: ...


class TokenCounter(Protocol):
    @property
    def exact(self) -> bool: ...

    def count(self, text: str) -> int: ...
