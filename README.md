# DevBrain Project Memory

Persistent project memory for AI coding agents. Decisions, constraints, known errors and
rejected solutions stay on your machine and are shared by every MCP-compatible agent.

No cloud, no LLM and no network are needed. **Status:** core memory, semantic
search and review work. Agent installers, hooks, background jobs, backup and import/export
are not implemented yet; see [TASKS.md](TASKS.md).

## Quick start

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
claude mcp add devbrain -- devbrain serve
codex mcp add devbrain -- devbrain serve
```

The server serves the project of the directory it is started in. If an agent starts it
elsewhere, use `devbrain -C /path/to/project serve`. These commands follow the options
of the installed CLIs, but a full session inside each agent has not been tested yet.

## Commands

| Command | Purpose |
|---|---|
| `init`, `status` | Create or inspect the project's memory |
| `remember`, `update`, `verify` | Save, change, confirm |
| `search`, `recall`, `list`, `show` | Find and read; `show --history` lists versions |
| `context` | What an agent would receive for a task |
| `conflicts`, `duplicates`, `stale --check` | Find knowledge that needs review |
| `supersede`, `link` | Replace a memory, or relate two |
| `extract` | Preview or save candidates from documents |
| `index` | Prepare semantic search |
| `archive`, `delete` | Hide; `delete --permanent` erases |
| `serve` | MCP server over stdio; `--advanced` adds review tools |

Options before the command: `--json`, `--quiet`, `--non-interactive`, `--project-dir`.
Exit codes: 1 error, 2 usage, 3 not initialized, 4 not found, 5 version conflict,
6 confirmation needed.

## Good to know

- Agents cannot verify memories or change verified ones over MCP. An agent that can run
  shell commands can still run `devbrain`, so restrict that in the agent's permissions if needed.
- Known credential formats are removed before saving. No pattern list catches every secret.
- Without the optional model, search does not match synonyms or cross languages.
- Conflict detection only sees explicit wording such as "use X" against "avoid X".
- `stale --check` compares with the current checkout, so run it on your main branch.
- Token counts are deliberately high estimates.

[Architecture](docs/architecture.md) · [Decisions](docs/technical-decisions.md) ·
[MCP tools](docs/mcp-tools.md) · [Retrieval](docs/retrieval-strategy.md) · [Risks](docs/risks.md)
