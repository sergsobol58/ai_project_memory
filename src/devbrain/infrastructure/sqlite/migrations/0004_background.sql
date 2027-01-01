CREATE TABLE background_jobs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('waiting', 'running', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    run_at TEXT NOT NULL,
    lease_until TEXT,
    result TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX one_open_job_per_kind ON background_jobs (kind)
    WHERE status IN ('waiting', 'running');

CREATE TABLE indexed_files (
    path TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL
);
