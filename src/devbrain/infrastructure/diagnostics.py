import shutil
import sqlite3
import stat
from dataclasses import dataclass
from pathlib import Path

from devbrain.domain.errors import DevBrainError
from devbrain.infrastructure.sqlite.database import Database


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


def check_environment(home: Path) -> list[Check]:
    checks = [Check("SQLite", _has_fts5(), f"{sqlite3.sqlite_version}, full-text search")]
    git = shutil.which("git")
    checks.append(Check("Git", git is not None, git or "not found; projects are matched by folder"))
    if home.exists():
        mode = stat.S_IMODE(home.stat().st_mode)
        private = mode & 0o077 == 0
        detail = f"{home}" if private else f"{home} is open to other users; run chmod 700 on it"
        checks.append(Check("Data folder", private, detail))
    return checks


def check_database(database: Database) -> Check:
    try:
        with database.read() as db:
            result = db.execute("PRAGMA quick_check").fetchone()[0]
            broken = db.execute("PRAGMA foreign_key_check").fetchall()
            memories, indexed = (
                db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608
                for table in ("memories", "memories_fts")
            )
    except DevBrainError as error:
        return Check("Database", False, str(error))
    if result != "ok" or broken:
        return Check("Database", False, f"damaged ({result}); restore a backup")
    if memories != indexed:
        return Check("Database", False, "the text index is incomplete; run `devbrain reindex`")
    return Check("Database", True, f"{memories} memories, schema {database.latest_version}")


def _has_fts5() -> bool:
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5 (text)")
    except sqlite3.OperationalError:
        return False
    finally:
        connection.close()
    return True
