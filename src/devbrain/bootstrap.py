"""The composition root: the only module that connects ports to implementations."""

import os
from dataclasses import dataclass
from pathlib import Path

from devbrain.application.context import ContextBuilder
from devbrain.application.integrations import IntegrationService
from devbrain.application.memories import MemoryService
from devbrain.application.projects import ProjectService
from devbrain.application.review import ReviewService
from devbrain.application.semantic import SemanticSearch
from devbrain.domain.project import Project
from devbrain.infrastructure.embeddings import FastEmbedProvider
from devbrain.infrastructure.files import LocalProjectFiles
from devbrain.infrastructure.git import GitProjectLocator
from devbrain.infrastructure.installation import JsonInstallRecords, LocalProjectTexts
from devbrain.infrastructure.redaction import PatternRedactor
from devbrain.infrastructure.sqlite.database import Database, load_migrations
from devbrain.infrastructure.sqlite.memories import SqliteMemoryRepository
from devbrain.infrastructure.sqlite.registry import REGISTRY_MIGRATIONS, SqliteProjectRegistry
from devbrain.infrastructure.sqlite.review import (
    SqliteFileTracker,
    SqliteRelationshipRepository,
)
from devbrain.infrastructure.sqlite.vectors import SqliteVectorIndex
from devbrain.infrastructure.system import EstimatingTokenCounter, SystemClock


def default_home() -> Path:
    configured = os.environ.get("DEVBRAIN_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".devbrain"


@dataclass(frozen=True, slots=True)
class Workspace:
    """Everything needed to work with one project."""

    project: Project
    memories: MemoryService
    context: ContextBuilder
    semantic: SemanticSearch
    review: ReviewService


class Application:
    def __init__(self, home: Path) -> None:
        self.home = home
        self._clock = SystemClock()
        self._redactor = PatternRedactor()
        self.embeddings = FastEmbedProvider(home / "models")
        self._databases: dict[str, Database] = {}
        self.projects = ProjectService(
            SqliteProjectRegistry(Database(home / "registry.db", REGISTRY_MIGRATIONS)),
            GitProjectLocator(),
            self._clock,
        )

    def database_path(self, project: Project) -> Path:
        return self.home / "projects" / project.id / "memory.db"

    def integrations(self, project: Project, root: Path) -> IntegrationService:
        file = self.database_path(project).with_name("integrations.json")
        return IntegrationService(LocalProjectTexts(root), JsonInstallRecords(file, root))

    def open(self, directory: Path) -> Workspace:
        project = self.projects.resolve(directory)
        database = self._databases.get(project.id)
        if database is None:
            database = Database(self.database_path(project), load_migrations())
            self._databases[project.id] = database
        semantic = SemanticSearch(self.embeddings, SqliteVectorIndex(database, project.id))
        memories = MemoryService(
            project.id,
            SqliteMemoryRepository(database, project.id),
            self._redactor,
            self._clock,
            semantic=semantic,
        )
        context = ContextBuilder(project.name, memories, EstimatingTokenCounter())
        review = ReviewService(
            memories,
            SqliteRelationshipRepository(database),
            SqliteFileTracker(database),
            LocalProjectFiles(self.projects.locate(directory).root),
            self._clock,
        )
        return Workspace(project, memories, context, semantic, review)
