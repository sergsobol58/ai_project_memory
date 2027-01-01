CREATE TABLE memory_relationships (
    source_id TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (source_id, target_id, type),
    CHECK (source_id <> target_id)
);
CREATE INDEX memory_relationships_by_target ON memory_relationships (target_id);

CREATE TABLE memory_files (
    memory_id TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    PRIMARY KEY (memory_id, path)
);
