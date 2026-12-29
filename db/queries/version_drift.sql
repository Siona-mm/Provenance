-- Compare each version's result with the previous version of the same dataset,
-- ordered by snapshot creation time.
WITH ordered AS (
  SELECT d.external_id, c.name AS check_name, dv.version_label, cr.status,
         LAG(cr.status) OVER w AS previous_status
  FROM check_results cr
  JOIN checks c ON c.id = cr.check_id AND cr.rule_version = c.rule_version
  JOIN dataset_versions dv ON dv.id = cr.dataset_version_id
  JOIN datasets d ON d.id = dv.dataset_id
  WINDOW w AS (PARTITION BY d.id, c.id
               ORDER BY dv.raw_metadata->>'snapshot_created', dv.id)
)
SELECT check_name,
       COUNT(*) FILTER (WHERE previous_status IS NOT NULL) AS comparisons,
       COUNT(*) FILTER (WHERE previous_status = 'pass' AND status IN ('fail', 'warning')) AS introduced,
       COUNT(*) FILTER (WHERE previous_status IN ('fail', 'warning') AND status = 'pass') AS fixed
FROM ordered
GROUP BY check_name
ORDER BY check_name;