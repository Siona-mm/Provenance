CREATE TABLE recordings (
    id                  SERIAL PRIMARY KEY,
    dataset_version_id  INTEGER NOT NULL REFERENCES dataset_versions(id) ON DELETE CASCADE,
    subject_label       TEXT NOT NULL,             
    session_label       TEXT,                   
    file_path           TEXT NOT NULL,
    sampling_rate_hz    NUMERIC,
    channel_count       INTEGER,
    duration_seconds    NUMERIC,
    UNIQUE (dataset_version_id, file_path)
);

CREATE INDEX idx_recordings_dataset_version_id ON recordings(dataset_version_id);