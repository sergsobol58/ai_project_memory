# DevBrain Project Memory

Persistent project memory for AI coding agents. Decisions, constraints, known errors and
rejected solutions stay on your machine and are shared by every MCP-compatible agent.

No cloud, no LLM and no network are needed. **Status:** usable, not released yet. What is open is in
[TASKS.md](TASKS.md).

## Quick start (five minutes)

Needs [uv](https://docs.astral.sh/uv/) and Git.

```bash
uv tool install /path/to/this/repository
cd ~/code/my-app
devbrain init
devbrain remember "Use FlowStacks for navigation" --type decision \
  --reason "The app already uses coordinators" --file AppCoordinator.swift
devbrain recall "навігація navigation"
devbrain context "Add a screen to the navigation" --budget 2000
```

The search finds the English memory by its English word; for real search across languages see
[below](#semantic-search-optional). `init` writes nothing into your repository. Data lives in `~/.devbrain`
(`DEVBRAIN_HOME` changes that).

## Connect an agent

```bash
devbrain init                           # once per project
devbrain integrations install claude    # or codex, cursor
```

This shows the changes, asks, and edits files of this project only; `uninstall` undoes it. For
Claude Code it adds the MCP server (`.mcp.json`), the hook (`.claude/settings.json`) and four
skills: `/remember`, `/recall`, `/session-summary`, `/memory-review`.

Then open a new session in the project and approve the server; `/mcp` shows whether it is connected.
To stop Claude Code from asking about each tool, add this to `.claude/settings.local.json`:

```json
{ "permissions": { "allow": ["mcp__devbrain__*"] } }
```

That is a small risk: over MCP an agent can read, add, and change unverified memories, but not
verify, archive or delete any.

Claude Code was tried in real sessions, Codex partly, Cursor not at all:
see [Integrations](docs/integrations.md).

## How it works

Agents work with the memory through MCP. You use the `devbrain` command to look at it, correct it
and confirm what matters. Both use the same local database.

```mermaid
flowchart LR
  you([You]) -->|devbrain command| memory[(Memory in ~/.devbrain)]
  agent([Agent]) -->|MCP tools: search, save| memory
  memory -->|hook: context when a session starts| agent
```

A typical session in Claude Code:

1. The session starts. A hook gives the agent the important decisions and constraints and the
   latest session summaries, about 1500 tokens at most.
2. You describe a task. The agent is told to call `get_project_context` first, and to look for
   earlier decisions and rejected solutions before it proposes a library or an architecture.
3. Something worth keeping is decided. The agent saves it with `save_decision`, or you say
   "remember that ...". The answer names similar and contradicting memories.
4. You ask for a session summary at the end, so that the next session can continue.

The agent decides when to call a tool, so it can forget to. Saying "check the project memory" or
"remember this" always helps. Conversations are never recorded.

### Do I have to approve every decision?

**No.** What an agent saves can be found at once, by every connected agent. It is labelled
unverified until you confirm it.

| Saved by | Status | Found by search and for a task | Given at session start |
|---|---|---|---|
| You, with `devbrain remember` | active, verified | yes | yes |
| An agent: you said it, or it read it in code or documents | active, unverified | yes | yes |
| An agent: its own conclusion or a guess | candidate, unverified | yes, ranked lower | no |
| `devbrain scan`, from documents and commits | candidate, unverified | yes | no |

General facts (type `semantic`, the default of `remember`) are found by search but not given at
session start; use `--type decision` or `--type constraint` for what every session must know.
The two latest session summaries are given even though they are unverified.

Confirm what matters with `devbrain review`, or one memory with `devbrain verify <id>`. Then it:

- is given at session start and ranks higher
- can no longer be changed by agents over MCP
- makes unverified active memories that contradict it stale

### Three different confirmations

| Who asks | When | How to answer |
|---|---|---|
| Claude Code: "use this MCP server?" | Once per project | Approve `devbrain` |
| Claude Code: "allow this tool?" | When the agent calls a tool that is not allowed yet | Allow it for good; see [below](#connect-an-agent) |
| DevBrain | Never during a session. The command line asks before it changes verified memories or erases anything | `y`, or `--yes` |

### What happens by itself

| | By itself | Only when you ask |
|---|---|---|
| Context at session start | yes, after `integrations install` | |
| Searching and saving during work | the agent decides | "check the memory", "remember this" |
| Similar and contradicting memories | reported on every save | `devbrain conflicts`, `devbrain duplicates` |
| Settling a contradiction, merging | never | `supersede`, `merge`, `archive` |
| Session summary | no | ask for it, or `/session-summary` in Claude Code |
| Finding outdated memories | only with the worker | `devbrain stale --check` |
| Reading documents and commits | only with the worker and `auto_extract` | `devbrain scan` |
| Erasing old memories | never, unless you set `[retention]` | `devbrain cleanup` |

The worker is off by default. To let it run while an agent is connected, put this into
`~/.devbrain/config.toml`, or into `.devbrain/config.toml` of one project:

```toml
[worker]
enabled = true        # check for outdated memories every 30 minutes

[memory]
auto_extract = true   # also save candidates from documents and commits
```

It checks files and reads documents only on `main`, `master` or `develop`, so that an experiment on
another branch does not make good knowledge look outdated.

### What you do now and then

```bash
devbrain stale --check   # find what the code has outgrown
devbrain review          # decide on everything unconfirmed, one by one
devbrain conflicts       # confirmed statements that contradict each other
```

`review` shows each memory with its source and what it contradicts, and asks:

```text
[1/3] Cache session tokens in memory
  decision | candidate | unverified | agent_generated | v1
  Cache session tokens in memory
  Reason: The keychain is slow
  ID: 7f57c105-e032-45b7-a674-1e86291866f4
[v]erify, [a]rchive, [s]kip, [q]uit:
```

Outdated memories come first, then unverified ones that agents get at session start, then their
own conclusions. Enter skips. Each answer is saved at once, so you can stop at any time. If an agent
changes a memory while you read it, nothing is confirmed and you see the new text.

An outdated memory says why, for example `Possibly outdated: file is gone: Session.swift`.
Every command accepts the first characters of an ID, at least four: `devbrain show 7f57`.

In Claude Code, `/memory-review` checks the same memories against the code and suggests what to do.
If you never do any of this, the memory still works, but agents see more unconfirmed statements.

## Semantic search (optional)

Finds knowledge by meaning and across English and Ukrainian. The model runs locally on the
CPU; about 240 MB is downloaded once, and only by this command.

```bash
uv tool install "/path/to/this/repository[embeddings]"
devbrain index --download
devbrain search "переходи між екранами" --strategy hybrid
```

On Intel Macs this needs Python 3.12 or 3.13 (add `--python 3.12` to the install command).
The MCP server then uses hybrid search by itself; `devbrain search` stays on keywords by default.

## Commands

| Command | Purpose |
|---|---|
| `init`, `status` | Create or inspect the project's memory |
| `remember`, `update`, `verify` | Save, change, confirm |
| `search`, `recall`, `list`, `show` | Find and read; `show --history` lists versions |
| `context` | What an agent would receive for a task |
| `review` | Decide on unconfirmed memories one by one |
| `conflicts`, `duplicates`, `stale --check` | Find knowledge that needs review |
| `supersede`, `merge`, `link` | Replace a memory, fold in a duplicate, or relate two |
| `extract` | Preview or save candidates from documents and commits |
| `scan` | Save candidates from changed documents and new commits |
| `worker`, `jobs` | Background upkeep, off by default; `--once` suits cron |
| `config` | Show the settings in effect |
| `index`, `reindex` | Prepare semantic search; rebuild the indexes |
| `backup`, `restore` | Copy or replace everything, with history |
| `export`, `import` | Move memories as JSON, or read them as Markdown |
| `cleanup` | Apply your retention rules; none are set by default |
| `doctor`, `stats`, `eval` | Check the installation, count, measure |
| `archive`, `delete` | Hide; `delete --permanent` erases |
| `integrations`, `hook` | Connect agents; `hook` is what they call |
| `serve` | MCP server over stdio; `--advanced` adds review tools |

All options: [CLI reference](docs/cli.md).
Options before the command: `--json`, `--quiet`, `--verbose`, `--non-interactive`, `--project-dir`,
`--home`.
Exit codes: 1 error, 2 usage, 3 not initialized, 4 not found, 5 version conflict,
6 confirmation needed.

## Good to know

- Agents cannot verify memories or change verified ones over MCP. An agent that can run
  shell commands can still run `devbrain`, so restrict that in the agent's permissions if needed.
- An agent could wrongly claim that you said something. Such a memory is active, but stays
  labelled unverified until you confirm it.
- Known credential formats are removed before saving. No pattern list catches every secret.
- Without the optional model, search does not match synonyms or cross languages.
- Conflict detection sees explicit wording such as "use X" against "avoid X", and equal statements
  with different numbers. It misses the rest: see [Evaluation](docs/evaluation.md).
- `stale --check` compares with the current checkout, so run it on your main branch.
  The background worker does that by itself.
- Token counts are deliberately high estimates.

[Architecture](docs/architecture.md) · [Decisions](docs/technical-decisions.md) ·
[MCP tools](docs/mcp-tools.md) · [Retrieval](docs/retrieval-strategy.md) ·
[Integrations](docs/integrations.md) · [Configuration](docs/configuration.md) ·
[CLI](docs/cli.md) · [Database](docs/database.md) · [Security](docs/security.md) ·
[Evaluation](docs/evaluation.md) · [Examples](docs/examples.md) ·
[Troubleshooting](docs/troubleshooting.md) · [Risks](docs/risks.md) · [Contributing](CONTRIBUTING.md)

MIT, see [LICENSE](LICENSE).
