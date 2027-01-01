from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ProjectLocation:
    """Where a directory belongs. `identity` is shared by all worktrees of a clone."""

    identity: str
    root: Path
    is_git: bool
    branch: str | None = None
    commit: str | None = None


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    name: str
    root: Path
    created_at: datetime
