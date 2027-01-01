"""Commands that copy, move, measure and check the data."""

import json
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from devbrain.domain.errors import DevBrainError, StorageError, ValidationError
from devbrain.infrastructure.diagnostics import Check, check_database, check_environment
from devbrain.presentation.state import State

_MAX_IMPORT_BYTES = 100_000_000


class ExportFormat(StrEnum):
    JSON = "json"
    MARKDOWN = "markdown"


def backup(
    ctx: typer.Context,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Default: the backups folder.")
    ] = None,
) -> None:
    """Copy the whole memory of this project, with history, to one file."""
    state: State = ctx.obj
    path = state.open().backups.create(state.application.clock.now(), output)
    state.emit({"file": str(path)}, f"Saved {path}")


def restore(
    ctx: typer.Context,
    file: Path,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Replace the memory of this project by a backup. The present state is saved first."""
    state: State = ctx.obj
    workspace = state.open()
    state.confirm(f"Replace the memory of {workspace.project.name} by {file}?", yes)
    previous = workspace.backups.restore(file, state.application.clock.now())
    state.emit(
        {"restored": str(file), "previous": str(previous)},
        f"Restored {file}\nThe state before that is in {previous}",
    )


def cleanup(ctx: typer.Context, yes: Annotated[bool, typer.Option("--yes", "-y")] = False) -> None:
    """Apply the retention rules of the global settings file. All are off by default."""
    state: State = ctx.obj
    service = state.open().cleanup
    plan = service.plan()
    data = {
        "erase": [memory.id for memory in plan.erase],
        "archive": [memory.id for memory in plan.archive],
        "backups": [str(path) for path in plan.backups],
    }
    if plan.empty:
        state.emit(data, "Nothing to clean up.")
        return
    question = (
        f"Erase {len(plan.erase)} deleted memories for good, archive {len(plan.archive)}, "
        f"and remove {len(plan.backups)} old backups?"
    )
    state.confirm(question, yes)
    service.run(plan)
    state.emit(data, str(plan))


def export(
    ctx: typer.Context,
    form: Annotated[ExportFormat, typer.Option("--format")] = ExportFormat.JSON,
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Default: print.")] = None,
) -> None:
    """Write current and archived memories, without history, as JSON or Markdown."""
    state: State = ctx.obj
    transfer = state.open().transfer
    if form is ExportFormat.JSON:
        text = json.dumps(transfer.export_data(), ensure_ascii=False, indent=2) + "\n"
    else:
        text = transfer.export_markdown()
    if output is None:
        typer.echo(text, nl=False)
        return
    try:
        with output.open("x", encoding="utf-8") as file:
            file.write(text)
    except FileExistsError as error:
        raise ValidationError(f"{output} already exists") from error
    except OSError as error:
        raise StorageError(f"cannot write {output}: {error}") from error
    state.emit({"file": str(output)}, f"Saved {output}")


def import_command(
    ctx: typer.Context,
    file: Path,
    trust: Annotated[
        bool, typer.Option("--trust", help="Keep verified and active states: for your own export.")
    ] = False,
) -> None:
    """Add memories from a JSON export. They wait for review unless --trust is given."""
    state: State = ctx.obj
    try:
        if file.stat().st_size > _MAX_IMPORT_BYTES:
            raise ValidationError(f"{file} is too large")
        data = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise ValidationError(f"cannot read {file}: {error}") from error
    report = state.open().transfer.import_data(data, trusted=trust)
    state.emit(asdict(report), f"{report.added} added, {report.skipped} already here")


def reindex(ctx: typer.Context) -> None:
    """Rebuild the search indexes from the stored memories."""
    state: State = ctx.obj
    workspace = state.open()
    count = workspace.memories.rebuild_index()
    embedded = workspace.semantic.rebuild()
    state.emit(
        {"indexed": count, "embedded": embedded}, f"Indexed {count} memories, embedded {embedded}"
    )


def stats(ctx: typer.Context) -> None:
    """Count memories by status and type."""
    state: State = ctx.obj
    workspace = state.open()
    by_status, by_type = workspace.memories.count_by_status(), workspace.memories.count_by_type()
    size = state.application.database_path(workspace.project).stat().st_size
    data = {"by_status": by_status, "by_type": by_type, "database_bytes": size}
    lines = [f"Database: {size / 1_000_000:.1f} MB"]
    for heading, counts in (("Status", by_status), ("Current, by type", by_type)):
        lines += ["", heading, *(f"  {name:18} {count}" for name, count in sorted(counts.items()))]
    state.emit(data, "\n".join(lines))


def doctor(ctx: typer.Context) -> None:
    """Check the installation and the memory of this project."""
    state: State = ctx.obj
    checks = check_environment(state.application.home)
    try:
        workspace = state.open()
    except DevBrainError as error:
        checks.append(Check("Project", False, str(error)))
    else:
        checks.append(Check("Project", True, f"{workspace.project.name} ({workspace.project.id})"))
        checks.append(check_database(state.application.database(workspace.project)))
        newest = workspace.backups.newest()
        checks.append(Check("Backup", True, str(newest) if newest else "none yet"))
        ready = workspace.semantic.available()
        detail = "ready" if ready else "off; keyword search is used"
        checks.append(Check("Semantic search", True, detail))
    lines = [f"{'ok  ' if check.ok else 'FAIL'}  {check.name}: {check.detail}" for check in checks]
    state.emit([asdict(check) for check in checks], "\n".join(lines))
    if not all(check.ok for check in checks):
        raise typer.Exit(1)


def eval_command(
    ctx: typer.Context,
    form: Annotated[ExportFormat, typer.Option("--format")] = ExportFormat.MARKDOWN,
    scale: Annotated[
        int, typer.Option(min=100, max=100_000, help="Memories in the latency test.")
    ] = 1000,
) -> None:
    """Measure retrieval and review on a bundled dataset, in a temporary folder."""
    from devbrain.evaluation.runner import evaluate, to_markdown  # needed only here

    state: State = ctx.obj
    report: dict[str, Any] = evaluate(state.application.home / "models", scale)
    as_json = state.json_output or form is ExportFormat.JSON
    typer.echo(json.dumps(report, ensure_ascii=False, indent=2) if as_json else to_markdown(report))
