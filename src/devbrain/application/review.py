"""Keeps memory consistent: duplicates, contradictions, relationships, outdated knowledge."""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from devbrain.application.memories import MemoryService, Strategy
from devbrain.application.ports import (
    Clock,
    MemoryFilter,
    ProjectDependencies,
    ProjectFiles,
    Relationship,
    RelationshipRepository,
    Tracker,
)
from devbrain.domain.claims import opposed
from devbrain.domain.errors import ConfirmationRequiredError, ValidationError
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    Memory,
    MemoryStatus,
    MemoryType,
    RelationType,
    SourceType,
)

DUPLICATE_OVERLAP = 0.6
_NEIGHBOURS = 10
_SCAN = 100
_WORD = re.compile(r"\w{3,}|\d+")
_STEM = 5
_PACKAGE = re.compile(r"[\w@][\w./@-]*")


@dataclass(frozen=True, slots=True)
class Pair:
    first: Memory
    second: Memory
    reason: str


@dataclass(frozen=True, slots=True)
class Outdated:
    memory: Memory
    reason: str
    marked: bool
    """False when the change alone is not a good enough reason to distrust the memory."""


@dataclass(frozen=True, slots=True)
class Findings:
    duplicates: Sequence[Pair]
    conflicts: Sequence[Pair]


