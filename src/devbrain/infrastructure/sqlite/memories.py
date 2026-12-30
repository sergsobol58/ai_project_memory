import json
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from devbrain.application.ports import MemoryFilter, TextMatch, VersionRecord
from devbrain.domain.errors import VersionConflictError
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    Memory,
    MemoryStatus,
    MemoryType,
    SourceType,
)
from devbrain.infrastructure.sqlite.database import Database
from devbrain.infrastructure.sqlite.text import split_identifiers, to_fts_query

_COLUMNS = (
    "id",
    "project_id",
    "type",
    "title",
    "content",
    "reason",
    "scope",
    "tags",
    "related_files",
    "related_symbols",
    "source_type",
    "source_reference",
    "importance",
    "status",
    "verified",
    "version",
    "details",
    "created_at",
    "updated_at",
    "last_validated_at",
    "branch",
    "expires_at",
    "stale_reason",
)
_JSON_COLUMNS = frozenset({"tags", "related_files", "related_symbols", "details"})

# Only the constant column names above are formatted into SQL; every value is bound.
_INSERT = (
    f"INSERT INTO memories ({', '.join(_COLUMNS)}) "  # noqa: S608
    f"VALUES ({', '.join(':' + c for c in _COLUMNS)})"
)
_UPDATE = (
    f"UPDATE memories SET {', '.join(f'{c} = :{c}' for c in _COLUMNS)} "  # noqa: S608
    "WHERE id = :id AND project_id = :project_id AND version = :version - 1"
)


