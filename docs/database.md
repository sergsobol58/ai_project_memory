# Database

One SQLite file per project, `projects/<id>/memory.db`, in WAL mode with foreign keys on.
`registry.db` maps a project's identity to its ID. The schema version is `PRAGMA user_version`;
numbered files in `src/devbrain/infrastructure/sqlite/migrations` bring older files up to date in
one transaction. A file from a newer DevBrain is refused, not changed.

```mermaid
erDiagram
  memories ||--o{ memory_versions : "full snapshots"
  memories ||--o| memory_embeddings : "vector, rebuildable"
  memories ||--o{ memory_relationships : "source and target"
  memories ||--o{ memory_files : "content hashes"
  memories ||--o{ memory_dependencies : "locked versions"
  memories ||--|| memories_fts : "text index, rebuildable"
  background_jobs
  indexed_files
```

| Table | Holds |
|---|---|
| `memories` | The current version of each memory; lists and `details` are JSON |
| `memory_versions` | A snapshot for every change, with what changed and when |
| `memories_fts` | FTS5 index of titles, content, labels and shortened words |
| `memory_embeddings` | One vector per memory, with the model and memory version it was made from |
| `memory_relationships` | Typed links such as `supersedes` and `contradicts` |
| `memory_files` | SHA-256 of related files when the memory was last confirmed |
| `memory_dependencies` | Versions of the dependencies it mentions, from the same moment |
| `background_jobs` | The job queue; at most one open job of each kind |
| `indexed_files` | SHA-256 of each document at its last scan, and the last commit read |

`devbrain reindex` rebuilds both indexes. Erasing a memory removes its versions, vector, links and
hashes too, and `secure_delete` overwrites the freed space. Copies in backups remain.
