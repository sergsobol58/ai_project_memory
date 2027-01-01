# Changelog

## Unreleased

- Core project memory: versioned SQLite storage, keyword search, context builder, CLI and MCP server.
- Optional local semantic and hybrid search.
- Duplicate, conflict and outdated-knowledge review, relationships, rule-based extraction.
- Project-level integrations for Claude Code, Codex and Cursor (untested), a session-start hook,
  session summaries and skills.
- Settings files, a background worker, incremental document scans, and file checks that follow
  renames and respect branches.
- Backup, restore, export, import, `doctor`, `stats`, `reindex` and `eval`; MCP resources and prompts.
- Search follows links between memories; duplicates can be merged; memories keep their branch.
- Knowledge becomes stale on expiry, breaking dependency versions and contradicting verified knowledge.
- Notes in commit messages, and retention rules.
- `devbrain review` goes through unconfirmed memories one by one.
- Several agents may create a new memory at the same moment; before, one could fail with
  `database is locked`.
- The reason why a memory became stale is kept; commands accept the first characters of an ID.
- Equal statements with different numbers are now conflicts, not duplicates.
- Hardening against hidden text, foreign exports, and Git settings of cloned repositories.
