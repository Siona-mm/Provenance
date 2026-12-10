SELECT d.external_id AS dataset_a,
       c->>'external_id' AS dataset_b,
       (c->>'files_this')::int AS files_a,
       (c->>'files_other')::int AS files_b,
       (c->>'same_path')::int AS same_path,
       (c->>'same_path_and_size')::int AS same_path_and_size
FROM check_results cr
JOIN checks ch ON ch.id = cr.check_id
JOIN dataset_versions dv ON dv.id = cr.dataset_version_id
JOIN datasets d ON d.id = dv.dataset_id,
LATERAL jsonb_array_elements(cr.evidence->'candidates') c
WHERE ch.name = 'duplicate_file_overlap'
  AND cr.status = 'warning'
  AND (c->>'compared')::boolean
  AND d.external_id < c->>'external_id'
ORDER BY d.external_id;