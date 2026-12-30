import os
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from devbrain.domain.errors import StorageError

_BUSY_TIMEOUT_SECONDS = 10.0
_RETRY_SECONDS = 0.02


def load_migrations() -> list[str]:
    folder = files("devbrain.infrastructure.sqlite") / "migrations"
    scripts = sorted((f for f in folder.iterdir() if f.name.endswith(".sql")), key=lambda f: f.name)
    return [script.read_text("utf-8") for script in scripts]


class Database:
    """Opens a short-lived connection per operation, which is safe across threads."""

    def __init__(self, path: Path, migrations: Sequence[str]) -> None:
        self._path = path
        self._migrations = migrations
        self._ready = False

    @property
    def latest_version(self) -> int:
        return len(self._migrations)

    def replace_with(self, source: sqlite3.Connection) -> None:
        """Overwrite everything in one transaction, then bring an older schema up to date."""
        with self.read() as connection:
            source.backup(connection)
        self._ready = False
        with self.read():
            pass

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self._open()
        try:
            yield connection
        except sqlite3.Error as error:
            raise StorageError(f"database error: {error}") from error
        finally:
            connection.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One transaction: committed on success, rolled back on any error."""
        with self.read() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def _open(self) -> sqlite3.Connection:
        try:
            if not self._ready:
                self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                # Create the file ourselves so it is never readable by other users.
                os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
            connection = sqlite3.connect(
                self._path, timeout=_BUSY_TIMEOUT_SECONDS, isolation_level=None
            )
        except (OSError, sqlite3.Error) as error:
            raise StorageError(f"cannot open {self._path}: {error}") from error
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA secure_delete = ON")
            if not self._ready:
                _enable_wal(connection)
                self._migrate(connection)
                self._ready = True
        except sqlite3.Error as error:
            connection.close()
            raise StorageError(f"cannot prepare {self._path}: {error}") from error
        except BaseException:
            connection.close()
            raise
        return connection

    def _migrate(self, connection: sqlite3.Connection) -> None:
        if self._version(connection) == len(self._migrations):
            return
        connection.execute("BEGIN IMMEDIATE")
        try:
            # Read again under the lock: another process may have migrated meanwhile.
            version = self._version(connection)
            if version > len(self._migrations):
                raise StorageError(
                    f"{self._path} was written by a newer DevBrain (schema {version}); upgrade"
                )
            for script in self._migrations[version:]:
                for statement in _statements(script):
                    connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {len(self._migrations)}")
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise

    @staticmethod
    def _version(connection: sqlite3.Connection) -> int:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _enable_wal(connection: sqlite3.Connection) -> None:
    """Wait here ourselves: SQLite ignores its timeout when two processes switch a new file."""
    deadline = time.monotonic() + _BUSY_TIMEOUT_SECONDS
    while True:
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as error:
            busy = error.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
            if not busy or time.monotonic() >= deadline:
                raise
        time.sleep(_RETRY_SECONDS)


def _statements(script: str) -> Iterator[str]:
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""
    if buffer.strip():
        raise StorageError("a migration ends with an incomplete statement")
