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
devbrain context "Implement deferred deep links" --budget 2000
```

`init` writes nothing into your repository. Data lives in `~/.devbrain`
(`DEVBRAIN_HOME` changes that).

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

## Connect an agent

```bash
devbrain integrations install claude    # or codex, cursor
```

This shows the changes, asks, and edits files of this project only; `uninstall` undoes it.
Claude Code was tried in real sessions, Codex partly, Cursor not at all:
see [Integrations](docs/integrations.md).

## Commands

| Command | Purpose |
|---|---|
| `init`, `status` | Create or inspect the project's memory |
| `remember`, `update`, `verify` | Save, change, confirm |
| `search`, `recall`, `list`, `show` | Find and read; `show --history` lists versions |
| `context` | What an agent would receive for a task |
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
