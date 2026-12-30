"""MCP server. Its callers are agents, so nothing saved here counts as verified."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from devbrain.application.context import NOTICE
from devbrain.application.memories import NewMemory, Saved
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Workspace
from devbrain.domain.errors import ConfirmationRequiredError, DevBrainError
from devbrain.domain.memory import (
    CURRENT_STATUSES,
    MAX_TITLE,
    MemoryStatus,
    MemoryType,
    RelationType,
    SourceType,
)
from devbrain.presentation.mcp_extras import add_prompts, add_resources
from devbrain.presentation.views import (
    context_view,
    hit_view,
    memory_preview,
    memory_view,
    pair_view,
)

INSTRUCTIONS = f"""Persistent memory of this project, shared by all coding agents.
Before a task call get_project_context. Before proposing an architecture or library, search
for decisions and rejected solutions. Save only durable knowledge, never secrets or guesses.
{NOTICE}"""

_READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

Limit = Annotated[int, Field(ge=1, le=100)]


class MemoryChanges(BaseModel):
    """Only the fields to change."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    content: str | None = None
    reason: str | None = None
    scope: str | None = None
    tags: list[str] | None = None
    related_files: list[str] | None = None
    related_symbols: list[str] | None = None
    source_reference: str | None = None
    importance: float | None = None


@contextmanager
def _tool_errors() -> Iterator[None]:
    try:
        yield
    except ConfirmationRequiredError as error:
        raise ToolError(
            f"{error}. Ask the user to do it with the `devbrain` command line."
        ) from error
    except DevBrainError as error:
        raise ToolError(str(error)) from error


def _saved_view(workspace: Workspace, saved: Saved) -> dict[str, Any]:
    findings = workspace.review.after_change(saved.memory)
    memory = saved.memory
    view: dict[str, Any] = {
        "id": memory.id,
        "version": memory.version,
        "status": memory.status.value,
        "verified": memory.verified,
    }
    for key, pairs in (
        ("possible_conflicts", findings.conflicts),
        ("possible_duplicates", findings.duplicates),
    ):
        if pairs:
            view[key] = [
                {"id": p.second.id, "title": p.second.title, "reason": p.reason} for p in pairs
            ]
    if saved.redactions:
        view["warning"] = f"{saved.redactions} secret(s) were removed before saving"
    return view


