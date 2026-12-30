# Tasks

## Phase 0 - Research and specification
- [x] Inspect repository and toolchain
- [x] Verify MCP SDK, SQLite, sqlite-vec, Claude Code and Codex documentation
- [ ] Verify Cursor documentation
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
- [ ] Configuration file for weights and limits

## Phase 3 - Intelligent memory
- [x] Duplicate and contradiction detection by rules
- [x] Relationships and supersession
- [x] Outdated memory detection from related files
- [x] Rule-based extraction from Markdown and annotations
- [ ] Extraction with a local LLM (optional)
- [ ] Expiration dates; dependency version changes

## Phase 4 - Agent integration
## Phase 5 - Automation
## Phase 6 - Production readiness
