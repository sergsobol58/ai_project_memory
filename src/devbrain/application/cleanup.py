"""Applies the retention rules. Every rule is off until the user sets it."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from devbrain.application.memories import MemoryService
from devbrain.application.ports import BackupStore, Clock, MemoryFilter
from devbrain.domain.memory import CURRENT_STATUSES, Memory, MemoryStatus, MemoryType


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Zero keeps things forever."""

    deleted_days: int = 0
    candidate_days: int = 0
    session_days: int = 0
    backups: int = 0

    @property
    def active(self) -> bool:
        return any((self.deleted_days, self.candidate_days, self.session_days, self.backups))


@dataclass(frozen=True, slots=True)
class CleanupPlan:
    erase: Sequence[Memory]
    archive: Sequence[Memory]
    backups: Sequence[Path]

    @property
    def empty(self) -> bool:
        return not (self.erase or self.archive or self.backups)

    def __str__(self) -> str:
        return (
            f"{len(self.erase)} erased, {len(self.archive)} archived, "
            f"{len(self.backups)} backups removed"
        )


class CleanupService:
    def __init__(
        self, memories: MemoryService, backups: BackupStore, policy: RetentionPolicy, clock: Clock
    ) -> None:
        self._memories = memories
        self._backups = backups
        self._policy = policy
        self._clock = clock

    def plan(self) -> CleanupPlan:
        policy = self._policy
        candidates = self._older(policy.candidate_days, (MemoryStatus.CANDIDATE,))
        sessions = self._older(policy.session_days, CURRENT_STATUSES, (MemoryType.EPISODIC,))
        return CleanupPlan(
            erase=self._older(policy.deleted_days, (MemoryStatus.DELETED,)),
            archive=[
                *(memory for memory in candidates if memory.type is not MemoryType.EPISODIC),
                *(memory for memory in sessions if not memory.verified),
            ],
            backups=self._backups.all()[: -policy.backups] if policy.backups else [],
        )

    def run(self, plan: CleanupPlan) -> None:
        for memory in plan.erase:
            # Setting the rule was the confirmation; it is only read from the user's own file.
            self._memories.purge(memory.id, confirmed=True)
        for memory in plan.archive:
            self._memories.archive(memory.id)
        for path in plan.backups:
            self._backups.remove(path)

    def _older(
        self,
        days: int,
        statuses: Sequence[MemoryStatus] | frozenset[MemoryStatus],
        types: Sequence[MemoryType] = (),
    ) -> Sequence[Memory]:
        if not days:
            return []
        before = self._clock.now() - timedelta(days=days)
        return self._memories.matching(MemoryFilter(types, statuses, updated_before=before))