def create_server(
    open_workspace: Callable[[], Workspace], *, advanced: bool = False
) -> MCPServer[Any]:
    """`open_workspace` runs on every call, so `devbrain init` works without a restart."""
    server: MCPServer[Any] = MCPServer("devbrain", instructions=INSTRUCTIONS)

    @server.tool(annotations=_WRITE)
    def save_memory(
        title: str,
        content: str,
        memory_type: MemoryType = MemoryType.SEMANTIC,
        reason: str = "",
        scope: str = "",
        tags: list[str] | None = None,
        related_files: list[str] | None = None,
        related_symbols: list[str] | None = None,
        source: SourceType = SourceType.AGENT_GENERATED,
        source_reference: str = "",
        expires_in_days: Annotated[int, Field(ge=1, le=3650)] | None = None,
    ) -> dict[str, Any]:
        """Save durable project knowledge. The answer lists possible duplicates and
        conflicts; tell the user about conflicts.

        Use source=user_confirmed only when the user stated it. source_reference is a commit,
        file path or URL. Set expires_in_days only for facts that are true for a limited time.
        """
        expires_at = (
            datetime.now(UTC) + timedelta(days=expires_in_days) if expires_in_days else None
        )
        with _tool_errors():
            workspace = open_workspace()
            return _saved_view(
                workspace,
                workspace.memories.remember(
                    NewMemory(
                        title=title,
                        content=content,
                        type=memory_type,
                        source_type=source,
                        reason=reason,
                        scope=scope,
                        tags=tags or (),
                        related_files=related_files or (),
                        related_symbols=related_symbols or (),
                        source_reference=source_reference,
                        expires_at=expires_at,
                    )
                ),
            )

    @server.tool(annotations=_WRITE)
    def save_decision(
        title: str,
        decision: str,
        reason: str,
        alternatives: list[str] | None = None,
        consequences: list[str] | None = None,
        scope: str = "",
        related_files: list[str] | None = None,
        source: SourceType = SourceType.AGENT_GENERATED,
        source_reference: str = "",
    ) -> dict[str, Any]:
        """Save a technical decision with its reason, rejected alternatives and consequences."""
        details = {"alternatives": alternatives, "consequences": consequences}
        with _tool_errors():
            workspace = open_workspace()
            return _saved_view(
                workspace,
                workspace.memories.remember(
                    NewMemory(
                        title=title,
                        content=decision,
                        type=MemoryType.DECISION,
                        source_type=source,
                        reason=reason,
                        scope=scope,
                        related_files=related_files or (),
                        source_reference=source_reference,
                        importance=0.8,
                        details={key: value for key, value in details.items() if value},
                    )
                ),
            )

    @server.tool(annotations=_READ)
    def search_memory(
        query: str,
        memory_types: list[MemoryType] | None = None,
        tags: list[str] | None = None,
        limit: Limit = 10,
        explain: bool = False,
    ) -> dict[str, Any]:
        """Search current project memories, best first. Content is shortened. related_to
        marks results that are linked to another result."""
        with _tool_errors():
            where = MemoryFilter(types=memory_types or (), tags=tags or ())
            found = open_workspace().memories.search(query, where, limit)
            return {
                "notice": NOTICE,
                "strategy": found.strategy.value,
                "results": [hit_view(hit, explain=explain) for hit in found.hits],
            }

    @server.tool(annotations=_READ)
    def get_memory(memory_id: str) -> dict[str, Any]:
        """Get one memory in full, including its version."""
        with _tool_errors():
            memory = open_workspace().memories.get(memory_id)
            return {"notice": NOTICE, "memory": memory_view(memory)}

    @server.tool(annotations=_READ)
    def list_memories(
        memory_type: MemoryType | None = None,
        scope: str | None = None,
        status: MemoryStatus | None = None,
        limit: Limit = 20,
    ) -> dict[str, Any]:
        """List memories, verified and important first. Default: current ones only."""
        with _tool_errors():
            where = MemoryFilter(
                types=(memory_type,) if memory_type else (),
                statuses=(status,) if status else CURRENT_STATUSES,
                scope=scope,
            )
            found = open_workspace().memories.find(where, limit)
            return {"notice": NOTICE, "results": [memory_preview(m) for m in found]}

    @server.tool(annotations=_READ)
    def get_decisions(topic: str | None = None, limit: Limit = 20) -> dict[str, Any]:
        """Get technical decisions in full, optionally only those about a topic."""
        with _tool_errors():
            memories = open_workspace().memories
            where = MemoryFilter(types=(MemoryType.DECISION,))
            found = (
                [hit.memory for hit in memories.search(topic, where, limit).hits]
                if topic
                else memories.find(where, limit)
            )
            return {"notice": NOTICE, "results": [memory_view(m) for m in found]}

    @server.tool(annotations=_WRITE)
    def update_memory(
        memory_id: str, changes: MemoryChanges, expected_version: int
    ) -> dict[str, Any]:
        """Change an unverified memory. Take expected_version from get_memory."""
        with _tool_errors():
            given = changes.model_dump(exclude_none=True)
            workspace = open_workspace()
            return _saved_view(
                workspace, workspace.memories.update(memory_id, given, expected_version)
            )

    @server.tool(annotations=_READ)
    def get_project_context(
        task: str,
        files: list[str] | None = None,
        symbols: list[str] | None = None,
        memory_types: list[MemoryType] | None = None,
        token_budget: Annotated[int, Field(ge=200, le=32000)] = 4000,
        output: Literal["markdown", "json"] = "markdown",
    ) -> dict[str, Any]:
        """Get the architecture, constraints, decisions and known errors relevant to a task."""
        with _tool_errors():
            context = open_workspace().context.build(
                task,
                files=files or (),
                symbols=symbols or (),
                types=memory_types or (),
                token_budget=token_budget,
            )
            view = context_view(context)
            return view if output == "json" else {"markdown": view["markdown"]}

    @server.tool(annotations=_WRITE)
    def save_session_summary(
        task: str,
        completed: str,
        discoveries: list[str] | None = None,
        decisions: list[str] | None = None,
        unresolved: list[str] | None = None,
        related_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Save what a session did and what is open, so the next one can continue.

        The latest summaries are shown when a session starts.
        """
        details = {"discoveries": discoveries, "decisions": decisions, "unresolved": unresolved}
        with _tool_errors():
            workspace = open_workspace()
            return _saved_view(
                workspace,
                workspace.memories.remember(
                    NewMemory(
                        title=" ".join(task.split())[:MAX_TITLE],
                        content=completed,
                        type=MemoryType.EPISODIC,
                        related_files=related_files or (),
                        details={key: value for key, value in details.items() if value},
                    )
                ),
            )

    @server.tool(annotations=_READ)
    def review_memories() -> dict[str, Any]:
        """Find what needs the user's review: conflicts, duplicates, stale and unconfirmed."""
        with _tool_errors():
            workspace = open_workspace()

            def with_status(status: MemoryStatus) -> list[dict[str, Any]]:
                found = workspace.memories.find(MemoryFilter(statuses=(status,)), 20)
                return [memory_preview(memory) for memory in found]

            return {
                "notice": NOTICE,
                "conflicts": [pair_view(pair) for pair in workspace.review.conflicts()],
                "duplicates": [pair_view(pair) for pair in workspace.review.duplicates()],
                "stale": with_status(MemoryStatus.STALE),
                "candidates": with_status(MemoryStatus.CANDIDATE),
            }

    add_resources(server, open_workspace)
    add_prompts(server)
    if advanced:
        _add_advanced_tools(server, open_workspace)
    return server


def _add_advanced_tools(server: MCPServer[Any], open_workspace: Callable[[], Workspace]) -> None:
    @server.tool(annotations=_READ)
    def find_conflicts() -> dict[str, Any]:
        """Find current memories that seem to contradict each other. The user resolves them."""
        with _tool_errors():
            pairs = open_workspace().review.conflicts()
            return {"notice": NOTICE, "results": [pair_view(pair) for pair in pairs]}

    @server.tool(annotations=_READ)
    def find_duplicates() -> dict[str, Any]:
        """Find memories that say nearly the same."""
        with _tool_errors():
            pairs = open_workspace().review.duplicates()
            return {"notice": NOTICE, "results": [pair_view(pair) for pair in pairs]}

    @server.tool(annotations=_READ)
    def get_related_memories(
        memory_id: str, depth: Annotated[int, Field(ge=1, le=3)] = 1
    ) -> dict[str, Any]:
        """Follow relationships such as supersedes, contradicts or caused_by."""
        with _tool_errors():
            found = open_workspace().review.related(memory_id, depth)
            return {
                "notice": NOTICE,
                "results": [
                    {
                        "relationship": relation.type.value,
                        "source_id": relation.source_id,
                        "target_id": relation.target_id,
                        "memory": memory_preview(memory),
                    }
                    for relation, memory in found
                ],
            }

    @server.tool(annotations=_WRITE)
    def relate_memories(
        source_id: str, target_id: str, relationship: RelationType
    ) -> dict[str, Any]:
        """Record a relationship. It does not change either memory."""
        with _tool_errors():
            if relationship is RelationType.SUPERSEDES:
                raise ConfirmationRequiredError("replacing knowledge is the user's decision")
            open_workspace().review.relate(source_id, target_id, relationship)
            return {"saved": True}

    @server.tool(annotations=_WRITE)
    def save_error_solution(
        error: str,
        root_cause: str,
        solution: str,
        verification_steps: list[str] | None = None,
        failed_solutions: list[str] | None = None,
        related_files: list[str] | None = None,
        source_reference: str = "",
    ) -> dict[str, Any]:
        """Save a solved error so that it is not investigated again."""
        details = {
            "error": error,
            "verification_steps": verification_steps,
            "failed_solutions": failed_solutions,
        }
        with _tool_errors():
            workspace = open_workspace()
            return _saved_view(
                workspace,
                workspace.memories.remember(
                    NewMemory(
                        title=" ".join(error.split())[:MAX_TITLE],
                        content=solution,
                        type=MemoryType.ERROR,
                        reason=root_cause,
                        related_files=related_files or (),
                        source_reference=source_reference,
                        importance=0.7,
                        details={key: value for key, value in details.items() if value},
                    )
                ),
            )
