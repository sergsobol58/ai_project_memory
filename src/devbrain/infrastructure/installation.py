import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from devbrain.application.integrations import InstallRecord
from devbrain.domain.errors import StorageError, ValidationError


class LocalProjectTexts:
    """Reads and writes text files strictly inside one project."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def read(self, path: str) -> str | None:
        target = self._target(path)
        try:
            return target.read_text("utf-8") if target.exists() else None
        except (OSError, UnicodeDecodeError) as error:
            raise StorageError(f"cannot read {path}: {error}") from error

    def write(self, path: str, text: str | None) -> None:
        target = self._target(path)
        try:
            if text is None:
                target.unlink(missing_ok=True)
                self._remove_empty_folders(target.parent)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                _replace(target, text, target.stat().st_mode & 0o777 if target.exists() else 0o644)
        except OSError as error:
            raise StorageError(f"cannot write {path}: {error}") from error

    def _target(self, path: str) -> Path:
        target = (self._root / path).resolve()
        if not target.is_relative_to(self._root):
            raise ValidationError(f"{path} is a link to a place outside the project")
        return target

    def _remove_empty_folders(self, folder: Path) -> None:
        while folder != self._root and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


class JsonInstallRecords:
    """Remembers original files, which may hold credentials, so only the owner can read it."""

    def __init__(self, file: Path, root: Path) -> None:
        self._file = file
        self._root = root.resolve()

    def load(self) -> Mapping[str, InstallRecord]:
        prefix = f"{self._root}{os.sep}"
        return {
            path.removeprefix(prefix): InstallRecord(item["original"], item["installed"])
            for path, item in self._load_all().items()
            if path.startswith(prefix)
        }

    def save(self, records: Mapping[str, InstallRecord]) -> None:
        # Worktrees share one project, so records of other folders are kept.
        prefix = f"{self._root}{os.sep}"
        data: dict[str, dict[str, str | None]] = {
            path: item for path, item in self._load_all().items() if not path.startswith(prefix)
        }
        for path, record in records.items():
            data[prefix + path] = {"original": record.original, "installed": record.installed}
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _replace(self._file, json.dumps(data, ensure_ascii=False, indent=1), 0o600)
        except OSError as error:
            raise StorageError(f"cannot write {self._file}: {error}") from error

    def _load_all(self) -> dict[str, dict[str, Any]]:
        try:
            return dict(json.loads(self._file.read_text("utf-8")))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            raise StorageError(f"cannot read {self._file}: {error}") from error


def _replace(target: Path, text: str, mode: int) -> None:
    """Swap the file in one step, so a crash never leaves half of it."""
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode), "w") as file:
            file.write(text)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
