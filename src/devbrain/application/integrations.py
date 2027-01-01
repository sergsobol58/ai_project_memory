"""Connects coding agents to a project by editing the project's own settings files.

Every change can be previewed and undone, and settings of other tools stay as they are.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from devbrain.domain.errors import DevBrainError


@dataclass(frozen=True, slots=True)
class Launch:
    """How an agent starts DevBrain: the program, and options before the subcommand."""

    command: str
    options: tuple[str, ...] = ()


class ManagedFile(Protocol):
    @property
    def path(self) -> str:
        """Relative to the project."""

    def install(self, text: str | None) -> str: ...

    def remove(self, text: str | None) -> str | None:
        """Take out only what DevBrain added; None when nothing else is left."""


class AgentIntegration(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def next_steps(self) -> str: ...

    def files(self, launch: Launch, *, skills: bool) -> Sequence[ManagedFile]: ...


class ProjectTexts(Protocol):
    def read(self, path: str) -> str | None: ...

    def write(self, path: str, text: str | None) -> None:
        """Write a file, or delete it when the text is None."""


@dataclass(frozen=True, slots=True)
class InstallRecord:
    original: str | None
    installed: str


class InstallRecords(Protocol):
    def load(self) -> Mapping[str, InstallRecord]: ...

    def save(self, records: Mapping[str, InstallRecord]) -> None: ...


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    before: str | None
    after: str | None
    original: str | None
    """What the file holds without DevBrain."""


class InstallState(StrEnum):
    INSTALLED = "installed"
    OUTDATED = "outdated"
    ABSENT = "not installed"


class IntegrationService:
    def __init__(self, texts: ProjectTexts, records: InstallRecords) -> None:
        self._texts = texts
        self._records = records

    def plan_install(
        self, integration: AgentIntegration, launch: Launch, *, skills: bool = True
    ) -> list[FileChange]:
        """Work out every change before the first write; raises if a file cannot be edited."""
        changes = []
        for file in integration.files(launch, skills=skills):
            before, original = self._read(file)
            changes.append(FileChange(file.path, before, file.install(original), original))
        return [change for change in changes if change.before != change.after]

    def plan_removal(self, integration: AgentIntegration, launch: Launch) -> list[FileChange]:
        changes = []
        for file in integration.files(launch, skills=True):
            before, original = self._read(file)
            changes.append(FileChange(file.path, before, original, original))
        return [change for change in changes if change.before != change.after]

    def state(self, integration: AgentIntegration, launch: Launch) -> InstallState:
        if not self.plan_removal(integration, launch):
            return InstallState.ABSENT
        pending = self.plan_install(integration, launch, skills=False)
        return InstallState.OUTDATED if pending else InstallState.INSTALLED

    def apply(self, changes: Sequence[FileChange]) -> None:
        """Write all files and the record of them, or put everything back if a step fails."""
        records = dict(self._records.load())
        for change in changes:
            if change.after is None or change.after == change.original:
                records.pop(change.path, None)
            else:
                records[change.path] = InstallRecord(change.original, change.after)
        written: list[FileChange] = []
        try:
            for change in changes:
                self._texts.write(change.path, change.after)
                written.append(change)
            self._records.save(records)
        except DevBrainError:
            for change in reversed(written):
                self._texts.write(change.path, change.before)
            raise

    def _read(self, file: ManagedFile) -> tuple[str | None, str | None]:
        current = self._texts.read(file.path)
        record = self._records.load().get(file.path)
        if record is not None and record.installed == current:
            # Nobody edited the file since, so the exact original can be used.
            return current, record.original
        return current, file.remove(current)
