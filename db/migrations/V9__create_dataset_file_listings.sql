CREATE TABLE dataset_file_listings (
    dataset_version_id  INTEGER PRIMARY KEY
                        REFERENCES dataset_versions(id) ON DELETE CASCADE,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    file_count          INTEGER NOT NULL,
    listing             JSONB NOT NULL
);