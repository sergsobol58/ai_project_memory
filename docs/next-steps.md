# Next steps

Phases 0-4 are done except the unchecked items in `TASKS.md`.

1. Finish Phase 4: Codex with trusted project files, then Cursor.
2. Phase 5: SQLite job queue and worker, incremental indexing, scheduled file checks.
3. Phase 6: `devbrain eval`, backup and restore, export and import, CI, security review.

Known limits: global duplicate and conflict scans cover the 100 most important memories,
while the check on saving covers all; conflict detection is rule-based.
