# Next steps

Phases 0-3 are done except the unchecked items in `TASKS.md`. Continue with Phase 4:

1. Installers for Claude Code and Codex: preview, keep existing settings, roll back.
2. `devbrain hook <event>`: fast, never blocks the agent, prints context for `SessionStart`.
3. Skills: remember, recall, session-summary, memory-review.
4. Cursor: read its documentation first; mark the adapter untested.
5. Try real sessions in Claude Code and Codex.

Known limits: global duplicate and conflict scans cover the 100 most important memories,
while the check on saving covers all; conflict detection is rule-based.
