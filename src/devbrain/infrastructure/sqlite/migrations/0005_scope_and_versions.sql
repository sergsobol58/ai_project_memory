ALTER TABLE memories ADD COLUMN branch TEXT NOT NULL DEFAULT '';
ALTER TABLE memories ADD COLUMN expires_at TEXT;

CREATE TABLE memory_dependencies (
    memory_id TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    locked_version TEXT NOT NULL,
    PRIMARY KEY (memory_id, name)
);
