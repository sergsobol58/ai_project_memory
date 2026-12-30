"""Commands for background work and settings."""

import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import timedelta
from typing import Annotated, Any

import typer

from devbrain.application.jobs import JobResult
from devbrain.domain.errors import DevBrainError, ProjectNotInitializedError
from devbrain.presentation.state import State

_STOP_SECONDS = 5


def scan(ctx: typer.Context) -> None:
    """Read changed project documents and save what they hold as candidates."""
    state: State = ctx.obj
    report = state.open().scanner.scan()
    text = (
        f"{report.files} changed files, {report.commits} new commits: "
        f"{report.added} added, {report.updated} updated"
    )
    state.emit(asdict(report), text)


def worker(
    ctx: typer.Context,
    once: Annotated[bool, typer.Option(help="Do all work now and exit, for cron.")] = False,
) -> None:
    """Keep memory up to date in the background until stopped."""
    state: State = ctx.obj
    runner = state.application.worker(state.directory)
    if once:
        runner.schedule(timedelta(0))
        results = runner.run_due()
        data = [{"job": r.kind.value, "ok": r.succeeded, "message": r.message} for r in results]
        state.emit(data, "\n".join(map(_line, results)) or "Nothing to do.")
        if not all(result.succeeded for result in results):
            raise typer.Exit(1)
        return
    stop = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop.set())
    typer.echo("Working in the background; stop with Ctrl+C.", err=True)
    runner.run_until(stop, _interval(state), lambda result: typer.echo(_line(result)))


def jobs(ctx: typer.Context) -> None:
    """Show recent background work."""
    state: State = ctx.obj
    rows: list[dict[str, Any]] = [
        asdict(record) | {"updated_at": record.updated_at.isoformat(timespec="seconds")}
        for record in state.open().jobs.recent(20)
    ]
    lines = [
        f"{row['updated_at']}  {row['kind']:15} {row['status']:8} {row['result']}" for row in rows
    ]
    state.emit(rows, "\n".join(lines) or "No background work yet.")


def config(ctx: typer.Context) -> None:
    """Show the settings in effect and where they come from."""
    state: State = ctx.obj
    workspace = state.open()
    files = state.application.config_files(workspace.location.root)
    settings = asdict(workspace.config)
    lines = [f"{'found' if file.exists() else 'absent':7} {file}" for file in files]
    for section, values in settings.items():
        lines += ["", f"[{section}]", *(f"{key} = {value}" for key, value in values.items())]
    data = {"files": {str(file): file.exists() for file in files}, "settings": settings}
    state.emit(data, "\n".join(lines))


@contextmanager
def background_worker(state: State) -> Iterator[None]:
    """Run the worker beside the MCP server when settings enable it.

    Several agents may do so at once: the queue gives each job to one of them.
    Everything goes to stderr, because stdout belongs to the protocol.
    """
    stop = threading.Event()
    thread = None
    try:
        if state.open().config.worker.enabled:
            runner = state.application.worker(state.directory)
            interval = _interval(state)

            def run() -> None:
                try:
                    runner.run_until(stop, interval, lambda r: typer.echo(_line(r), err=True))
                except DevBrainError as error:
                    typer.echo(f"devbrain worker stopped: {error}", err=True)

            thread = threading.Thread(target=run, name="devbrain-worker", daemon=True)
            thread.start()
    except ProjectNotInitializedError:
        pass  # the tools explain how to initialize
    except DevBrainError as error:
        typer.echo(f"devbrain worker is off: {error}", err=True)
    try:
        yield
    finally:
        stop.set()
        if thread:
            thread.join(_STOP_SECONDS)


def _interval(state: State) -> timedelta:
    return timedelta(minutes=state.open().config.worker.interval_minutes)


def _line(result: JobResult) -> str:
    return f"{result.kind}: {'' if result.succeeded else 'FAILED, '}{result.message}"
