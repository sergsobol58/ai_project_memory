"""Finds memory candidates in documents, comments and commits by fixed rules, without a model."""

import re

from devbrain.application.memories import NewMemory
from devbrain.application.ports import Commit
from devbrain.domain.memory import MAX_TEXT, MAX_TITLE, MemoryType, SourceType

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_NOTE = re.compile(r"@devbrain\s+(\w+)\s*:\s*(.+?)\s*(?:\*/|-->)?\s*$")

# A few words at least, so that "Decision: yes" does not count.
_TRAILER = re.compile(
    r"^(decision|constraint|rejected|architecture|convention|"
    r"рішення|обмеження|відхилено|архітектура)\s*:\s+(\S.{9,}?)\s*$",
    re.IGNORECASE,
)

_SECTION_TYPES = (
    (re.compile(r"rejected|відхилен", re.I), MemoryType.REJECTED_SOLUTION),
    (re.compile(r"constraint|requirement|обмежен|вимог", re.I), MemoryType.CONSTRAINT),
    (re.compile(r"decision|рішен", re.I), MemoryType.DECISION),
    (re.compile(r"architecture|архітектур", re.I), MemoryType.ARCHITECTURE),
    (re.compile(r"known issue|troubleshoot|відомі проблеми", re.I), MemoryType.ERROR),
    (re.compile(r"convention|code style|naming|стиль код", re.I), MemoryType.PREFERENCE),
    (
        re.compile(r"^(?:build|test|install|setup|release|deploy|running)", re.I),
        MemoryType.PROCEDURE,
    ),
)


def extract(text: str, reference: str) -> list[NewMemory]:
    """Every result is a candidate: a person decides whether it is worth keeping."""
    found = [_candidate(note, note, kind, reference) for kind, note in _notes(text)]
    sections = _sections(text)
    by_name = {name.lower(): body for name, body in sections if body}
    if "decision" in by_name and "context" in by_name:
        title = sections[0][0]
        details = {"context": by_name["context"], "consequences": by_name.get("consequences", "")}
        found.append(
            _candidate(
                title,
                by_name["decision"],
                MemoryType.DECISION,
                reference,
                {key: value for key, value in details.items() if value},
            )
        )
        return found
    for name, body in sections:
        kind = next((kind for pattern, kind in _SECTION_TYPES if pattern.search(name)), None)
        if kind and body:
            found.append(_candidate(name, body, kind, reference))
    return found


def extract_commit(commit: Commit) -> list[NewMemory]:
    """Notes and lines such as `Decision: use actors`. Ordinary messages hold no knowledge."""
    subject, _, body = commit.message.partition("\n")
    found = _notes(commit.message)
    for line in body.splitlines():
        if match := _TRAILER.match(line):
            kind = next(kind for pattern, kind in _SECTION_TYPES if pattern.search(match[1]))
            found.append((kind, match[2]))
    return [
        NewMemory(
            title=text[:MAX_TITLE],
            content=text[:MAX_TEXT],
            type=kind,
            source_type=SourceType.SOURCE_DERIVED,
            source_reference=f"commit:{commit.id[:12]}",
            details={"commit": subject[:MAX_TITLE]},
            candidate=True,
        )
        for kind, text in found
    ]


def _notes(text: str) -> list[tuple[MemoryType, str]]:
    return [
        (MemoryType(match[1].lower()), match[2])
        for line in text.splitlines()
        if (match := _NOTE.search(line)) and match[1].lower() in set(MemoryType)
    ]


def _candidate(
    title: str,
    content: str,
    kind: MemoryType,
    reference: str,
    details: dict[str, str] | None = None,
) -> NewMemory:
    return NewMemory(
        title=title[:MAX_TITLE],
        content=content[:MAX_TEXT],
        type=kind,
        source_type=SourceType.PROJECT_DOCUMENTATION,
        source_reference=reference,
        related_files=(reference,),
        details=details or {},
        candidate=True,
    )


def _sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        if heading:
            sections.append((heading[2], []))
        elif sections:
            sections[-1][1].append(line)
    return [(name, "\n".join(lines).strip()) for name, lines in sections]
