import sqlite3
import struct
from collections.abc import Sequence

from devbrain.application.ports import MemoryFilter, TextMatch
from devbrain.domain.memory import Memory
from devbrain.infrastructure.sqlite.database import Database
from devbrain.infrastructure.sqlite.memories import build_condition, row_to_memory


class SqliteVectorIndex:
    """Exact cosine search over a plain table.

    A `vec0` virtual table would make the whole database need the extension. Scanning is
    fast enough for the planned sizes, and filters apply before the limit.
    """

    def __init__(self, database: Database, project_id: str) -> None:
        self._database = database
        self._project_id = project_id

    def clear(self) -> None:
        with self._database.write() as db:
            db.execute(
                "DELETE FROM memory_embeddings WHERE memory_id IN "
                "(SELECT id FROM memories WHERE project_id = ?)",
                (self._project_id,),
            )

    def pending(self, model: str, limit: int) -> Sequence[Memory]:
        condition, values = build_condition(self._project_id, MemoryFilter())
        with self._database.read() as db:
            rows = db.execute(
                "SELECT m.* FROM memories m LEFT JOIN memory_embeddings e "  # noqa: S608
                "ON e.memory_id = m.id AND e.model = ? AND e.memory_version = m.version "
                f"WHERE e.memory_id IS NULL AND {condition} ORDER BY m.updated_at DESC LIMIT ?",
                (model, *values, limit),
            ).fetchall()
        return [row_to_memory(row) for row in rows]

    def store(self, model: str, items: Sequence[tuple[Memory, Sequence[float]]]) -> None:
        with self._database.write() as db:
            # The SELECT skips memories erased while their vectors were being computed.
            db.executemany(
                "INSERT OR REPLACE INTO memory_embeddings "
                "SELECT id, ?, ?, ? FROM memories WHERE id = ? AND project_id = ?",
                [
                    (model, memory.version, _pack(vector), memory.id, self._project_id)
                    for memory, vector in items
                ],
            )

    def search(
        self,
        model: str,
        vector: Sequence[float],
        where: MemoryFilter,
        limit: int,
        min_similarity: float,
    ) -> Sequence[TextMatch]:
        condition, values = build_condition(self._project_id, where)
        with self._database.read() as db:
            _load_extension(db)
            rows = db.execute(
                "WITH scored AS MATERIALIZED ("  # noqa: S608
                "SELECT m.row_id, 1 - vec_distance_cosine(e.vector, ?) AS score "
                "FROM memory_embeddings e JOIN memories m ON m.id = e.memory_id "
                f"WHERE e.model = ? AND e.memory_version = m.version AND {condition}) "
                "SELECT m.*, s.score FROM (SELECT * FROM scored WHERE score >= ? "
                "ORDER BY score DESC LIMIT ?) s JOIN memories m ON m.row_id = s.row_id "
                "ORDER BY s.score DESC, m.id",
                (_pack(vector), model, *values, min_similarity, limit),
            ).fetchall()
        return [TextMatch(row_to_memory(row), row["score"]) for row in rows]


def _pack(vector: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def _load_extension(db: sqlite3.Connection) -> None:
    import sqlite_vec  # an optional dependency

    db.enable_load_extension(True)
    try:
        sqlite_vec.load(db)
    finally:
        db.enable_load_extension(False)
