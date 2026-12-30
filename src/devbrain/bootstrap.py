"""The composition root: the only module that connects ports to implementations."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from devbrain.application.context import ContextBuilder
from devbrain.application.integrations import IntegrationService
from devbrain.application.jobs import Cancelled, Handler, JobKind, JobQueue, JobRunner
from devbrain.application.memories import MemoryService, RankingWeights
from devbrain.application.projects import ProjectService
from devbrain.application.review import ReviewService
from devbrain.application.scanning import DocumentScanner
from devbrain.application.semantic import SemanticSearch
from devbrain.application.transfer import TransferService
from devbrain.config import Config, load_config
from devbrain.domain.project import Project, ProjectLocation
from devbrain.infrastructure.embeddings import FastEmbedProvider
from devbrain.infrastructure.files import LocalProjectFiles
from devbrain.infrastructure.git import GitProjectLocator
from devbrain.infrastructure.installation import JsonInstallRecords, LocalProjectTexts
from devbrain.infrastructure.redaction import PatternRedactor
from devbrain.infrastructure.sqlite.backup import SqliteBackups
from devbrain.infrastructure.sqlite.database import Database, load_migrations
from devbrain.infrastructure.sqlite.jobs import SqliteDocumentIndex, SqliteJobQueue
from devbrain.infrastructure.sqlite.memories import SqliteMemoryRepository
from devbrain.infrastructure.sqlite.registry import REGISTRY_MIGRATIONS, SqliteProjectRegistry
from devbrain.infrastructure.sqlite.review import (
    SqliteFileTracker,
    SqliteRelationshipRepository,
)
from devbrain.infrastructure.sqlite.vectors import SqliteVectorIndex
from devbrain.infrastructure.system import EstimatingTokenCounter, SystemClock

_LOG = logging.getLogger(__name__)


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
    scanner: DocumentScanner
    jobs: JobQueue
    config: Config
    location: ProjectLocation
    transfer: TransferService
    backups: SqliteBackups


class Application:
    def __init__(self, home: Path, models: Path | None = None) -> None:
        self.home = home
        self.clock = SystemClock()
        self._redactor = PatternRedactor()
        self.embeddings = FastEmbedProvider(models or home / "models")
        self._databases: dict[str, Database] = {}
        self.projects = ProjectService(
            SqliteProjectRegistry(Database(home / "registry.db", REGISTRY_MIGRATIONS)),
            GitProjectLocator(),
            self.clock,
        )

    def database_path(self, project: Project) -> Path:
        return self.home / "projects" / project.id / "memory.db"

    def integrations(self, project: Project, root: Path) -> IntegrationService:
        file = self.database_path(project).with_name("integrations.json")
        return IntegrationService(LocalProjectTexts(root), JsonInstallRecords(file, root))

    def database(self, project: Project) -> Database:
        if project.id not in self._databases:
            self._databases[project.id] = Database(self.database_path(project), load_migrations())
        return self._databases[project.id]

    def open(self, directory: Path) -> Workspace:
        project = self.projects.resolve(directory)
        location = self.projects.locate(directory)
        config = load_config(self.config_files(location.root))
        _LOG.debug("project %s, database %s", project.id, self.database_path(project))
        database = self.database(project)
        semantic = SemanticSearch(
            self.embeddings,
            SqliteVectorIndex(database, project.id),
            config.retrieval.min_similarity,
        )
        memories = MemoryService(
            project.id,
            SqliteMemoryRepository(database, project.id),
            self._redactor,
            self.clock,
            weights=RankingWeights(
                config.retrieval.relevance,
                config.retrieval.trust,
                config.retrieval.importance,
                config.retrieval.recency,
            ),
            semantic=semantic,
        )
        context = ContextBuilder(project.name, memories, EstimatingTokenCounter())
        files = LocalProjectFiles(location.root)
        relationships = SqliteRelationshipRepository(database)
        review = ReviewService(
            memories,
            relationships,
            SqliteFileTracker(database),
            files,
            self.clock,
        )
        scanner = DocumentScanner(
            memories, review, files, SqliteDocumentIndex(database), config.memory.documents
        )
        return Workspace(
            project,
            memories,
            context,
            semantic,
            review,
            scanner,
            SqliteJobQueue(database),
            config,
            location,
            TransferService(project.id, project.name, memories, relationships, review, self.clock),
            SqliteBackups(database, self.database_path(project).with_name("backups"), project.id),
        )

    def config_files(self, root: Path) -> tuple[Path, Path]:
        return self.home / "config.toml", root / ".devbrain" / "config.toml"

    def worker(self, directory: Path) -> JobRunner:
        """Background work for one checkout. Only work that can do something is included."""
        workspace = self.open(directory)

        def on_known_branch(action: Callable[[], str]) -> Handler:
            # Files of an unfinished branch say nothing about the shared knowledge.
            def run(_: Cancelled) -> str:
                current = self.projects.locate(directory)
                if current.is_git and current.branch not in workspace.config.worker.branches:
                    return f"skipped on branch {current.branch or '(none)'}"
                return action()

            return run

        def check() -> str:
            found = workspace.review.check_files()
            marked = sum(item.marked for item in found)
            return f"{marked} marked stale, {len(found) - marked} worth a look"

        def scan() -> str:
            report = workspace.scanner.scan()
            return f"{report.files} files, {report.added} added, {report.updated} updated"

        handlers: dict[JobKind, Handler] = {JobKind.CHECK_FILES: on_known_branch(check)}
        if workspace.config.memory.auto_extract:
            handlers[JobKind.SCAN_DOCUMENTS] = on_known_branch(scan)
        if workspace.semantic.available():
            handlers[JobKind.EMBED] = lambda cancelled: (
                f"{workspace.semantic.index_all(cancelled)} embedded"
            )
        return JobRunner(workspace.jobs, handlers, self.clock)