class SqliteMemoryRepository:
    def __init__(self, database: Database, project_id: str) -> None:
        self._database = database
        self._project_id = project_id

    def add(self, memory: Memory, change: str = "created") -> None:
        self._check_project(memory)
        with self._database.write() as db:
            db.execute(_INSERT, _to_row(memory))
            _record(db, memory, change)

    def get(self, memory_id: str) -> Memory | None:
        with self._database.read() as db:
            row = db.execute(
                "SELECT * FROM memories WHERE id = ? AND project_id = ?",
                (memory_id, self._project_id),
            ).fetchone()
        return row_to_memory(row) if row else None

    def ids_starting_with(self, start: str, limit: int) -> Sequence[str]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT id FROM memories WHERE project_id = ? AND substr(id, 1, length(?)) = ? "
                "ORDER BY id LIMIT ?",
                (self._project_id, start, start, limit),
            ).fetchall()
        return [row["id"] for row in rows]

    def save(self, memory: Memory, change: str) -> None:
        self._check_project(memory)
        with self._database.write() as db:
            if db.execute(_UPDATE, _to_row(memory)).rowcount != 1:
                raise VersionConflictError(
                    f"memory {memory.id} is not at version {memory.version - 1}; "
                    "read it again and retry"
                )
            _record(db, memory, change)

    def purge(self, memory_id: str) -> None:
        with self._database.write() as db:
            db.execute(
                "DELETE FROM memories_fts WHERE rowid IN "
                "(SELECT row_id FROM memories WHERE id = ? AND project_id = ?)",
                (memory_id, self._project_id),
            )
            db.execute(
                "DELETE FROM memories WHERE id = ? AND project_id = ?",
                (memory_id, self._project_id),
            )

    def find(
        self, where: MemoryFilter, limit: int, *, newest_first: bool = False
    ) -> Sequence[Memory]:
        ranking = "" if newest_first else "m.verified DESC, m.importance DESC, "
        condition, values = build_condition(self._project_id, where)
        with self._database.read() as db:
            rows = db.execute(
                f"SELECT m.* FROM memories m WHERE {condition} "  # noqa: S608
                f"ORDER BY {ranking}m.updated_at DESC, m.id LIMIT ?",
                (*values, limit),
            ).fetchall()
        return [row_to_memory(row) for row in rows]

    def find_by_ids(self, ids: Collection[str], where: MemoryFilter) -> Sequence[Memory]:
        condition, values = build_condition(self._project_id, where)
        with self._database.read() as db:
            rows = db.execute(
                f"SELECT m.* FROM memories m WHERE {condition} "  # noqa: S608
                "AND m.id IN (SELECT value FROM json_each(?)) ORDER BY m.id",
                (*values, json.dumps(sorted(ids))),
            ).fetchall()
        return [row_to_memory(row) for row in rows]

    def search_text(self, query: str, where: MemoryFilter, limit: int) -> Sequence[TextMatch]:
        fts_query = to_fts_query(query)
        if fts_query is None:
            return []
        condition, values = build_condition(self._project_id, where)
        with self._database.read() as db:
            rows = db.execute(
                "SELECT m.*, -bm25(memories_fts, 4.0, 1.0, 2.0, 1.0) AS score "  # noqa: S608
                "FROM memories_fts JOIN memories m ON m.row_id = memories_fts.rowid "
                f"WHERE memories_fts MATCH ? AND {condition} ORDER BY score DESC, m.id LIMIT ?",
                (fts_query, *values, limit),
            ).fetchall()
        return [TextMatch(row_to_memory(row), row["score"]) for row in rows]

    def find_by_reference(
        self, files: Collection[str], symbols: Collection[str], limit: int
    ) -> Sequence[Memory]:
        # A memory may name a file by its path or only by its file name.
        names = {name for file in files for name in (file, PurePosixPath(file).name)}
        condition, values = build_condition(
            self._project_id, MemoryFilter(statuses=CURRENT_STATUSES)
        )
        with self._database.read() as db:
            rows = db.execute(
                f"SELECT m.* FROM memories m WHERE {condition} AND ("  # noqa: S608
                "EXISTS (SELECT 1 FROM json_each(m.related_files) f "
                "WHERE f.value IN (SELECT value FROM json_each(?))) OR "
                "EXISTS (SELECT 1 FROM json_each(m.related_symbols) s "
                "WHERE s.value IN (SELECT value FROM json_each(?)))) "
                "ORDER BY m.verified DESC, m.importance DESC, m.updated_at DESC, m.id LIMIT ?",
                (*values, json.dumps(sorted(names)), json.dumps(sorted(symbols)), limit),
            ).fetchall()
        return [row_to_memory(row) for row in rows]

    def history(self, memory_id: str) -> Sequence[VersionRecord]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT v.* FROM memory_versions v JOIN memories m ON m.id = v.memory_id "
                "WHERE v.memory_id = ? AND m.project_id = ? ORDER BY v.version",
                (memory_id, self._project_id),
            ).fetchall()
        return [
            VersionRecord(
                version=row["version"],
                change=row["change"],
                changed_at=datetime.fromisoformat(row["changed_at"]),
                memory=row_to_memory(json.loads(row["snapshot"])),
            )
            for row in rows
        ]

    def count_by_status(self) -> dict[str, int]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT status, count(*) FROM memories WHERE project_id = ? GROUP BY status",
                (self._project_id,),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def count_by_type(self) -> dict[str, int]:
        condition, values = build_condition(self._project_id, MemoryFilter())
        with self._database.read() as db:
            rows = db.execute(
                f"SELECT m.type, count(*) FROM memories m WHERE {condition} GROUP BY m.type",  # noqa: S608
                values,
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def everything(self) -> Sequence[Memory]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT * FROM memories WHERE project_id = ? AND status <> 'deleted' "
                "ORDER BY created_at, id",
                (self._project_id,),
            ).fetchall()
        return [row_to_memory(row) for row in rows]

    def rebuild_index(self) -> int:
        with self._database.write() as db:
            db.execute("DELETE FROM memories_fts")
            rows = db.execute("SELECT * FROM memories").fetchall()
            for row in rows:
                _index(db, row_to_memory(row))
        return len(rows)

    def _check_project(self, memory: Memory) -> None:
        if memory.project_id != self._project_id:
            raise ValueError("a memory cannot be written to another project's repository")


