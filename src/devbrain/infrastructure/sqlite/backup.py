import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from devbrain.domain.errors import StorageError, ValidationError
from devbrain.infrastructure.sqlite.database import Database


class SqliteBackups:
    """Consistent copies, also while agents are using the database."""

    def __init__(self, database: Database, folder: Path, project_id: str) -> None:
        self._database = database
        self._folder = folder
        self._project_id = project_id

    def create(self, now: datetime, target: Path | None = None) -> Path:
        if target is None:
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            target = self._folder / f"{now:%Y%m%dT%H%M%S%f}Z.db"
        try:
            os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError as error:
            raise ValidationError(f"{target} already exists") from error
        except OSError as error:
            raise StorageError(f"cannot write {target}: {error}") from error
        try:
            with self._database.read() as source, closing(sqlite3.connect(target)) as copy:
                source.backup(copy)
                # A single file is easier to move than one with a write-ahead log beside it.
                copy.execute("PRAGMA journal_mode = DELETE")
                _check(copy, target)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target

    def restore(self, source: Path, now: datetime) -> Path:
        """Replace the database; returns a backup of what was there before."""
        if not source.is_file():
            raise ValidationError(f"there is no file {source}")
        uri = f"{source.resolve().as_uri()}?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True)) as copy:
                _check(copy, source)
                self._check_origin(copy, source)
                previous = self.create(now)
                self._database.replace_with(copy)
        except sqlite3.Error as error:
            raise StorageError(f"cannot restore {source}: {error}") from error
        return previous

    def all(self) -> list[Path]:
        return sorted(self._folder.glob("*.db"))

    def newest(self) -> Path | None:
        return max(self.all(), default=None)

    def remove(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            raise StorageError(f"cannot remove {path}: {error}") from error

    def _check_origin(self, copy: sqlite3.Connection, source: Path) -> None:
        version = copy.execute("PRAGMA user_version").fetchone()[0]
        if not 1 <= version <= self._database.latest_version:
            raise ValidationError(f"{source} has schema {version}, which this version cannot use")
        rows = copy.execute("SELECT DISTINCT project_id FROM memories").fetchall()
        if any(row[0] != self._project_id for row in rows):
            raise ValidationError(
                f"{source} belongs to another project; move memories with export and import"
            )


def _check(connection: sqlite3.Connection, path: Path) -> None:
    try:
        result = connection.execute("PRAGMA quick_check").fetchone()[0]
    except sqlite3.DatabaseError as error:
        raise ValidationError(f"{path} is not a usable backup: {error}") from error
    if result != "ok":
        raise ValidationError(f"{path} is damaged: {result}")
