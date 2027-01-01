# Agent integrations

`devbrain integrations install <agent>` connects an agent to one project. It edits files inside
the project only; global settings of the agent are never touched.

| Agent | Files | State |
|---|---|---|
| `claude` | `.mcp.json`, `.claude/settings.json` (session hook), `.claude/skills/` | Tried in real sessions |
| `codex` | `.codex/config.toml`, `.codex/hooks.json`, `.agents/skills/` | Server and memory tools tried; project files not yet |
| `cursor` | `.cursor/mcp.json`, `.cursor/rules/devbrain.mdc` | **Untested** |

```bash
devbrain init
devbrain integrations install claude --dry-run   # show the changes
devbrain integrations install claude             # show, ask, apply
devbrain integrations list
devbrain integrations uninstall claude
```

- Entries of other tools are kept. If a file cannot be edited safely, nothing is written.
- `uninstall` restores the original file exactly if nobody edited it since, and otherwise removes
  only the DevBrain parts. The memory is kept.
- `--no-skills` leaves the skills out. A skill of the same name that is not from DevBrain is
  never replaced.
- Settings hold the plain name `devbrain` when it is on PATH. Otherwise they hold an absolute
  path, which will not work on another computer.

## After installing

- **Claude Code** asks to trust the folder and to approve the `devbrain` server. Check `/mcp`.
- **Codex** ignores project settings until the project is trusted, and skips the hook until it is
  reviewed in `/hooks`. Codex keeps both decisions in its own global settings.
- **Cursor**: check that the server is listed and enabled.

## What happens in a session

- When a session starts, resumes or was compacted, the hook adds up to about 1500 tokens of
  context: active knowledge and the two latest session summaries. Unreviewed candidates are left
  out, because this text reaches the agent without being asked for.
- The hook never stops a session: on any problem it prints nothing and exits with 0.
- During work, agents use the MCP tools. Skills: `remember`, `recall`, `session-summary`,
  `memory-review`.
- There is no hook for prompts, tools or the end of a session. A summary needs the agent itself, so
  ask for `session-summary`; transcripts are never read.

## Without installing

```bash
claude mcp add --scope local devbrain -- devbrain serve
```

For any agent that reads `AGENTS.md`, this text helps:

> Project memory is in the `devbrain` MCP server. Call `get_project_context` before a task, and
> search for decisions and rejected solutions before proposing a library or an architecture.

## Troubleshooting

| Symptom | Check |
|---|---|
| "no DevBrain project" | Run `devbrain init` in the project |
| The server is not listed | Is the folder trusted and the server approved? |
| No context at the start | Run `echo '{}' \| devbrain hook session-start`; empty output means no active memories |
| Wrong project | `devbrain status` shows which one a folder belongs to |

## What was tried

Besides the demo below, Claude Code uses DevBrain in its own repository since 2026-12-31.

2026-12-30, macOS on Intel, a separate demo project, one run of each check:

| Check | Claude Code 2.1.358 (Haiku) | Codex 0.180.0-alpha.5.1 |
|---|---|---|
| Session hook delivers context | yes | not tried, needs trust |
| Reads the server from project files | yes | not tried, needs trust |
| Saves a decision through MCP | yes | yes, server given on the command line |
| Reads what the other agent saved | yes | yes, server given on the command line |
| Changing a verified memory is refused | yes | not tried |
