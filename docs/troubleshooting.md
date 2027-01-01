# Troubleshooting

Start with `devbrain doctor`. It checks SQLite, Git, file permissions, the project, the database and
the search index. `devbrain --verbose <command>` prints details and error traces to stderr.

| Symptom | What to do |
|---|---|
| "no DevBrain project" | Run `devbrain init` in the project, or `devbrain -C <folder> ...` |
| Memory is gone after moving the repository | `devbrain init --link <project-id>`; IDs are the folder names in `~/.devbrain/projects` |
| A search finds too little | Keyword search needs the same words; install [semantic search](../README.md#semantic-search-optional) |
| "the text index is incomplete" | `devbrain reindex` |
| Database "damaged" | `devbrain restore <file>`; backups are in `~/.devbrain/projects/<id>/backups` |
| "written by a newer DevBrain" | Upgrade; older versions refuse newer data |
| "version conflict" | Somebody changed the memory meanwhile; read it again and repeat |
| Embeddings cannot be installed on an Intel Mac | Use Python 3.12 or 3.13 |
| Memories become stale on a feature branch | Run `stale --check` on the main branch, then `devbrain verify <id>` |
| A memory became stale for no good reason | `devbrain verify <id>`; [what makes memories stale](configuration.md#when-a-memory-becomes-stale) |
| The worker does nothing | `devbrain config` shows whether it is on, `devbrain jobs` what it did |
| An agent does not see the server | [Integrations](integrations.md#troubleshooting) |
