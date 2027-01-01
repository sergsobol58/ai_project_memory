# Implementation plan

Each phase ends with passing tests, Ruff and mypy, and an updated `TASKS.md`.

1. **Core memory.** Domain, SQLite, migrations, FTS5, CLI, MCP server.
2. **Semantic retrieval.** Model choice, `sqlite-vec`, rank fusion, benchmarks.
3. **Intelligent memory.** Extraction, duplicates, conflicts, relationships, staleness.
4. **Agent integration.** Claude Code, Codex, Cursor installers with preview and rollback; skills; hooks.
5. **Automation.** SQLite job queue, incremental indexing, scheduled validation.
6. **Production readiness.** Evaluation, security review, backup, import/export, CI, guides.
