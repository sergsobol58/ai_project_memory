"""Memories as plain data for JSON and MCP, and as text for the terminal."""

from typing import Any

from devbrain.application.context import ProjectContext
from devbrain.application.memories import SearchHit
from devbrain.application.review import Pair
from devbrain.domain.memory import Memory

_PREVIEW = 240


def memory_view(memory: Memory) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": memory.id,
        "type": memory.type.value,
        "title": memory.title,
        "content": memory.content,
        "status": memory.status.value,
        "verified": memory.verified,
        "source_type": memory.source_type.value,
        "version": memory.version,
        "importance": memory.importance,
        "created_at": memory.created_at.isoformat(),
        "updated_at": memory.updated_at.isoformat(),
    }
    optional = {
        "reason": memory.reason,
        "scope": memory.scope,
        "tags": list(memory.tags),
        "related_files": list(memory.related_files),
        "related_symbols": list(memory.related_symbols),
        "source_reference": memory.source_reference,
        "details": dict(memory.details),
        "branch": memory.branch,
        "expires_at": memory.expires_at and memory.expires_at.isoformat(),
        "stale_reason": memory.stale_reason,
        "last_validated_at": memory.last_validated_at and memory.last_validated_at.isoformat(),
    }
    return view | {key: value for key, value in optional.items() if value}


def memory_preview(memory: Memory) -> dict[str, Any]:
    """A short form for lists, to save an agent's tokens."""
    content = memory.content
    preview: dict[str, Any] = {
        "id": memory.id,
        "type": memory.type.value,
        "title": memory.title,
        "content": content if len(content) <= _PREVIEW else content[:_PREVIEW].rstrip() + "...",
        "status": memory.status.value,
        "verified": memory.verified,
        "source_type": memory.source_type.value,
    }
    if memory.stale_reason:
        preview["stale_reason"] = memory.stale_reason
    if memory.source_reference:
        preview["source_reference"] = memory.source_reference
    return preview


def hit_view(hit: SearchHit, *, explain: bool = False) -> dict[str, Any]:
    view = memory_preview(hit.memory) | {"score": round(hit.score, 4)}
    if hit.related_to:
        view["related_to"] = hit.related_to
    if explain:
        view["score_parts"] = {name: round(value, 4) for name, value in hit.parts.items()}
    return view


def pair_view(pair: Pair) -> dict[str, Any]:
    return {
        "reason": pair.reason,
        "first": memory_preview(pair.first),
        "second": memory_preview(pair.second),
    }


def context_view(context: ProjectContext) -> dict[str, Any]:
    return {
        "markdown": context.markdown,
        "tokens": context.tokens,
        "tokens_are_exact": context.tokens_are_exact,
        "token_budget": context.token_budget,
        "memory_ids": list(context.memory_ids),
        "omitted": context.omitted,
    }


def memory_text(memory: Memory) -> str:
    """For reading in a terminal. Only DevBrain's own lines have the smallest indent."""
    trust = "verified" if memory.verified else "unverified"
    lines = [
        _indented(memory.title),
        f"  {memory.type} | {memory.status} | {trust} | {memory.source_type} | v{memory.version}",
        f"  {_indented(memory.content)}",
    ]
    if memory.stale_reason:
        lines.append(f"  Possibly outdated: {_indented(memory.stale_reason)}")
    if memory.reason:
        lines.append(f"  Reason: {_indented(memory.reason)}")
    for key, value in memory.details.items():
        text = "; ".join(value) if isinstance(value, list) else str(value)
        lines.append(f"  {_indented(key)}: {_indented(text)}")
    if memory.related_files:
        lines.append(f"  Files: {_indented(', '.join(memory.related_files))}")
    if memory.source_reference:
        lines.append(f"  Source: {_indented(memory.source_reference)}")
    if memory.branch:
        lines.append(f"  Branch: {memory.branch}")
    if memory.expires_at:
        lines.append(f"  Expires: {memory.expires_at.astimezone():%Y-%m-%d}")
    lines.append(f"  ID: {memory.id}")
    return "\n".join(lines)


def _indented(text: str) -> str:
    """Further lines go deeper, so that no memory can imitate a line such as its own status."""
    return "\n      ".join(text.splitlines())
