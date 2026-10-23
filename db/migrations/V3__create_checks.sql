CREATE TABLE checks (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,      -- "channel_naming_valid"
    description         TEXT NOT NULL,
    category            TEXT NOT NULL,              -- "structural" | "signal" | "cross_dataset"
    modality            TEXT,                       -- NULL = applies to any modality
    default_severity    TEXT NOT NULL,              -- "low" | "medium" | "high"
    rule_version        INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT chk_category CHECK (category IN ('structural', 'signal', 'cross_dataset')),
    CONSTRAINT chk_severity CHECK (default_severity IN ('low', 'medium', 'high'))
);