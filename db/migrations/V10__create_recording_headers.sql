-- What the header of an .edf or .bdf recording says about the file.
-- A recording whose header could not be fetched has no row, so the next run tries again.
CREATE TABLE recording_headers (
    recording_id    INTEGER PRIMARY KEY REFERENCES recordings(id) ON DELETE CASCADE,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    file_size       BIGINT NOT NULL,
    signals         INTEGER,
    records         BIGINT,       -- -1 when the recorder never filled it in
    record_bytes    BIGINT,
    header_bytes    INTEGER,
    format_error    TEXT,         -- set when the header was fetched but makes no sense
    CONSTRAINT chk_header_or_error CHECK (
        format_error IS NOT NULL
        OR num_nulls(signals, records, record_bytes, header_bytes) = 0
    )
);