def build_condition(project_id: str, where: MemoryFilter) -> tuple[str, list[Any]]:
    parts, values = ["m.project_id = ?"], [project_id]
    for column, options in (("status", where.statuses), ("type", where.types)):
        if options:
            parts.append(f"m.{column} IN ({', '.join('?' * len(options))})")
            values += [str(option) for option in options]
    if where.scope is not None:
        parts.append("m.scope = ?")
        values.append(where.scope)
    for column, moment in (("updated_at", where.updated_before), ("expires_at", where.expired_at)):
        if moment is not None:
            parts.append(f"m.{column} <= ?")
            values.append(moment.astimezone(UTC).isoformat())
    for tag in where.tags:
        parts.append("EXISTS (SELECT 1 FROM json_each(m.tags) t WHERE t.value = ?)")
        values.append(tag)
    return " AND ".join(parts), values


def _record(db: sqlite3.Connection, memory: Memory, change: str) -> None:
    """Keep history and the text index in step, inside the caller's transaction."""
    db.execute(
        "INSERT INTO memory_versions VALUES (?, ?, ?, ?, ?)",
        (
            memory.id,
            memory.version,
            change,
            memory.updated_at.isoformat(),
            json.dumps(_to_row(memory), ensure_ascii=False),
        ),
    )
    _index(db, memory)


def _index(db: sqlite3.Connection, memory: Memory) -> None:
    row_id = db.execute("SELECT row_id FROM memories WHERE id = ?", (memory.id,)).fetchone()[0]
    labels = " ".join((memory.scope, *memory.tags, *memory.related_files, *memory.related_symbols))
    extra = " ".join((memory.reason, *_strings(memory.details)))
    identifiers = split_identifiers(f"{memory.title} {memory.content} {labels} {extra}")
    db.execute("DELETE FROM memories_fts WHERE rowid = ?", (row_id,))
    db.execute(
        "INSERT INTO memories_fts (rowid, title, content, labels, extra) VALUES (?, ?, ?, ?, ?)",
        (row_id, memory.title, memory.content, labels, f"{extra} {identifiers}"),
    )


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        value = value.values()
    elif not isinstance(value, list | tuple):
        return []
    return [text for item in value for text in _strings(item)]


def _to_row(memory: Memory) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for column in _COLUMNS:
        value = getattr(memory, column)
        if column in _JSON_COLUMNS:
            value = json.dumps(value, ensure_ascii=False)
        elif isinstance(value, datetime):
            value = value.isoformat()
        elif isinstance(value, MemoryType | MemoryStatus | SourceType):
            value = value.value
        row[column] = value
    return row


def row_to_memory(row: Mapping[str, Any] | sqlite3.Row) -> Memory:
    validated = row["last_validated_at"]
    # Snapshots from before these columns do not have them.
    later = {
        name: row[name] if name in row.keys() else None  # noqa: SIM118
        for name in ("branch", "expires_at", "stale_reason")
    }
    return Memory(
        id=row["id"],
        project_id=row["project_id"],
        type=MemoryType(row["type"]),
        title=row["title"],
        content=row["content"],
        reason=row["reason"],
        scope=row["scope"],
        tags=tuple(json.loads(row["tags"])),
        related_files=tuple(json.loads(row["related_files"])),
        related_symbols=tuple(json.loads(row["related_symbols"])),
        source_type=SourceType(row["source_type"]),
        source_reference=row["source_reference"],
        importance=row["importance"],
        status=MemoryStatus(row["status"]),
        verified=bool(row["verified"]),
        version=row["version"],
        details=json.loads(row["details"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        last_validated_at=datetime.fromisoformat(validated) if validated else None,
        branch=later["branch"] or "",
        expires_at=datetime.fromisoformat(later["expires_at"]) if later["expires_at"] else None,
        stale_reason=later["stale_reason"] or "",
    )
