# Architecture

```mermaid
flowchart TD
  A[Claude Code / Codex / Cursor] -->|MCP stdio| M[presentation.mcp]
  D[Developer] --> C[presentation.cli]
  M --> U[application: services and ports]
  C --> U
  U --> DM[domain: entities and rules]
  I[infrastructure: SQLite, Git, redaction] -.implements.-> U
  B[bootstrap] --> I
  B --> U
```

Dependencies point inwards. `domain` imports only the standard library.
`application` imports `domain` and declares ports as `Protocol`s.
`infrastructure` implements them; `bootstrap` is the only place that wires them.
A test enforces the import direction.

## Project identity

1. Inside Git, identity is the resolved **common** Git directory
   (`git rev-parse --git-common-dir`). All worktrees of one clone therefore share memory.
2. Outside Git, identity is the resolved directory that was initialized.
3. Remotes are not used: they are optional, change, and would merge separate clones.

A registry maps identity to a random project UUID. Reading commands never create
a project: only `devbrain init` does. An uninitialized directory gives an actionable error.

## Storage

```
~/.devbrain/            (0700; override with DEVBRAIN_HOME)
  registry.db           identity -> project id
  projects/<id>/memory.db   (0600)
```

One database per project makes isolation physical: a query cannot reach another
project's rows. Every row still carries `project_id`, checked on read.
SQLite runs in WAL mode with foreign keys on and `BEGIN IMMEDIATE` writes.

## Memory lifecycle

```mermaid
stateDiagram-v2
  [*] --> candidate: agent-generated or inferred
  [*] --> active: user, documentation or source
  candidate --> active: verify
  active --> stale: validation
  stale --> active: re-verify
  active --> superseded
  stale --> superseded
  candidate --> superseded: merge or replace
  candidate --> archived
  active --> archived
  stale --> archived
  superseded --> archived
  archived --> active: verify
  candidate --> deleted
  active --> deleted
  stale --> deleted
  superseded --> deleted
  archived --> deleted
```

Every change writes a full snapshot to `memory_versions` in the same transaction.
Updates need `expected_version`. Changing the content of a verified memory needs
explicit confirmation and removes the verified flag. Permanent deletion needs confirmation.

Tables are described in [Database](database.md).

## Branches

All branches and worktrees share one memory. Each memory keeps the branch it was saved on.
Unverified knowledge from another branch is labelled with its name in every context, except for the
shared branches in `[worker] branches`. A new session gets the latest summary of its own branch first.

## Trust

`source_type` is one of `user_confirmed`, `project_documentation`, `source_derived`,
`agent_generated`, `unverified_assumption`. An MCP client is an agent, so a memory saved
over MCP is never marked verified by the act of saving; verification is a CLI action.
Access counts are not a ranking input.
