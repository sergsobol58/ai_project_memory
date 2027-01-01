from collections.abc import Mapping, Sequence
from datetime import datetime

from devbrain.application.jobs import Job, JobKind, JobRecord
from devbrain.infrastructure.sqlite.database import Database

_KEEP = 200


class SqliteJobQueue:
    def __init__(self, database: Database) -> None:
        self._database = database

    def enqueue(self, kind: JobKind, now: datetime) -> bool:
        with self._database.write() as db:
            # The unique index allows one open job of a kind.
            return (
                db.execute(
                    "INSERT OR IGNORE INTO background_jobs (kind, status, run_at, updated_at) "
                    "VALUES (?, 'waiting', ?, ?)",
                    (kind.value, _text(now), _text(now)),
                ).rowcount
                == 1
            )

    def claim(self, now: datetime, lease_until: datetime) -> Job | None:
        with self._database.write() as db:
            row = db.execute(
                "UPDATE background_jobs SET status = 'running', attempts = attempts + 1, "
                "lease_until = ?, updated_at = ? WHERE id = (SELECT id FROM background_jobs "
                "WHERE (status = 'waiting' AND run_at <= ?) "
                "OR (status = 'running' AND lease_until < ?) ORDER BY run_at, id LIMIT 1) "
                "RETURNING id, kind, attempts",
                (_text(lease_until), _text(now), _text(now), _text(now)),
            ).fetchone()
        return Job(row["id"], JobKind(row["kind"]), row["attempts"]) if row else None

    def finish(self, job: Job, result: str, now: datetime) -> None:
        self._end(job, "done", result, now, now)
        with self._database.write() as db:
            db.execute(
                "DELETE FROM background_jobs WHERE status IN ('done', 'failed') AND id NOT IN "
                "(SELECT id FROM background_jobs ORDER BY id DESC LIMIT ?)",
                (_KEEP,),
            )

    def fail(self, job: Job, error: str, retry_at: datetime | None, now: datetime) -> None:
        self._end(job, "waiting" if retry_at else "failed", error, retry_at or now, now)

    def last_end(self, kind: JobKind) -> datetime | None:
        with self._database.read() as db:
            value = db.execute(
                "SELECT max(updated_at) FROM background_jobs "
                "WHERE kind = ? AND status IN ('done', 'failed')",
                (kind.value,),
            ).fetchone()[0]
        return datetime.fromisoformat(value) if value else None

    def recent(self, limit: int) -> Sequence[JobRecord]:
        with self._database.read() as db:
            rows = db.execute(
                "SELECT * FROM background_jobs ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            JobRecord(
                row["kind"],
                row["status"],
                row["attempts"],
                row["result"],
                datetime.fromisoformat(row["updated_at"]),
            )
            for row in rows
        ]

    def _end(self, job: Job, status: str, result: str, run_at: datetime, now: datetime) -> None:
        with self._database.write() as db:
            # `attempts` tells a worker that lost its lease from the one that took over.
            db.execute(
                "UPDATE background_jobs SET status = ?, result = ?, run_at = ?, updated_at = ?, "
                "lease_until = NULL WHERE id = ? AND status = 'running' AND attempts = ?",
                (status, result[:500], _text(run_at), _text(now), job.id, job.attempts),
            )


class SqliteDocumentIndex:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all(self) -> Mapping[str, str]:
        with self._database.read() as db:
            return {row[0]: row[1] for row in db.execute("SELECT * FROM indexed_files")}

    def store(self, path: str, content_hash: str) -> None:
        with self._database.write() as db:
            db.execute("INSERT OR REPLACE INTO indexed_files VALUES (?, ?)", (path, content_hash))


def _text(moment: datetime) -> str:
    """A fixed width, so that text order is time order."""
    return moment.isoformat(timespec="microseconds")
