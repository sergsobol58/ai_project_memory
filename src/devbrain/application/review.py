"""Keeps memory consistent: duplicates, contradictions, relationships, outdated knowledge."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from devbrain.application.memories import MemoryService, Strategy
from devbrain.application.ports import (
    Clock,
    FileTracker,
    MemoryFilter,
    ProjectFiles,
    Relationship,
    RelationshipRepository,
)
from devbrain.domain.claims import opposed
from devbrain.domain.errors import ConfirmationRequiredError, ValidationError
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    Memory,
    MemoryStatus,
    MemoryType,
    RelationType,
)

DUPLICATE_OVERLAP = 0.6
_NEIGHBOURS = 10
_SCAN = 100
_WORD = re.compile(r"\w{3,}|\d+")
_STEM = 5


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
        tracker: FileTracker,
        files: ProjectFiles,
        clock: Clock,
    ) -> None:
        self._memories = memories
        self._relationships = relationships
        self._tracker = tracker
        self._files = files
        self._clock = clock

    def after_change(self, memory: Memory) -> Findings:
        """Run after saving: remember file contents, and record contradictions for review."""
        self.track_files(memory)
        findings = self._compare(memory)
        for pair in findings.conflicts:
            self.relate(memory.id, pair.second.id, RelationType.CONTRADICTS)
        return findings

    def track_files(self, memory: Memory) -> None:
        hashes = {path: self._files.fingerprint(path) for path in memory.related_files}
        self._tracker.store(memory.id, {path: h for path, h in hashes.items() if h})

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

    def check_files(self) -> list[Outdated]:
        """Compare related files with their contents when the memory was last confirmed."""
        results = []
        for memory_id, hashes in self._tracker.all().items():
            memory = self._memories.get(memory_id)
            if memory.status is not MemoryStatus.ACTIVE:
                continue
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
                reason, mark = f"file is gone: {', '.join(missing)}", True
            elif changed:
                lost = [s for s in memory.related_symbols if not self._files.mention(present, s)]
                reason = f"file changed: {', '.join(changed)}"
                if lost:
                    reason += f"; symbol is gone: {', '.join(lost)}"
                # If every named symbol survived, the change need not concern the memory.
                mark = bool(lost) or not memory.related_symbols
            elif moved:
                reason, mark = f"file moved: {', '.join(moved)}", False
            else:
                continue
            if mark:
                memory = self._memories.mark_stale(memory_id)
            results.append(Outdated(memory, reason, mark))
        return results

    def _scan(self, kind: str) -> list[Pair]:
        pairs: dict[frozenset[str], Pair] = {}
        for memory in self._memories.find(MemoryFilter(), _SCAN):
            for pair in getattr(self._compare(memory), kind):
                pairs.setdefault(_key(pair), pair)
        return list(pairs.values())

    def _compare(self, memory: Memory) -> Findings:
        duplicates, conflicts = [], []
        text = _text(memory)
        # Keywords only: saving from the command line must not wait for a model to load.
        nearby = self._memories.search(text, limit=_NEIGHBOURS, strategy=Strategy.KEYWORD)
        for hit in nearby.hits:
            other = hit.memory
            if other.id == memory.id:
                continue
            if topics := opposed(text, _text(other)):
                reason = f"opposite statements about {', '.join(sorted(topics))}"
                conflicts.append(Pair(memory, other, reason))
                continue
            overlap, numbers = _alike(memory, other)
            if overlap < DUPLICATE_OVERLAP:
                continue
            if numbers and MemoryType.EPISODIC not in (memory.type, other.type):
                conflicts.append(Pair(memory, other, f"same statement, but {numbers}"))
            else:
                duplicates.append(Pair(memory, other, f"{overlap:.0%} of the words are shared"))
        return Findings(duplicates, conflicts)


def _text(memory: Memory) -> str:
    return f"{memory.title}. {memory.content}"


def _key(pair: Pair) -> frozenset[str]:
    return frozenset({pair.first.id, pair.second.id})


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
