-- Groups of datasets that hold the same raw recordings, one row per group.
SELECT cr.evidence->'group' AS datasets,
       COUNT(*) AS dataset_count,
       MIN((cr.evidence->>'recordings')::int) AS fewest_recordings,
       MAX((cr.evidence->>'recordings')::int) AS most_recordings
FROM check_results cr
JOIN checks c ON c.id = cr.check_id AND cr.rule_version = c.rule_version
-- a dataset's older versions can keep a result from when they were the latest
JOIN (
    SELECT DISTINCT ON (dataset_id) id
    FROM dataset_versions
    ORDER BY dataset_id, raw_metadata->>'snapshot_created' DESC NULLS LAST, id DESC
) latest ON latest.id = cr.dataset_version_id
WHERE c.name = 'shared_recordings'
  AND cr.status = 'warning'
GROUP BY cr.evidence->'group'
ORDER BY dataset_count DESC, datasets;
