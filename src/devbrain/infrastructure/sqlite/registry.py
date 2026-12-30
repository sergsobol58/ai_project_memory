import sqlite3
from datetime import datetime
from pathlib import Path

from devbrain.domain.project import Project
from devbrain.infrastructure.sqlite.database import Database

REGISTRY_MIGRATIONS = (
    """
    CREATE TABLE projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, root TEXT NOT NULL, created_at TEXT NOT NULL
    );
    CREATE TABLE identities (
        identity TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects (id)
    );
    """,
)


class SqliteProjectRegistry:
    def __init__(self, database: Database) -> None:
        self._database = database

    def find(self, identity: str) -> Project | None:
        with self._database.read() as db:
            return _find(db, identity)

    def get(self, project_id: str) -> Project | None:
        with self._database.read() as db:
            row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return _project(row) if row else None

    def add(self, project: Project, identity: str) -> Project:
        with self._database.write() as db:
            if existing := _find(db, identity):
                return existing
            db.execute(
                "INSERT INTO projects VALUES (?, ?, ?, ?)",
                (project.id, project.name, str(project.root), project.created_at.isoformat()),
            )
            db.execute("INSERT INTO identities VALUES (?, ?)", (identity, project.id))
        return project

    def link(self, project_id: str, identity: str) -> None:
        with self._database.write() as db:
            db.execute("INSERT OR IGNORE INTO identities VALUES (?, ?)", (identity, project_id))


def _find(db: sqlite3.Connection, identity: str) -> Project | None:
    row = db.execute(
        "SELECT p.* FROM projects p JOIN identities i ON i.project_id = p.id WHERE i.identity = ?",
        (identity,),
    ).fetchone()
    return _project(row) if row else None


def _project(row: sqlite3.Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        root=Path(row["root"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )
