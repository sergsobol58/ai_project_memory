"""Errors that callers can act on. Messages are safe to show to users and agents."""


class DevBrainError(Exception):
    """Base class for expected failures."""


class ValidationError(DevBrainError):
    pass


class NotFoundError(DevBrainError):
    pass


class ProjectNotInitializedError(DevBrainError):
    pass


class VersionConflictError(DevBrainError):
    pass


class ConfirmationRequiredError(DevBrainError):
    pass


class StorageError(DevBrainError):
    pass


class EmbeddingsUnavailableError(DevBrainError):
    pass
