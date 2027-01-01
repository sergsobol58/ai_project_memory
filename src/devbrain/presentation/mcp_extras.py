"""Read-only MCP resources, and prompts that reuse the text of the skills."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError

from devbrain.bootstrap import Workspace
from devbrain.domain.errors import DevBrainError, NotFoundError
from devbrain.domain.memory import MemoryType
from devbrain.integrations.editing import skill_text
from devbrain.presentation.views import memory_view

_SECTIONS = {
    "architecture": (MemoryType.ARCHITECTURE, MemoryType.CONSTRAINT),
    "conventions": (MemoryType.PREFERENCE, MemoryType.PROCEDURE),
    "decisions": (MemoryType.DECISION, MemoryType.REJECTED_SOLUTION),
    "known-issues": (MemoryType.ERROR,),
    "recent-sessions": (MemoryType.EPISODIC,),
}


@contextmanager
def _resource_errors() -> Iterator[None]:
    try:
        yield
    except NotFoundError as error:
        raise ResourceNotFoundError(str(error)) from error
    except DevBrainError as error:
        raise ResourceError(str(error)) from error


def add_resources(server: MCPServer[Any], open_workspace: Callable[[], Workspace]) -> None:
    @server.resource("devbrain://project/overview", mime_type="text/markdown")
    def overview() -> str:
        """Reviewed knowledge and the latest sessions of this project."""
        with _resource_errors():
            return open_workspace().context.overview().markdown

    def add_section(name: str, types: tuple[MemoryType, ...]) -> None:
        def section() -> str:
            with _resource_errors():
                return open_workspace().context.about(types).markdown

        description = f"What project memory holds about {name.replace('-', ' ')}."
        server.resource(
            f"devbrain://project/{name}",
            name=name,
            description=description,
            mime_type="text/markdown",
        )(section)

    for name, types in _SECTIONS.items():
        add_section(name, types)

    @server.resource("devbrain://memory/{memory_id}", mime_type="application/json")
    def memory(memory_id: str) -> dict[str, Any]:
        """One memory in full."""
        with _resource_errors():
            return memory_view(open_workspace().memories.get(memory_id))


def add_prompts(server: MCPServer[Any]) -> None:
    @server.prompt()
    def initialize_project_memory() -> str:
        """Fill an empty project memory from the repository."""
        return (
            "Read this project's README, agent instructions, architecture documents and build "
            "files. Propose at most ten durable facts for project memory: purpose, architecture, "
            "constraints, conventions, build and test commands. Show the list and wait for my "
            "choice. Save what I accept with the devbrain tools, with source "
            "`project_documentation` or `source_derived` and the file as source_reference."
        )

    @server.prompt()
    def remember_decision(decision: str) -> str:
        """Save a decision with its reasons."""
        return f"{skill_text('remember')}\n\nThe decision: {decision}"

    @server.prompt()
    def recall_project_context(topic: str) -> str:
        """Find what is known about a topic."""
        return f"{skill_text('recall')}\n\nThe topic: {topic}"

    @server.prompt()
    def summarize_session() -> str:
        """Save a summary of this session."""
        return skill_text("session-summary")

    @server.prompt()
    def review_stale_memories() -> str:
        """Check memory for conflicts, duplicates and outdated knowledge."""
        return skill_text("memory-review")

    @server.prompt()
    def analyze_known_errors(error: str) -> str:
        """Look for earlier cases of an error before investigating it."""
        return (
            "Search project memory with search_memory, memory_types=['error'], for the error "
            "below. Report earlier causes, solutions that worked and ones that failed, with "
            "memory IDs. Check that a match really fits before relying on it.\n\n"
            f"The error: {error}"
        )

    @server.prompt()
    def explain_architecture() -> str:
        """Explain the architecture and why it is this way."""
        return (
            "Explain this project's architecture from project memory: read "
            "devbrain://project/architecture and devbrain://project/decisions, or use "
            "list_memories and get_decisions. Give the reasons and rejected alternatives with "
            "memory IDs, and mark what is unverified or stale."
        )

    @server.prompt()
    def prepare_feature_context(feature: str) -> str:
        """Collect constraints and history before starting a feature."""
        return (
            "Call get_project_context for the feature below, with files and symbols if you know "
            "them. List the constraints, earlier decisions, rejected approaches and known errors "
            f"that matter, then ask about anything unclear before coding.\n\nThe feature: {feature}"
        )
