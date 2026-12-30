from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Literal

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

    def of(self, *memory_ids: str) -> Sequence[Relationship]:
        marks = ", ".join("?" * len(memory_ids))
        condition = f"source_id IN ({marks}) OR target_id IN ({marks})"
        return self._select(condition, *memory_ids, *memory_ids)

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


class SqliteTracker:
    """States by memory and name, in one of the tables that have these three columns."""

    def __init__(
        self, database: Database, table: Literal["memory_files", "memory_dependencies"]
    ) -> None:
        self._database = database
        self._table = table

    def store(self, memory_id: str, states: Mapping[str, str]) -> None:
        with self._database.write() as db:
            db.execute(f"DELETE FROM {self._table} WHERE memory_id = ?", (memory_id,))  # noqa: S608
            db.executemany(
                f"INSERT INTO {self._table} VALUES (?, ?, ?)",  # noqa: S608
                [(memory_id, name, state) for name, state in states.items()],
            )

    def all(self) -> Mapping[str, Mapping[str, str]]:
        result: dict[str, dict[str, str]] = {}
        with self._database.read() as db:
            for memory_id, name, state in db.execute(
                f"SELECT * FROM {self._table} ORDER BY 1, 2"  # noqa: S608
            ):
                result.setdefault(memory_id, {})[name] = state
        return result
