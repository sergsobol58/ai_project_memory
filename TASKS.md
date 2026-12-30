# Tasks

## Phase 0 - Research and specification
- [x] Inspect repository and toolchain
- [x] Verify MCP SDK, SQLite, sqlite-vec, Claude Code and Codex documentation
- [ ] Verify Cursor documentation (its addresses now lead to another product)
- [x] Requirements, architecture, decisions, risks, plan
- [x] Choose a first embedding model from a smoke test

## Phase 1 - Core memory MVP
- [x] Package, linting, typing
- [x] Domain model and lifecycle
- [x] SQLite storage, migrations, versions, FTS5
- [x] Project detection and isolation
- [x] Context builder with token budget
- [x] CLI
- [x] MCP server
- [x] Unit, integration and end-to-end tests

## Phase 2 - Semantic retrieval
- [x] Local embeddings behind an optional extra, explicit download
- [x] Vector search, rank fusion, keyword fallback
- [x] Quality and latency measurements
- [x] Configuration file for weights and limits

## Phase 3 - Intelligent memory
- [x] Duplicate and contradiction detection by rules
- [x] Relationships and supersession
- [x] Outdated memory detection from related files
- [x] Rule-based extraction from Markdown and annotations
- [ ] Extraction with a local LLM (optional)
- [ ] Expiration dates; dependency version changes

## Phase 4 - Agent integration
- [x] Project-level install, preview and undo for Claude Code, Codex and Cursor
- [x] Session-start hook, session summaries, four skills
- [x] Real sessions: Claude Code in full, Codex with the server given on the command line
- [ ] Codex with its project files, after the user trusts the project
- [ ] Cursor: check its documentation and try it

## Phase 5 - Automation
- [x] Persistent job queue with retries, leases and clean shutdown
- [x] Worker: on its own, once for cron, or beside the MCP server
- [x] Incremental scan of changed documents, `.devbrainignore`
- [x] Git-aware file checks: branches and renames
- [x] Optional automatic extraction into candidates
- [ ] Automatic session summaries: need a model that reads transcripts; the skill covers this now

## Phase 6 - Production readiness
- [x] `devbrain eval` with a bundled dataset; quality and speed on 10,000 memories
- [x] Backup and restore, export and import, `reindex`, `stats`, `doctor`, `--verbose`
- [x] MCP resources and prompts
- [x] Security review and hardening
- [ ] CI: checks, tests on Linux and macOS, wheel, dependency audit (written, not enabled yet)
- [x] Guides, examples, CLI reference, release checklist
- [ ] Retention policies
- [ ] A license and a first release: the owner decides