class ReviewService:
    def __init__(
        self,
        memories: MemoryService,
        relationships: RelationshipRepository,
        hashes: Tracker,
        versions: Tracker,
        files: ProjectFiles,
        dependencies: ProjectDependencies,
        clock: Clock,
    ) -> None:
        self._memories = memories
        self._relationships = relationships
        self._hashes = hashes
        self._versions = versions
        self._files = files
        self._dependencies = dependencies
        self._clock = clock

    def after_change(self, memory: Memory) -> Findings:
        """Run after saving: remember files and versions, and record contradictions.

        Verified knowledge makes unverified knowledge that contradicts it stale. Between equals
        the user decides.
        """
        self.track(memory)
        findings = self.compare(memory)
        conflicts = []
        for pair in findings.conflicts:
            other, reason = pair.second, pair.reason
            self.relate(memory.id, other.id, RelationType.CONTRADICTS)
            if memory.verified and not other.verified and other.status is MemoryStatus.ACTIVE:
                why = f'contradicts verified "{memory.title}": {reason}'
                other = self._memories.mark_stale(other.id, why)
                reason += "; now marked stale"
            conflicts.append(Pair(memory, other, reason))
        return Findings(findings.duplicates, conflicts)

    def track(self, memory: Memory) -> None:
        hashes = {path: self._files.fingerprint(path) for path in memory.related_files}
        self._hashes.store(memory.id, {path: h for path, h in hashes.items() if h})
        self._versions.store(memory.id, _mentioned(memory, self._dependencies.versions()))

    def relate(self, source_id: str, target_id: str, kind: RelationType) -> None:
        if source_id == target_id:
            raise ValidationError("a memory cannot be related to itself")
        self._memories.get(source_id)
        self._memories.get(target_id)
        self._relationships.add(Relationship(source_id, target_id, kind), self._clock.now())

    def related(self, memory_id: str, depth: int = 1) -> list[tuple[Relationship, Memory]]:
        """Follow relationships in both directions."""
        if not 1 <= depth <= 3:
            raise ValidationError("depth must be between 1 and 3")
        self._memories.get(memory_id)
        seen, frontier = {memory_id}, [memory_id]
        found: list[tuple[Relationship, Memory]] = []
        for _ in range(depth):
            following: list[str] = []
            for current in frontier:
                for relation in self._relationships.of(current):
                    other = relation.other(current)
                    if other not in seen:
                        seen.add(other)
                        following.append(other)
                        found.append((relation, self._memories.get(other)))
            frontier = following
        return found

    def unconfirmed(self, types: Collection[MemoryType] = ()) -> list[Memory]:
        """What waits for the user, most urgent first.

        Stale knowledge was trusted before, and active knowledge reaches agents unasked. Session
        summaries only record what happened, so they are left out unless asked for.
        """
        wanted = types or [kind for kind in MemoryType if kind is not MemoryType.EPISODIC]
        order = (MemoryStatus.STALE, MemoryStatus.ACTIVE, MemoryStatus.CANDIDATE)
        found = [
            memory
            for status in order
            for memory in self._memories.matching(MemoryFilter(wanted, (status,)))
        ]
        return [memory for memory in found if memory.needs_review]

    def duplicates(self) -> list[Pair]:
        return self._scan("duplicates")

    def conflicts(self) -> list[Pair]:
        pairs = {_key(pair): pair for pair in self._scan("conflicts")}
        for relation in self._relationships.with_type(RelationType.CONTRADICTS):
            first = self._memories.get(relation.source_id)
            second = self._memories.get(relation.target_id)
            if first.status in CURRENT_STATUSES and second.status in CURRENT_STATUSES:
                pair = Pair(first, second, "recorded contradiction")
                pairs.setdefault(_key(pair), pair)
        return list(pairs.values())

    def supersede(self, old_id: str, new_id: str, *, confirmed: bool) -> Memory:
        """Replace one memory by another, keeping both and the link between them."""
        if not confirmed:
            raise ConfirmationRequiredError("replacing knowledge needs explicit confirmation")
        if self._memories.get(new_id).status not in CURRENT_STATUSES:
            raise ValidationError("the replacement is not a current memory")
        if old_id == new_id:
            raise ValidationError("a memory cannot replace itself")
        old = self._memories.supersede(old_id, confirmed=True)
        self.relate(new_id, old_id, RelationType.SUPERSEDES)
        return old

    def merge(self, kept_id: str, duplicate_id: str, *, confirmed: bool) -> Memory:
        """Fold what a duplicate adds into another memory, and mark it as superseded.

        The duplicate keeps its own text and source, and stays linked.
        """
        if not confirmed:
            raise ConfirmationRequiredError("merging knowledge needs explicit confirmation")
        if kept_id == duplicate_id:
            raise ValidationError("a memory cannot be merged with itself")
        kept, duplicate = self._memories.get(kept_id), self._memories.get(duplicate_id)
        if not {kept.status, duplicate.status} <= CURRENT_STATUSES:
            raise ValidationError("only current memories can be merged")
        if duplicate.verified and not kept.verified:
            raise ValidationError("the other one is verified; keep that one instead")
        if reason := _contradiction(kept, duplicate):
            raise ValidationError(f"these contradict each other ({reason}); use supersede")
        changes: dict[str, Any] = {}
        for name in ("tags", "related_files", "related_symbols"):
            both = tuple(dict.fromkeys((*getattr(kept, name), *getattr(duplicate, name))))
            changes[name] = both
        for name in ("reason", "scope", "source_reference"):
            changes[name] = getattr(kept, name) or getattr(duplicate, name)
        changes["importance"] = max(kept.importance, duplicate.importance)
        changes["details"] = {**duplicate.details, **kept.details}
        changes = {name: value for name, value in changes.items() if value != getattr(kept, name)}
        merged = kept
        if changes:
            merged = self._memories.update(kept_id, changes, kept.version, confirmed=True).memory
            if kept.verified and kept.status is MemoryStatus.ACTIVE:
                merged = self._memories.verify(kept_id)
        self.supersede(duplicate_id, kept_id, confirmed=True)
        self.track(merged)
        return merged

    def check(self) -> list[Outdated]:
        """Compare with the files and versions from when each memory was last confirmed."""
        hashes, versions = self._hashes.all(), self._versions.all()
        locked = self._dependencies.versions() if versions else {}
        results = []
        for memory_id in dict.fromkeys([*hashes, *versions]):
            memory = self._memories.get(memory_id)
            if memory.status is not MemoryStatus.ACTIVE:
                continue
            found = (
                self._file_change(memory, hashes.get(memory_id, {})),
                _version_change(versions.get(memory_id, {}), locked),
            )
            changes = [change for change in found if change]
            if not changes:
                continue
            mark = any(marks for _, marks in changes)
            reason = "; ".join(reason for reason, _ in changes)
            if mark:
                memory = self._memories.mark_stale(memory_id, reason)
            results.append(Outdated(memory, reason, mark))
        return results + self._expire()

    def _file_change(self, memory: Memory, hashes: Mapping[str, str]) -> tuple[str, bool] | None:
        """What happened to related files, and whether that makes the memory doubtful."""
        missing, moved, changed, present = [], [], [], []
        for path, known in hashes.items():
            actual = path if self._files.fingerprint(path) else self._files.moved_to(path)
            if actual is None:
                missing.append(path)
                continue
            present.append(actual)
            if actual != path:
                moved.append(f"{path} -> {actual}")
            if self._files.fingerprint(actual) != known:
                changed.append(actual)
        if missing:
            return f"file is gone: {', '.join(missing)}", True
        if changed:
            documented = memory.source_type is SourceType.PROJECT_DOCUMENTATION
            if documented and self._files.mention(present, memory.content):
                return None  # another part of the document changed
            lost = [s for s in memory.related_symbols if not self._files.mention(present, s)]
            reason = f"file changed: {', '.join(changed)}"
            if lost:
                reason += f"; symbol is gone: {', '.join(lost)}"
            # If every named symbol survived, the change need not concern the memory.
            return reason, bool(lost) or not memory.related_symbols
        return (f"file moved: {', '.join(moved)}", False) if moved else None

    def _expire(self) -> list[Outdated]:
        """Past its date, active knowledge becomes stale and an unreviewed candidate is archived."""
        statuses = (MemoryStatus.ACTIVE, MemoryStatus.CANDIDATE)
        where = MemoryFilter(statuses=statuses, expired_at=self._clock.now())
        results = []
        for memory in self._memories.matching(where):
            reason = f"expired on {memory.expires_at:%Y-%m-%d}"
            if memory.status is MemoryStatus.ACTIVE:
                changed = self._memories.mark_stale(memory.id, reason)
            else:
                changed = self._memories.archive(memory.id)
            results.append(Outdated(changed, reason, True))
        return results

    def _scan(self, kind: str) -> list[Pair]:
        pairs: dict[frozenset[str], Pair] = {}
        for memory in self._memories.find(MemoryFilter(), _SCAN):
            for pair in getattr(self.compare(memory), kind):
                pairs.setdefault(_key(pair), pair)
        return list(pairs.values())

    def compare(self, memory: Memory) -> Findings:
        """Find similar and contradicting memories, without changing anything."""
        duplicates, conflicts = [], []
        text = _text(memory)
        # Keywords only: saving from the command line must not wait for a model to load.
        nearby = self._memories.search(text, limit=_NEIGHBOURS, strategy=Strategy.KEYWORD)
        for hit in nearby.hits:
            other = hit.memory
            if other.id == memory.id:
                continue
            if reason := _contradiction(memory, other):
                conflicts.append(Pair(memory, other, reason))
            elif (overlap := _alike(memory, other)[0]) >= DUPLICATE_OVERLAP:
                duplicates.append(Pair(memory, other, f"{overlap:.0%} of the words are shared"))
        return Findings(duplicates, conflicts)


