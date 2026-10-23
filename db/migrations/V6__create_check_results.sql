CREATE TABLE check_results (
    id                  SERIAL PRIMARY KEY,
    check_id            INTEGER NOT NULL REFERENCES checks(id),
    dataset_version_id  INTEGER NOT NULL REFERENCES dataset_versions(id) ON DELETE CASCADE,
    recording_id        INTEGER REFERENCES recordings(id) ON DELETE CASCADE,
    run_id              INTEGER NOT NULL REFERENCES pipeline_runs(id),
    status              TEXT NOT NULL,
    severity            TEXT NOT NULL,
    evidence            JSONB,
    rule_version        INTEGER NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_result_status CHECK (status IN ('pass', 'fail', 'warning', 'error')),
    CONSTRAINT chk_result_severity CHECK (severity IN ('low', 'medium', 'high'))
);

CREATE INDEX idx_check_results_dataset_version_id ON check_results(dataset_version_id);
CREATE INDEX idx_check_results_check_id ON check_results(check_id);
CREATE INDEX idx_check_results_run_id ON check_results(run_id);