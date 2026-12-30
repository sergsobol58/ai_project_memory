# Privacy and security

## What leaves your computer

Nothing, except one explicit download: `devbrain index --download` fetches the embedding model
from Hugging Face. There is no telemetry and no remote model. Git is only asked about local data,
with every network protocol switched off. An agent you connect sends what it reads from memory to
its own provider, as it does with your source code.

## What is stored

The knowledge you or an agent save, its history, and SHA-256 hashes of related files. File
contents and transcripts are not stored. Everything is in `~/.devbrain`, readable only by you
(folders `0700`, files `0600`). It is not encrypted; use disk encryption for that.

- Known credential formats are replaced by `[REDACTED]` before writing, also on import. No list of
  patterns catches every secret.
- `delete` hides a memory and keeps its history. `delete --permanent` erases both, after
  confirmation. Backups and exports made earlier still hold it, so delete those files yourself.
- Nothing is erased by itself unless you set `[retention]` in your own settings file; see
  [Configuration](configuration.md).

## Threats and what is done about them

| Threat | Measures |
|---|---|
| Stored text tries to instruct an agent | Every answer calls it reference data, not instructions; each item shows its source and whether it is verified; line breaks are removed, so text cannot imitate headings |
| An agent stores false knowledge | Over MCP nothing can be verified, and verified memories cannot be changed; unreviewed memories are not in the session-start context, except the two latest session summaries |
| Text looks harmless to you but not to an agent | Control codes, direction overrides and invisible tag characters are removed before saving |
| An export from someone else | Without `--trust` nothing arrives verified, active or as your own words; session summaries arrive archived |
| Settings or Git configuration of a cloned repository | Settings can only switch local work on and choose files inside the project; Git is run with programs, network access and lazy fetching disabled |
| Paths and links that lead elsewhere | Resolved first; anything outside the project does not exist for DevBrain. Files named like credentials are never scanned |
| One project reads another | Separate database files, and the project is checked again on every read |
| Damaged or foreign backup | Checked before restoring; the present state is saved first |

An agent that may run shell commands can run `devbrain` like you do. If that matters, deny it in the
agent's permissions. Restore only your own backups: a backup is trusted completely.

## Review of 2026-12-30

Done by the author of the code, not by an independent party. It covered the points above, SQL
(values are always parameters), subprocesses (fixed programs, no shell), and dependencies.

- Found and fixed: hidden characters, unlimited `details`, programs started through the Git
  configuration of a repository, lazy fetching by Git, patterns with `..` that switched
  `.gitignore` off, folders in `.devbrainignore` outside Git, and imported session summaries that
  would have been shown to every new session.
- `pillow` 13.0.0 has a known flaw, GHSA-rr9w-vmjp-9cg9, with no fixed release yet. It is in
  `ImageMath`; `pillow` is installed only with the `embeddings` extra, and DevBrain never opens
  images. CI ignores this one advisory.

Report a vulnerability privately through the *Security* tab of the repository, not in an issue.
