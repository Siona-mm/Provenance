-- Per signal: what it is called and how often it was sampled. NULL in rows stored
-- before this migration, which the header sync reads again.
ALTER TABLE recording_headers
    ADD COLUMN record_seconds  DOUBLE PRECISION,
    ADD COLUMN signal_labels   TEXT[],
    ADD COLUMN signal_samples  INTEGER[];

-- The _eeg.json files that describe .edf and .bdf recordings, as published.
-- One file can describe many recordings, so it belongs to a version and not to a recording.
CREATE TABLE eeg_sidecars (
    dataset_version_id  INTEGER NOT NULL REFERENCES dataset_versions(id) ON DELETE CASCADE,
    file_path           TEXT NOT NULL,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    content             JSONB,       -- NULL when the file is not a JSON object
    PRIMARY KEY (dataset_version_id, file_path)
);
