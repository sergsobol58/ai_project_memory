CREATE TABLE memory_embeddings (
    memory_id TEXT PRIMARY KEY REFERENCES memories (id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    memory_version INTEGER NOT NULL,
    vector BLOB NOT NULL
);
