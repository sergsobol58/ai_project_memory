from pathlib import Path
from uuid import uuid4

from devbrain.application.ports import Clock, ProjectLocator, ProjectRegistry
from devbrain.domain.errors import NotFoundError, ProjectNotInitializedError, ValidationError
from devbrain.domain.project import Project, ProjectLocation


class ProjectService:
    def __init__(self, registry: ProjectRegistry, locator: ProjectLocator, clock: Clock) -> None:
        self._registry = registry
        self._locator = locator
        self._clock = clock

    def locate(self, directory: Path) -> ProjectLocation:
        return self._locator.locate(directory)

    def initialize(self, directory: Path, name: str | None = None) -> tuple[Project, bool]:
        """Return the project and whether it was created now."""
        location = self._locator.locate(directory)
        if existing := self._registry.find(location.identity):
            return existing, False
        project = Project(
            id=str(uuid4()),
            name=(name or location.root.name).strip() or "project",
            root=location.root,
            created_at=self._clock.now(),
        )
        stored = self._registry.add(project, location.identity)
        return stored, stored.id == project.id

    def link(self, directory: Path, project_id: str) -> Project:
        """Attach a moved or re-cloned directory to an existing project."""
        project = self._registry.get(project_id)
        if project is None:
            raise NotFoundError(f"no project with id {project_id}")
        location = self._locator.locate(directory)
        current = self._registry.find(location.identity)
        if current is not None and current.id != project_id:
            raise ValidationError(f"this directory already belongs to project {current.id}")
        self._registry.link(project_id, location.identity)
        return project

    def resolve(self, directory: Path) -> Project:
        location = self._locator.locate(directory)
        if project := self._registry.find(location.identity):
            return project
        if not location.is_git:
            for parent in location.root.parents:
                if project := self._registry.find(str(parent)):
                    return project
        raise ProjectNotInitializedError(
            f"no DevBrain project for {location.root}; run `devbrain init` there first"
        )
