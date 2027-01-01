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
commits = true              # a scan also reads notes in commit messages

[worker]
enabled = false             # run the worker inside `devbrain serve`
interval_minutes = 30
branches = ["main", "master", "develop"]

[retention]                 # only in ~/.devbrain/config.toml; 0 keeps things forever
deleted_days = 0            # erase deleted memories with their history after this many days
candidate_days = 0          # archive candidates nobody reviewed
session_days = 0            # archive unverified session summaries
backups = 0                 # keep only this many of the newest backups
```

`[retention]` erases data, so it is refused in a project's file, which may come with a cloned
repository. `devbrain cleanup` shows what the rules would do and asks; the worker applies them
without asking.

`DEVBRAIN_HOME` or `--home` moves all data and the global settings file.

## Background work

| Job | What it does | Runs when |
|---|---|---|
| `check_files` | Marks memories stale: see below | on a listed branch |
| `scan_documents` | Saves candidates from changed documents and new commits | `auto_extract`, on a listed branch |
| `clean_up` | Applies `[retention]` | a rule is set |
| `embed` | Computes missing vectors | the embedding model is installed |

Three ways to run it: `enabled = true` with any connected agent, `devbrain worker` in a
terminal, or `devbrain worker --once` from cron. Several can run at once; each job is done by
one of them. A failed job is retried after 1, 2, 4 and 8 minutes, then at the next interval.
`devbrain jobs` shows the results.

## When a memory becomes stale

- A related file is gone, or changed while a named symbol disappeared or none was named. Renamed
  files are followed. Knowledge from a document stays if its text is still there.
- A dependency it mentions was removed, or got a new major version (a new minor one below 1.0).
  Direct dependencies are read from `uv.lock`, `Cargo.lock`, `package-lock.json` (version 2 or
  later), `Package.resolved` and `Podfile.lock`.
- Its date has passed: `devbrain remember "..." --expires 2027-03-01`. Expired candidates are archived.
- You verified something that contradicts it, and it was not verified itself.

The reason is kept with the memory. You see it in `devbrain stale`, `show` and `review`, and agents
see it in every context. `devbrain verify <id>` makes the memory current again and clears it. A name such as `click` may also be an ordinary word,
so a warning can be a false alarm; nothing is lost by it.

## Which commits are read

Ordinary messages are ignored. Lines such as `Decision: use actors for the token store` count, also
with `Constraint`, `Rejected`, `Architecture`, `Convention`, their Ukrainian names, and
`@devbrain <type>: ...` notes. They become candidates. Each commit is read once.

## Which documents are read

Files that match `documents`, except those ignored by Git, listed in `.devbrainignore`, or
named like credentials (`.env*`, `*.pem`, `*.key` and similar). Patterns are globs relative to
the project; `.devbrainignore` holds one per line, `#` starts a comment.

An edited section updates its candidate. Once you verified, archived or deleted a memory, a scan
does not change it: new text becomes a new candidate.
