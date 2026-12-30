"""Commands that connect agents, and the hook that agents call."""

import json
import shutil
import sys
from difflib import unified_diff
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from devbrain.application.integrations import (
    AgentIntegration,
    FileChange,
    IntegrationService,
    Launch,
)
from devbrain.domain.errors import DevBrainError, ProjectNotInitializedError, ValidationError
from devbrain.integrations import INTEGRATIONS
from devbrain.presentation.state import State

_MAX_PAYLOAD = 1_000_000

integrations_app = typer.Typer(help="Connect coding agents to this project.", no_args_is_help=True)

DryRun = Annotated[bool, typer.Option("--dry-run", help="Only show the changes.")]
Yes = Annotated[bool, typer.Option("--yes", "-y", help="Do not ask.")]


class HookEvent(StrEnum):
    SESSION_START = "session-start"


@integrations_app.command("list")
def list_integrations(ctx: typer.Context) -> None:
    """Show which agents are connected to this project."""
    state: State = ctx.obj
    service, launch = _prepare(state)
    rows = {}
    for name, integration in INTEGRATIONS.items():
        try:
            rows[name] = service.state(integration, launch).value
        except DevBrainError as error:
            rows[name] = f"cannot tell: {error}"
    state.emit(rows, "\n".join(f"{name:8} {status}" for name, status in rows.items()))


@integrations_app.command()
def install(
    ctx: typer.Context,
    agent: Annotated[str, typer.Argument(help=", ".join(INTEGRATIONS))],
    skills: Annotated[bool, typer.Option(help="Also add the skills.")] = True,
    dry_run: DryRun = False,
    yes: Yes = False,
) -> None:
    """Connect an agent through settings files of this project only."""
    state: State = ctx.obj
    integration = _find(agent)
    service, launch = _prepare(state)
    changes = service.plan_install(integration, launch, skills=skills)
    if not changes:
        state.emit({"agent": agent, "changed": []}, f"{agent} is already connected.")
        return
    _show(state, changes)
    if Path(launch.command).is_absolute():
        typer.echo(
            "Note: `devbrain` is not on PATH, so the settings hold a path of this computer.",
            err=True,
        )
    if not dry_run:
        state.confirm("Apply these changes?", yes)
        service.apply(changes)
    _report(state, agent, changes, dry_run, integration.next_steps)


@integrations_app.command()
def uninstall(
    ctx: typer.Context,
    agent: Annotated[str, typer.Argument(help=", ".join(INTEGRATIONS))],
    dry_run: DryRun = False,
    yes: Yes = False,
) -> None:
    """Undo `install`. The memory itself is kept."""
    state: State = ctx.obj
    integration = _find(agent)
    service, launch = _prepare(state)
    changes = service.plan_removal(integration, launch)
    if not changes:
        state.emit({"agent": agent, "changed": []}, f"{agent} is not connected.")
        return
    _show(state, changes)
    if not dry_run:
        state.confirm("Apply these changes?", yes)
        service.apply(changes)
    _report(state, agent, changes, dry_run, "")


def hook(ctx: typer.Context, event: HookEvent) -> None:
    """Called by agents: prints project context for a new session. Never fails the agent."""
    state: State = ctx.obj
    try:
        payload = {} if sys.stdin.isatty() else json.loads(sys.stdin.read(_MAX_PAYLOAD) or "{}")
        directory = payload.get("cwd") if isinstance(payload, dict) else None
        opened = state.application.open(Path(directory) if directory else state.directory)
        context = opened.context.overview(opened.config.retrieval.session_start_tokens)
    except ProjectNotInitializedError:
        return
    except Exception as error:  # memory is optional: the session must start anyway
        typer.echo(f"devbrain {event}: {error}", err=True)
        return
    if context.memory_ids:
        output = {"hookEventName": "SessionStart", "additionalContext": context.markdown}
        typer.echo(json.dumps({"hookSpecificOutput": output}, ensure_ascii=False))


def _prepare(state: State) -> tuple[IntegrationService, Launch]:
    workspace = state.open()
    root = state.application.projects.locate(state.directory).root
    options = ("--home", str(state.custom_home)) if state.custom_home else ()
    return state.application.integrations(workspace.project, root), Launch(_program(), options)


def _program() -> str:
    """Prefer the plain name, which also works for colleagues who share the settings."""
    own = Path(sys.argv[0]).resolve()
    on_path = shutil.which("devbrain")
    if on_path and Path(on_path).resolve() == own:
        return "devbrain"
    return str(own)


def _find(agent: str) -> AgentIntegration:
    if agent not in INTEGRATIONS:
        raise ValidationError(f"unknown agent {agent}; choose from {', '.join(INTEGRATIONS)}")
    return INTEGRATIONS[agent]


def _show(state: State, changes: list[FileChange]) -> None:
    if state.json_output or state.quiet:
        return
    for change in changes:
        before = (change.before or "").splitlines()
        after = (change.after or "").splitlines()
        old = change.path if change.before is not None else "/dev/null"
        new = change.path if change.after is not None else "/dev/null"
        typer.echo("\n".join(unified_diff(before, after, old, new, lineterm="")) + "\n")


def _report(
    state: State, agent: str, changes: list[FileChange], dry_run: bool, next_steps: str
) -> None:
    data: dict[str, Any] = {
        "agent": agent,
        "applied": not dry_run,
        "changed": [change.path for change in changes],
    }
    verb = "Would change" if dry_run else "Changed"
    text = f"{verb} {len(changes)} file(s)."
    state.emit(data, text if dry_run or not next_steps else f"{text}\n{next_steps}")
