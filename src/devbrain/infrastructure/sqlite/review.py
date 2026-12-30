from collections.abc import Mapping, Sequence
from datetime import datetime

from devbrain.application.ports import Relationship
from devbrain.domain.memory import RelationType
from devbrain.infrastructure.sqlite.database import Database


class SqliteRelationshipRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, relationship: Relationship, now: datetime) -> None:
        with self._database.write() as db:
            db.execute(
                "INSERT OR IGNORE INTO memory_relationships VALUES (?, ?, ?, ?)",
                (
                    relationship.source_id,
                    relationship.target_id,
                    relationship.type.value,
                    now.isoformat(),
                ),
            )

    def of(self, memory_id: str) -> Sequence[Relationship]:
        return self._select("source_id = ? OR target_id = ?", memory_id, memory_id)

    def with_type(self, kind: RelationType) -> Sequence[Relationship]:
        return self._select("type = ?", kind.value)

    def _select(self, condition: str, *values: str) -> list[Relationship]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT source_id, target_id, type FROM memory_relationships "  # noqa: S608
                f"WHERE {condition} ORDER BY created_at, source_id, target_id",
                values,
            ).fetchall()
        return [Relationship(row[0], row[1], RelationType(row[2])) for row in rows]


class SqliteFileTracker:
    def __init__(self, database: Database) -> None:
        self._database = database

    def store(self, memory_id: str, hashes: Mapping[str, str]) -> None:
        with self._database.write() as db:
            db.execute("DELETE FROM memory_files WHERE memory_id = ?", (memory_id,))
            db.executemany(
                "INSERT INTO memory_files VALUES (?, ?, ?)",
                [(memory_id, path, content_hash) for path, content_hash in hashes.items()],
            )

    def all(self) -> Mapping[str, Mapping[str, str]]:
        result: dict[str, dict[str, str]] = {}
        with self._database.read() as db:
            for row in db.execute("SELECT * FROM memory_files ORDER BY memory_id, path"):
                result.setdefault(row["memory_id"], {})[row["path"]] = row["content_hash"]
        return result
