# Requirements

DevBrain Project Memory is a local-first, persistent memory for AI coding agents,
shared across sessions and tools through MCP and a CLI.

## User stories and where they land

| ID | Story | Phase |
|---|---|---|
| US-001 | Remember architectural decisions with reasons and alternatives | 1 |
| US-002 | Share memory between Claude Code, Codex and Cursor | 1 (same database), 4 (installers) |
| US-003 | Restore relevant context at session start | 1 (tool), 4 (hooks) |
| US-004 | Remember bugs, root causes and solutions | 1 (type), 3 (dedicated tools) |
| US-005 | Remember rejected solutions | 1 (type), 3 (dedicated tools) |
| US-006 | Detect outdated knowledge | 3 |
| US-007 | Explain project history with sources | 1-2 |
| US-008 | Isolate projects from each other | 1 |

## MVP scope (Phase 1)

- Explicit project initialization; detection from any subdirectory or worktree.
- Memory create, read, update, list, search, verify, archive and delete.
- Version history, provenance, optimistic concurrency, lifecycle rules.
- FTS5 keyword search in English and Ukrainian.
- Token-budgeted project context.
- MCP tools: `save_memory`, `search_memory`, `get_memory`, `list_memories`,
  `update_memory`, `get_project_context`, `save_decision`, `get_decisions`.

Useful with no LLM, no embeddings and no network.

## Non-functional requirements

- Local only by default: no telemetry, no remote requests.
- Verified knowledge is never silently overwritten or removed.
- Secrets are redacted before anything is written.
- Retrieved memory is labelled as untrusted reference data.
- Targets to be measured, not assumed: 10,000 memories per project, warm lexical
  search under 100 ms, warm hybrid search under 500 ms.

## Out of scope

Cloud sync, a web UI, a graph database, HTTP transport, and the other DevBrain modules.
