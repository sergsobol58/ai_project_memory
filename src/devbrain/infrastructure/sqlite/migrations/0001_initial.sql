CREATE TABLE memories (
    row_id INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    project_id TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    reason TEXT NOT NULL,
    scope TEXT NOT NULL,
    tags TEXT NOT NULL CHECK (json_valid(tags)),
    related_files TEXT NOT NULL CHECK (json_valid(related_files)),
    related_symbols TEXT NOT NULL CHECK (json_valid(related_symbols)),
    source_type TEXT NOT NULL,
    source_reference TEXT NOT NULL,
    importance REAL NOT NULL CHECK (importance BETWEEN 0 AND 1),
    status TEXT NOT NULL,
    verified INTEGER NOT NULL CHECK (verified IN (0, 1)),
    version INTEGER NOT NULL CHECK (version >= 1),
    details TEXT NOT NULL CHECK (json_valid(details)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_validated_at TEXT
);
CREATE INDEX memories_by_status ON memories (status, type, updated_at);

CREATE TABLE memory_versions (
    memory_id TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    change TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    snapshot TEXT NOT NULL CHECK (json_valid(snapshot)),
    PRIMARY KEY (memory_id, version)
);

CREATE VIRTUAL TABLE memories_fts USING fts5 (
    title, content, labels, extra,
    tokenize = 'unicode61 remove_diacritics 0'
);
INSERT INTO memories_fts (memories_fts, rank) VALUES ('secure-delete', 1);
