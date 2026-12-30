import logging
import sys

import typer

from devbrain.domain.errors import (
    ConfirmationRequiredError,
    DevBrainError,
    NotFoundError,
    ProjectNotInitializedError,
    VersionConflictError,
)
from devbrain.presentation.cli import app

# 2 is left to usage errors, which Typer reports itself.
_EXIT_CODES: dict[type[DevBrainError], int] = {
    ProjectNotInitializedError: 3,
    NotFoundError: 4,
    VersionConflictError: 5,
    ConfirmationRequiredError: 6,
}


def main() -> None:
    try:
        app()
    except DevBrainError as error:
        logging.getLogger("devbrain").debug("error trace", exc_info=error)
        typer.echo(f"Error: {error}", err=True)
        sys.exit(_EXIT_CODES.get(type(error), 1))
