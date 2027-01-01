import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import ConfirmationRequiredError


@dataclass(frozen=True, slots=True)
class State:
    """Options given before the command, and how to answer the user."""

    application: Application
    directory: Path
    json_output: bool
    quiet: bool
    interactive: bool
    custom_home: Path | None
    """Set when the data is not in the default place, so agents must be told."""

    def open(self) -> Workspace:
        return self.application.open(self.directory)

    def emit(self, data: Any, text: str = "") -> None:
        if self.json_output:
            typer.echo(json.dumps(data, ensure_ascii=False, indent=2))
        elif text and not self.quiet:
            typer.echo(text)

    def table(self, rows: list[dict[str, Any]]) -> None:
        if self.json_output:
            self.emit(rows)
            return
        if not rows:
            self.emit(rows, "Nothing found.")
            return
        table = Table("ID", "Type", "Status", "Title", box=None, header_style="bold")
        for row in rows:
            status = row["status"] + (" ✓" if row["verified"] else "")
            table.add_row(row["id"], row["type"], status, escape(row["title"]))
        # Piped output has no terminal width, and shortened IDs would be useless there.
        Console(width=None if sys.stdout.isatty() else 200).print(table)

    def confirm(self, question: str, yes: bool) -> None:
        if yes:
            return
        if not self.interactive:
            raise ConfirmationRequiredError(f"{question} Repeat with --yes to confirm.")
        typer.confirm(question, abort=True, err=True)
