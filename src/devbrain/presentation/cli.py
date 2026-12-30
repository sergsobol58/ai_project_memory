"""Command line. Its caller is taken to be the developer."""

import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from devbrain.application.extraction import extract as extract_candidates
from devbrain.application.memories import NewMemory, Strategy
from devbrain.application.ports import MemoryFilter
from devbrain.application.review import Findings, Pair
from devbrain.bootstrap import Application, Workspace, default_home
from devbrain.domain.errors import ValidationError
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    MemoryStatus,
    MemoryType,
    RelationType,
    SourceType,
)
from devbrain.presentation.cli_agents import hook, integrations_app
from devbrain.presentation.cli_data import (
    backup,
    cleanup,
    doctor,
    eval_command,
    export,
    import_command,
    reindex,
    restore,
    stats,
)
from devbrain.presentation.cli_review import review
from devbrain.presentation.cli_worker import background_worker, config, jobs, scan, worker
from devbrain.presentation.state import State
from devbrain.presentation.views import (
    context_view,
    hit_view,
    memory_preview,
    memory_text,
    memory_view,
    pair_view,
)

app = typer.Typer(
    name="devbrain",
    help="Local project memory for AI coding agents.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
app.add_typer(integrations_app, name="integrations")
_COMMANDS: tuple[Callable[..., None], ...] = (
    *(review, hook, scan, worker, jobs, config),
    *(backup, restore, export, reindex, stats, doctor, cleanup),
)
for command in _COMMANDS:
    app.command()(command)
app.command("import")(import_command)
app.command("eval")(eval_command)

_TITLE_LENGTH = 80
MemoryId = Annotated[
    str, typer.Argument(help="An ID, or its first characters: at least 4, and only one may fit.")
]
Expires = Annotated[
    datetime | None,
    typer.Option(formats=["%Y-%m-%d"], help="From this day on the memory needs a new check."),
]


@app.callback()
def _main(
    ctx: typer.Context,
    directory: Annotated[
        Path, typer.Option("--project-dir", "-C", help="Work as if started here.")
    ] = Path(),
    home: Annotated[
        Path | None,
        typer.Option(envvar="DEVBRAIN_HOME", help="Where all data lives. Default: ~/.devbrain"),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Print only results.")] = False,
    verbose: Annotated[
        bool, typer.Option("--verbose", help="Print details and error traces to stderr.")
    ] = False,
    non_interactive: Annotated[
        bool, typer.Option("--non-interactive", help="Never ask questions.")
    ] = False,
) -> None:
    if verbose:
        logger = logging.getLogger("devbrain")
        logger.setLevel(logging.DEBUG)
        logger.addHandler(logging.StreamHandler())
    custom_home = home.expanduser().resolve() if home else None
    ctx.obj = State(
        application=Application(custom_home or default_home()),
        directory=directory,
        json_output=json_output,
        quiet=quiet,
        interactive=not non_interactive and sys.stdin.isatty(),
        custom_home=custom_home,
    )


@app.command()
def init(
    ctx: typer.Context,
    name: Annotated[str | None, typer.Option(help="Project name.")] = None,
    link: Annotated[
        str | None, typer.Option(help="Use the memory of this project ID (moved repository).")
    ] = None,
) -> None:
    """Create the memory of this project. Writes nothing into the repository."""
    state: State = ctx.obj
    projects = state.application.projects
    if link:
        project, created = projects.link(state.directory, link), False
    else:
        project, created = projects.initialize(state.directory, name)
    state.application.open(state.directory).memories.count_by_status()
    path = state.application.database_path(project)
    verb = "Created" if created else "Using existing"
    state.emit(
        {"id": project.id, "name": project.name, "created": created, "database": str(path)},
        f"{verb} project {project.name} ({project.id})\nMemory: {path}",
    )


@app.command()
def status(ctx: typer.Context) -> None:
    """Show the current project and how many memories it has."""
    state: State = ctx.obj
    workspace = state.open()
    location = state.application.projects.locate(state.directory)
    counts = workspace.memories.count_by_status()
    summary = ", ".join(f"{count} {name}" for name, count in sorted(counts.items())) or "empty"
    state.emit(
        {
            "id": workspace.project.id,
            "name": workspace.project.name,
            "directory": str(location.root),
            "branch": location.branch,
            "commit": location.commit,
            "memories": counts,
        },
        f"Project: {workspace.project.name} ({workspace.project.id})\n"
        f"Directory: {location.root}\nBranch: {location.branch or '-'}\nMemories: {summary}",
    )


@app.command()
def serve(
    ctx: typer.Context,
    advanced: Annotated[bool, typer.Option(help="Also offer review tools.")] = False,
) -> None:
    """Run the MCP server over stdio."""
    from devbrain.presentation.mcp import create_server  # slow to import, needed only here

    state: State = ctx.obj
    with background_worker(state):
        create_server(state.open, advanced=advanced).run()


@app.command()
def index(
    ctx: typer.Context,
    download: Annotated[
        bool, typer.Option(help="Allow downloading the model (about 240 MB) once.")
    ] = False,
) -> None:
    """Prepare semantic search: embed all current memories locally."""
    state: State = ctx.obj
    workspace = state.open()
    if download:
        state.application.embeddings.download()
    count = workspace.semantic.index_all()
    model = state.application.embeddings.model
    state.emit({"embedded": count, "model": model}, f"Embedded {count} memories with {model}")


@app.command()
def remember(
    ctx: typer.Context,
    content: Annotated[str, typer.Argument(help="What to remember.")],
    title: Annotated[str | None, typer.Option(help="Default: start of the content.")] = None,
    memory_type: Annotated[MemoryType, typer.Option("--type", "-t")] = MemoryType.SEMANTIC,
    reason: Annotated[str, typer.Option()] = "",
    scope: Annotated[str, typer.Option()] = "",
    tag: Annotated[list[str] | None, typer.Option()] = None,
    file: Annotated[list[str] | None, typer.Option()] = None,
    symbol: Annotated[list[str] | None, typer.Option()] = None,
    source: Annotated[SourceType, typer.Option()] = SourceType.USER_CONFIRMED,
    reference: Annotated[str, typer.Option(help="Commit, path or URL.")] = "",
    importance: Annotated[float, typer.Option(min=0, max=1)] = 0.5,
    expires: Expires = None,
) -> None:
    """Save knowledge. It is stored as verified unless --source says otherwise."""
    state: State = ctx.obj
    workspace = state.open()
    saved = workspace.memories.remember(
        NewMemory(
            title=title or _title_from(content),
            content=content,
            type=memory_type,
            source_type=source,
            reason=reason,
            scope=scope,
            tags=tag or (),
            related_files=file or (),
            related_symbols=symbol or (),
            source_reference=reference,
            importance=importance,
            expires_at=expires and expires.astimezone(UTC),
        ),
        verified=source is SourceType.USER_CONFIRMED,
    )
    _warn_redactions(saved.redactions)
    _warn_findings(workspace.review.after_change(saved.memory))
    state.emit(memory_view(saved.memory), f"Remembered {saved.memory.id}")


@app.command()
def search(
    ctx: typer.Context,
    query: str,
    memory_type: Annotated[list[MemoryType] | None, typer.Option("--type", "-t")] = None,
    tag: Annotated[list[str] | None, typer.Option()] = None,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 10,
    strategy: Annotated[
        Strategy, typer.Option(help="Semantic and hybrid load a model, which takes seconds.")
    ] = Strategy.KEYWORD,
    explain: Annotated[bool, typer.Option(help="Show score parts (with --json).")] = False,
) -> None:
    """Search current memories."""
    state: State = ctx.obj
    where = MemoryFilter(types=memory_type or (), tags=tag or ())
    hits = state.open().memories.search(query, where, limit, strategy).hits
    state.table([hit_view(hit, explain=explain) for hit in hits])


@app.command()
def recall(ctx: typer.Context, topic: str) -> None:
    """Show what is known about a topic, with content and sources."""
    state: State = ctx.obj
    hits = state.open().memories.search(topic, limit=5, strategy=Strategy.KEYWORD).hits
    blocks = [memory_text(hit.memory) for hit in hits]
    state.emit([memory_view(h.memory) for h in hits], "\n\n".join(blocks) or "Nothing found.")


@app.command()
def context(
    ctx: typer.Context,
    task: str,
    budget: Annotated[int, typer.Option(help="Token budget.")] = 4000,
    file: Annotated[list[str] | None, typer.Option()] = None,
    symbol: Annotated[list[str] | None, typer.Option()] = None,
) -> None:
    """Print the project context an agent would get for a task."""
    state: State = ctx.obj
    built = state.open().context.build(
        task, files=file or (), symbols=symbol or (), token_budget=budget
    )
    if state.json_output:
        state.emit(context_view(built))
    else:
        typer.echo(built.markdown)


@app.command("list")
def list_command(
    ctx: typer.Context,
    memory_type: Annotated[list[MemoryType] | None, typer.Option("--type", "-t")] = None,
    status_filter: Annotated[list[MemoryStatus] | None, typer.Option("--status")] = None,
    scope: Annotated[str | None, typer.Option()] = None,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 20,
) -> None:
    """List memories; current ones unless --status is given."""
    state: State = ctx.obj
    where = MemoryFilter(
        types=memory_type or (), statuses=status_filter or CURRENT_STATUSES, scope=scope
    )
    state.table([memory_preview(m) for m in state.open().memories.find(where, limit)])


@app.command()
def show(
    ctx: typer.Context,
    memory_id: MemoryId,
    history: Annotated[bool, typer.Option(help="Include earlier versions.")] = False,
) -> None:
    """Show one memory in full."""
    state: State = ctx.obj
    memories = state.open().memories
    memory_id = memories.resolve(memory_id)
    memory = memories.get(memory_id)
    data, text = memory_view(memory), memory_text(memory)
    if history:
        records = memories.history(memory_id)
        data["history"] = [
            {
                "version": r.version,
                "change": r.change,
                "changed_at": r.changed_at.isoformat(),
                "title": r.memory.title,
                "content": r.memory.content,
            }
            for r in records
        ]
        text += "\n\nHistory:\n" + "\n".join(
            f"  v{r.version} {r.change} {r.changed_at:%Y-%m-%d %H:%M} - {r.memory.content}"
            for r in records
        )
    state.emit(data, text)


@app.command()
def update(
    ctx: typer.Context,
    memory_id: MemoryId,
    title: Annotated[str | None, typer.Option()] = None,
    content: Annotated[str | None, typer.Option()] = None,
    reason: Annotated[str | None, typer.Option()] = None,
    scope: Annotated[str | None, typer.Option()] = None,
    tag: Annotated[list[str] | None, typer.Option(help="Replaces all tags.")] = None,
    importance: Annotated[float | None, typer.Option(min=0, max=1)] = None,
    expires: Expires = None,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Change a memory. It has to be verified again afterwards."""
    state: State = ctx.obj
    workspace = state.open()
    memories = workspace.memories
    options = {
        "title": title,
        "content": content,
        "reason": reason,
        "scope": scope,
        "tags": tag,
        "importance": importance,
        "expires_at": expires and expires.astimezone(UTC),
    }
    changes = {key: value for key, value in options.items() if value is not None}
    memory_id = memories.resolve(memory_id)
    current = memories.get(memory_id)
    if current.verified and changes:
        state.confirm("This memory is verified. Change it?", yes)
    saved = memories.update(memory_id, changes, current.version, confirmed=True)
    _warn_redactions(saved.redactions)
    _warn_findings(workspace.review.after_change(saved.memory))
    state.emit(memory_view(saved.memory), f"Updated to version {saved.memory.version}")


@app.command()
def verify(ctx: typer.Context, memory_id: MemoryId) -> None:
    """Confirm that a memory is correct and current."""
    state: State = ctx.obj
    workspace = state.open()
    memory = workspace.memories.verify(workspace.memories.resolve(memory_id))
    _warn_findings(workspace.review.after_change(memory))
    state.emit(memory_view(memory), f"Verified {memory.id}")


@app.command()
def archive(
    ctx: typer.Context,
    memory_id: MemoryId,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Take a memory out of normal retrieval."""
    state: State = ctx.obj
    memories = state.open().memories
    memory_id = memories.resolve(memory_id)
    if memories.get(memory_id).verified:
        state.confirm("This memory is verified. Archive it?", yes)
    memory = memories.archive(memory_id, confirmed=True)
    state.emit(memory_view(memory), f"Archived {memory.id}")


@app.command()
def delete(
    ctx: typer.Context,
    memory_id: MemoryId,
    permanent: Annotated[bool, typer.Option(help="Erase it with its history.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Delete a memory. History is kept unless --permanent is given."""
    state: State = ctx.obj
    memories = state.open().memories
    full_id = memories.resolve(memory_id)
    if permanent and yes and memory_id != full_id:
        raise ValidationError("to erase without a question, give the full ID")
    memory_id, memory = full_id, memories.get(full_id)
    if permanent:
        state.confirm(f'Erase "{memory.title}" permanently?', yes)
        memories.purge(memory_id, confirmed=True)
    else:
        if memory.verified:
            state.confirm("This memory is verified. Delete it?", yes)
        memories.delete(memory_id, confirmed=True)
    state.emit({"id": memory_id, "permanent": permanent}, f"Deleted {memory_id}")


@app.command()
def conflicts(ctx: typer.Context) -> None:
    """List memories that seem to contradict each other."""
    state: State = ctx.obj
    _emit_pairs(state, state.open().review.conflicts())


@app.command()
def duplicates(ctx: typer.Context) -> None:
    """List memories that say nearly the same."""
    state: State = ctx.obj
    _emit_pairs(state, state.open().review.duplicates())


@app.command()
def supersede(
    ctx: typer.Context,
    old_id: MemoryId,
    new_id: MemoryId,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Replace a memory by a newer one. Both are kept."""
    state: State = ctx.obj
    workspace = state.open()
    old_id, new_id = map(workspace.memories.resolve, (old_id, new_id))
    old, new = workspace.memories.get(old_id), workspace.memories.get(new_id)
    state.confirm(f'Replace "{old.title}" by "{new.title}"?', yes)
    workspace.review.supersede(old_id, new_id, confirmed=True)
    state.emit({"superseded": old_id, "by": new_id}, f"{old_id} is superseded by {new_id}")


@app.command()
def merge(
    ctx: typer.Context,
    kept_id: MemoryId,
    duplicate_id: MemoryId,
    yes: Annotated[bool, typer.Option("--yes", "-y")] = False,
) -> None:
    """Add what a duplicate knows to another memory, and mark the duplicate as superseded."""
    state: State = ctx.obj
    workspace = state.open()
    kept_id, duplicate_id = map(workspace.memories.resolve, (kept_id, duplicate_id))
    kept, duplicate = workspace.memories.get(kept_id), workspace.memories.get(duplicate_id)
    state.confirm(f'Merge "{duplicate.title}" into "{kept.title}"?', yes)
    merged = workspace.review.merge(kept_id, duplicate_id, confirmed=True)
    state.emit(memory_view(merged), f"{duplicate_id} is merged into {kept_id}")


@app.command()
def link(
    ctx: typer.Context, source_id: MemoryId, relationship: RelationType, target_id: MemoryId
) -> None:
    """Record a relationship between two memories."""
    state: State = ctx.obj
    if relationship is RelationType.SUPERSEDES:
        raise ValidationError("use `devbrain supersede` for that")
    workspace = state.open()
    source_id, target_id = map(workspace.memories.resolve, (source_id, target_id))
    workspace.review.relate(source_id, target_id, relationship)
    state.emit({"saved": True}, "Saved")


@app.command()
def stale(
    ctx: typer.Context,
    check: Annotated[
        bool, typer.Option(help="First check related files, dependency versions and expiry dates.")
    ] = False,
) -> None:
    """List possibly outdated memories and why they are."""
    state: State = ctx.obj
    workspace = state.open()
    if check:
        for item in workspace.review.check():
            action = "marked stale" if item.marked else "worth a look"
            typer.echo(f"{item.memory.id} {action}: {item.reason}", err=True)
    where = MemoryFilter(statuses=(MemoryStatus.STALE,))
    found = workspace.memories.find(where, 100)
    lines = [
        f"{m.id}  {_title_from(m.title)}\n  {m.stale_reason or 'no reason kept'}" for m in found
    ]
    state.emit([memory_preview(m) for m in found], "\n".join(lines) or "Nothing found.")


@app.command()
def extract(
    ctx: typer.Context,
    files: Annotated[list[Path] | None, typer.Argument(help="Markdown or source files.")] = None,
    commits: Annotated[
        int, typer.Option(min=0, max=500, help="Also read this many of the latest commits.")
    ] = 0,
    save: Annotated[bool, typer.Option(help="Save the candidates instead of a preview.")] = False,
) -> None:
    """Find knowledge in documents and commits.

    Known headings, ADRs, `@devbrain type: text` notes, and commit lines such as `Decision: ...`.
    """
    state: State = ctx.obj
    if not files and not commits:
        raise ValidationError("name files to read, or use --commits")
    workspace = state.open()
    found = [(new, str(file)) for file in files or () for new in _read_candidates(workspace, file)]
    if commits:
        latest = workspace.scanner.commit_candidates(commits)
        found += [(new, new.source_reference) for new in latest]
    rows: list[dict[str, Any]] = []
    for new, source in found:
        row: dict[str, Any] = {"type": new.type.value, "title": new.title, "file": source}
        if save and not workspace.memories.contains(new):
            saved = workspace.memories.remember(new)
            workspace.review.track(saved.memory)
            row["id"] = saved.memory.id
        rows.append(row)
    lines = [f"{row.get('id', '-')}  {row['type']}  {row['title']}" for row in rows]
    state.emit(rows, "\n".join(lines) or "Nothing found.")


def _read_candidates(workspace: Workspace, file: Path) -> list[NewMemory]:
    path, root = file.resolve(), workspace.location.root
    if not path.is_relative_to(root):
        raise ValidationError(f"{file} is outside the project")
    try:
        text = path.read_text("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValidationError(f"cannot read {file}: {error}") from error
    return extract_candidates(text, str(path.relative_to(root)))


def _emit_pairs(state: State, pairs: list[Pair]) -> None:
    blocks = [
        f"{pair.reason}\n  {pair.first.id}  {pair.first.title}\n"
        f"  {pair.second.id}  {pair.second.title}"
        for pair in pairs
    ]
    state.emit([pair_view(pair) for pair in pairs], "\n\n".join(blocks) or "Nothing found.")


def _warn_findings(findings: Findings) -> None:
    for label, pairs in (("conflict", findings.conflicts), ("duplicate", findings.duplicates)):
        for pair in pairs:
            typer.echo(
                f"Possible {label} with {pair.second.id} ({pair.second.title}): {pair.reason}",
                err=True,
            )


def _title_from(content: str) -> str:
    line = " ".join(content.split())
    return line if len(line) <= _TITLE_LENGTH else line[: _TITLE_LENGTH - 3].rstrip() + "..."


def _warn_redactions(count: int) -> None:
    if count:
        typer.echo(f"Warning: {count} secret(s) were removed before saving.", err=True)
