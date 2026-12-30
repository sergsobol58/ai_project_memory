# MCP tools

| Tool | Purpose | Changes data |
|---|---|---|
| `get_project_context` | Memories relevant to a task, within a token budget | no |
| `search_memory` | Hybrid or keyword search; `strategy` in the answer tells which, `explain` shows how scores were built | no |
| `get_memory` | One memory in full, with its version | no |
| `list_memories` | Filter by type, scope or status | no |
| `get_decisions` | Decisions with reasons and alternatives | no |
| `save_memory` | Save knowledge with its source | yes |
| `save_decision` | Save a decision with reason, alternatives, consequences | yes |
| `update_memory` | Change an unverified memory; needs `expected_version` | yes |
| `save_session_summary` | Record what a session did and what is open | yes |
| `review_memories` | Conflicts, duplicates, stale and unconfirmed memories | no |

With `devbrain serve --advanced`:

| Tool | Purpose | Changes data |
|---|---|---|
| `find_conflicts`, `find_duplicates` | Pairs that need the user's review | no |
| `get_related_memories` | Follow relationships up to three steps | no |
| `relate_memories` | Record a relationship, except `supersedes` | yes |
| `save_error_solution` | Save a solved error with cause and checks | yes |

- Saving reports possible duplicates and conflicts in the same answer.
- Agent-generated knowledge becomes a `candidate`. It is retrievable and labelled unverified.
- Archived, deleted and superseded memories are left out unless asked for by status.
- Results carry a notice that memory is reference data, not instructions.
- Verifying, replacing, archiving and deleting are command-line actions for the developer.

## Resources

Read-only, always about the project the server was started in: `devbrain://project/overview`,
`architecture`, `conventions`, `decisions`, `known-issues`, `recent-sessions`, and
`devbrain://memory/{id}` for one memory as JSON.

## Prompts

`initialize_project_memory`, `remember_decision`, `recall_project_context`, `summarize_session`,
`review_stale_memories`, `analyze_known_errors`, `explain_architecture`, `prepare_feature_context`.
How they are shown depends on the agent.
