"""Settings from ~/.devbrain/config.toml, then .devbrain/config.toml in the project.

The project file may come from a cloned repository, so no setting may ever start programs,
reach the network or read outside the project.
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from devbrain.application.cleanup import RetentionPolicy
from devbrain.domain.errors import ValidationError


@dataclass(frozen=True, slots=True)
class RetrievalConfig:
    relevance: float = 0.7
    trust: float = 0.15
    importance: float = 0.1
    recency: float = 0.05
    min_similarity: float = 0.3
    session_start_tokens: int = 1500


@dataclass(frozen=True, slots=True)
class MemoryConfig:
    auto_extract: bool = False
    documents: tuple[str, ...] = ("README.md", "CLAUDE.md", "AGENTS.md", "docs/**/*.md")
    commits: bool = True


@dataclass(frozen=True, slots=True)
class WorkerConfig:
    enabled: bool = False
    interval_minutes: int = 30
    branches: tuple[str, ...] = ("main", "master", "develop")


_SECTIONS: dict[str, type[Any]] = {
    "retrieval": RetrievalConfig,
    "memory": MemoryConfig,
    "worker": WorkerConfig,
    "retention": RetentionPolicy,
}
# It erases data, so a file that came with a repository must not set it.
_PERSONAL = frozenset({"retention"})


@dataclass(frozen=True, slots=True)
class Config:
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    worker: WorkerConfig = field(default_factory=WorkerConfig)
    retention: RetentionPolicy = field(default_factory=RetentionPolicy)


def load_config(files: Sequence[Path]) -> Config:
    """Later files win, setting by setting. The first one is the user's own."""
    merged: dict[str, dict[str, Any]] = {name: {} for name in _SECTIONS}
    for position, file in enumerate(files):
        try:
            data = tomllib.loads(file.read_text("utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise ValidationError(f"cannot read {file}: {error}") from error
        for name, values in data.items():
            if name not in _SECTIONS or not isinstance(values, dict):
                raise ValidationError(f"{file}: unknown section {name}")
            if name in _PERSONAL and position > 0:
                raise ValidationError(f"{file}: [{name}] is only allowed in {files[0]}")
            merged[name] |= _checked(_SECTIONS[name], values, f"{file}: {name}")
    return Config(**{name: _SECTIONS[name](**values) for name, values in merged.items()})


def _checked(section: type[Any], values: dict[str, Any], where: str) -> dict[str, Any]:
    defaults: dict[str, Any] = {item.name: item.default for item in fields(section)}
    checked = {}
    for key, value in values.items():
        if key not in defaults:
            raise ValidationError(f"{where}.{key} is not a known setting")
        default = defaults[key]
        number = isinstance(value, int | float) and not isinstance(value, bool)
        if isinstance(default, tuple):
            valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
            expected = "a list of strings"
        elif isinstance(default, bool):
            valid, expected = isinstance(value, bool), "true or false"
        elif isinstance(default, int):
            least = 1 if default else 0
            valid = number and value == int(value) and value >= least
            expected = f"a whole number from {least}"
        else:
            valid, expected = number and 0 <= value <= 1, "a number from 0 to 1"
        if not valid:
            raise ValidationError(f"{where}.{key} must be {expected}")
        checked[key] = tuple(value) if isinstance(default, tuple) else type(default)(value)
    return checked
