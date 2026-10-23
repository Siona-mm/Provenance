CREATE TABLE pipeline_runs (
    id              SERIAL PRIMARY KEY,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'running',
    git_commit      TEXT,
    CONSTRAINT chk_status CHECK (status IN ('running', 'success', 'failed'))
);