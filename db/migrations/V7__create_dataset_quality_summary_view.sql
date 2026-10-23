CREATE VIEW dataset_quality_summary AS
SELECT
    dv.dataset_id,
    dv.id AS dataset_version_id,
    COUNT(*) FILTER (WHERE cr.status = 'fail' AND cr.severity = 'high')   AS high_severity_failures,
    COUNT(*) FILTER (WHERE cr.status = 'fail' AND cr.severity = 'medium') AS medium_severity_failures,
    COUNT(*) FILTER (WHERE cr.status = 'fail' AND cr.severity = 'low')    AS low_severity_failures,
    COUNT(*) FILTER (WHERE cr.status = 'warning')                        AS warnings,
    COUNT(*) FILTER (WHERE cr.status = 'fail')                           AS total_failures,
    COUNT(*)                                                             AS total_checks_run
FROM dataset_versions dv
JOIN check_results cr ON cr.dataset_version_id = dv.id
GROUP BY dv.dataset_id, dv.id;