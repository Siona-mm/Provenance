ALTER TABLE check_results
ADD CONSTRAINT uq_check_results_target
UNIQUE NULLS NOT DISTINCT (check_id, dataset_version_id, recording_id, rule_version);