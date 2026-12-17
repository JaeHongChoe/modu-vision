-- Run with psql -X -qAt -v ON_ERROR_STOP=1. Supply projects (comma-separated
-- numeric IDs), group_key and path_key with -v. Redirect stdout on the source.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT json_build_object(
    'id', t.id,
    'project', t.project_id,
    'group', md5(t.data ->> :'group_key'),
    'path', t.data ->> :'path_key',
    'annotations', submitted.annotations,
    'predictions', (
        SELECT json_agg(json_build_object('id', p.id, 'result', p.result) ORDER BY p.id)
        FROM prediction p WHERE p.task_id = t.id
    )
)
FROM task t
CROSS JOIN LATERAL (
    SELECT json_agg(json_build_object(
        'id', c.id, 'gold', c.ground_truth, 'user', md5(c.completed_by_id::text),
        'result', c.result, 'parent', c.parent_prediction_id
    ) ORDER BY c.updated_at DESC, c.id DESC) AS annotations
    FROM task_completion c
    WHERE c.task_id = t.id AND NOT c.was_cancelled
) submitted
WHERE t.project_id = ANY(string_to_array(:'projects', ',')::int[])
  AND submitted.annotations IS NOT NULL
ORDER BY t.id;
COMMIT;
