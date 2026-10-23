CREATE TABLE dataset_versions (
    id              SERIAL PRIMARY KEY,
    dataset_id      INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    version_label   TEXT NOT NULL,             
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    subject_count   INTEGER,
    raw_metadata    JSONB,
    UNIQUE (dataset_id, version_label)
);

CREATE INDEX idx_dataset_versions_dataset_id ON dataset_versions(dataset_id);