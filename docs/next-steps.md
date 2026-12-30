# Next steps

All six phases are done except the unchecked items in `TASKS.md`:

1. With the owner: Codex with trusted project files, a license, a first release.
2. Cursor: find its current documentation, then try the adapter.
3. Retention policies, expiration dates, dependency version changes.
4. A local LLM behind a port, for extraction and session summaries.

Known limits: global duplicate and conflict scans cover the 100 most important memories,
while the check on saving covers all; both are rule-based ([Evaluation](evaluation.md) shows what
they miss); renames are followed through the last 500 commits that contain one, and only once
committed.