def _text(memory: Memory) -> str:
    return f"{memory.title}. {memory.content}"


def _key(pair: Pair) -> frozenset[str]:
    return frozenset({pair.first.id, pair.second.id})


def _contradiction(first: Memory, second: Memory) -> str:
    """Why two memories seem to contradict each other, or nothing."""
    if topics := opposed(_text(first), _text(second)):
        return f"opposite statements about {', '.join(sorted(topics))}"
    overlap, numbers = _alike(first, second)
    if overlap >= DUPLICATE_OVERLAP and MemoryType.EPISODIC not in (first.type, second.type):
        return f"same statement, but {numbers}" if numbers else ""
    return ""


def _mentioned(memory: Memory, versions: Mapping[str, str]) -> dict[str, str]:
    """The dependencies a memory speaks about."""
    text = " ".join((_text(memory), memory.reason, *memory.related_symbols)).lower()
    names = {name.rstrip("./-").replace("_", "-") for name in _PACKAGE.findall(text)}
    return {name: version for name, version in versions.items() if name in names}


def _version_change(known: Mapping[str, str], locked: Mapping[str, str]) -> tuple[str, bool] | None:
    """Only removed dependencies and versions that may break something count."""
    if not known or not locked:  # without a lock file nothing can be said
        return None
    gone = [name for name in known if name not in locked]
    changed = [
        f"{name} {old} -> {locked[name]}"
        for name, old in known.items()
        if name in locked and _breaking(old) != _breaking(locked[name])
    ]
    reasons = [f"dependency is gone: {', '.join(gone)}"] if gone else []
    reasons += [f"dependency changed: {', '.join(changed)}"] if changed else []
    return ("; ".join(reasons), True) if reasons else None


def _breaking(version: str) -> list[str]:
    """The part of a version that changes when compatibility breaks: 2 of 2.4, but 0.4 of 0.4.1."""
    numbers = re.findall(r"\d+", version)
    return numbers[:2] if numbers[:1] == ["0"] else numbers[:1]


def _alike(first: Memory, second: Memory) -> tuple[float, str]:
    """The share of common words, and how the numbers differ if each side has its own."""
    a, b = (set(_WORD.findall(_text(memory).lower())) for memory in (first, second))
    a_numbers, b_numbers = ({word for word in words if word.isdigit()} for words in (a, b))
    # Shortened, so that "stored" and "store" count as one word.
    a_words = {word[:_STEM] for word in a - a_numbers}
    b_words = {word[:_STEM] for word in b - b_numbers}
    share = len(a_words & b_words) / len(a_words | b_words) if a_words and b_words else 0.0
    own, others = sorted(a_numbers - b_numbers), sorted(b_numbers - a_numbers)
    return share, f"{', '.join(own)} against {', '.join(others)}" if own and others else ""
