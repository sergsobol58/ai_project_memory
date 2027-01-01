# Technical decisions

Facts below were checked on 2026-12-30 on macOS 26 (Intel x86_64), Python 3.12.13.

| # | Decision | Reason | Rejected |
|---|---|---|---|
| 1 | Official `mcp` SDK 2.x, `MCPServer` | v2 removed `mcp.server.fastmcp`; `MCPServer` is its successor | Separate `fastmcp` package: extra dependency |
| 2 | Standard-library `sqlite3` | Core features are FTS5 and vector virtual tables, which an ORM does not model; faster CLI start | SQLAlchemy |
| 3 | Numbered SQL migrations with `PRAGMA user_version` | Transactional, no dependency, ships in the wheel | Alembic: built around SQLAlchemy |
| 4 | One database per project | Isolation by construction; simple backup and deletion | One shared database |
| 5 | FTS5 `unicode61` plus prefix queries | Handles Cyrillic; prefixes soften Ukrainian inflection, for which FTS5 has no stemmer | `porter`: English only |
| 6 | `sqlite-vec` for Phase 2 | 0.1.9 has Intel and ARM macOS wheels and loads here | Separate vector database |
| 7 | Embeddings are an optional extra | Core must work without them | Mandatory model download |
| 8 | `paraphrase-multilingual-MiniLM-L12-v2` through `fastembed` as the first model for Phase 2 | See the measurement below | `potion-multilingual-128M`: similar ranking, three times the memory |
| 9 | Integrations edit project files only and keep a record for undoing | Global settings affect every project | `claude mcp add --scope user` |
| 10 | Only a session-start hook | It is the one event where context helps without a model or reading transcripts | Hooks on every prompt or tool: cost tokens and time |
| 11 | Job queue in the project database, one open job per kind, 15-minute leases | Survives crashes; several agents can run workers without doing work twice | Message broker, system service |
| 12 | The worker runs one job at a time | Jobs compete for one database and one CPU | A concurrency setting |
| 13 | File checks and document scans run only on listed branches | An unfinished branch would mark shared knowledge as outdated | Checking every checkout |
| 14 | Backups are SQLite files; exports are JSON or Markdown | A backup keeps history and is exact; an export is readable and moves between projects | One format for both |
| 15 | An import is untrusted by default | A file cannot vouch for its own content | Keeping its verified flags |
| 16 | `devbrain eval` ships in the package | Anyone can repeat the measurements after installing | Scripts in the repository |
| 17 | CI actions are pinned to commits, and nothing is published from CI | A moved tag cannot change what runs | Version tags |
| 18 | Synchronous core | SQLite calls are short and local; async would add no concurrency | `aiosqlite` |
| 19 | 15 of 28 planned MCP tools are not separate, and agents cannot verify, archive or delete | Descriptions cost tokens in every session; see [MCP tools](mcp-tools.md) | One tool per question |
| 20 | Dependencies are matched by name in the text, direct ones only, breaking versions only | Works without asking anybody to list them; few false alarms | A field that people forget to fill |
| 21 | Retention rules only in the user's own settings file | They erase data; a cloned repository must not decide that | Per project |
| 22 | Unverified knowledge is labelled with its branch, not hidden | Hiding would lose finished work after a merge | Separate memory per branch |
| 23 | `review` confirms the version that was shown, and indents the text of a memory below its status | An agent may change a memory while it is read, or write text that looks like a status line | Trust the current content |
| 24 | Shortened IDs only on the command line, and not for `delete --permanent --yes` | Agents always have the full ID; a typing mistake must not erase another memory unseen | Accept them everywhere |

## Platform findings

- `onnxruntime` ships no Intel macOS wheel after 1.23.2; the resolver selects 1.23.2 here.
- `torch` ships no Intel macOS wheel after 2.2.2, so `sentence-transformers` is ruled out.

## Embedding smoke test

Ten queries (six Ukrainian, four English) against six English documents, Intel i9-9880H,
offline from cache. This is far too small to rank models; it only shows both are usable.
Phase 2 repeats it on a real dataset.

| Model | Dimensions | Top-1 | MRR | Median query | Load | Peak memory |
|---|---|---|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 (ONNX) | 384 | 9/10 | 0.950 | 7.6 ms | 2.6 s | 745 MB |
| potion-multilingual-128M (static) | 256 | 9/10 | 0.933 | 0.1 ms | 10.5 s | 2387 MB |

## Agent integration findings

- Claude Code and Codex both have `SessionStart`, `UserPromptSubmit`, `Stop`,
  `PreCompact` and `SessionEnd` hooks, and accept plain stdout as context for the first two.
- Skills live in `.claude/skills` (Claude Code) and `.agents/skills` (Codex).
- Cursor is not installed on this machine, and its documentation addresses now redirect to pages
  about Grok Build. The Cursor adapter follows the long-standing file format and is untested.
- Claude Code runs project hooks and servers only in a trusted folder; `claude -p` counts as trusted.
- Codex refuses trust given for a single run. `codex exec --trust` stores it globally, so DevBrain
  leaves that step to the user.
