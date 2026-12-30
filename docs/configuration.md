# Configuration

Settings are optional. They are read from `~/.devbrain/config.toml` and then from
`.devbrain/config.toml` in the project, which wins setting by setting. DevBrain never creates
these files. `devbrain config` shows what is in effect; mistakes are reported, not ignored.

```toml
[retrieval]
relevance = 0.7             # weights of the final score, each from 0 to 1
trust = 0.15
importance = 0.1
recency = 0.05
min_similarity = 0.3        # semantic results below this are dropped
session_start_tokens = 1500 # budget of the session-start hook

[memory]
auto_extract = false        # let the worker save candidates from documents
documents = ["README.md", "CLAUDE.md", "AGENTS.md", "docs/**/*.md"]

[worker]
enabled = false             # run the worker inside `devbrain serve`
interval_minutes = 30
branches = ["main", "master", "develop"]
```

`DEVBRAIN_HOME` or `--home` moves all data and the global settings file.

## Background work

| Job | What it does | Runs when |
|---|---|---|
| `check_files` | Marks memories stale when related files disappear or change | on a listed branch |
| `scan_documents` | Saves candidates from changed documents | `auto_extract`, on a listed branch |
| `embed` | Computes missing vectors | the embedding model is installed |

Three ways to run it: `enabled = true` with any connected agent, `devbrain worker` in a
terminal, or `devbrain worker --once` from cron. Several can run at once; each job is done by
one of them. A failed job is retried after 1, 2, 4 and 8 minutes, then at the next interval.
`devbrain jobs` shows the results.

## Which documents are read

Files that match `documents`, except those ignored by Git, listed in `.devbrainignore`, or
named like credentials (`.env*`, `*.pem`, `*.key` and similar). Patterns are globs relative to
the project; `.devbrainignore` holds one per line, `#` starts a comment.

An edited section updates its candidate. Once you verified, archived or deleted a memory, a scan
does not change it: new text becomes a new candidate.
