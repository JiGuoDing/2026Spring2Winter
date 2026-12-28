SELECT d.day_start_s, COUNT(*) OVER (PARTITION BY d.day_start_s) AS day_rows,
       r.id AS run_id, UNIX_TIMESTAMP(r.`timestamp`) AS registered_s,
       r.status AS status_at_export, v.id AS revision_id,
       UNIX_TIMESTAMP(v.`timestamp`) AS revision_s, v.query_database,
       q.id AS query_id, p.id AS parent_id
FROM (
    SELECT 1706745600 AS day_start_s
    UNION ALL SELECT 1793491200
) d
JOIN query_run r ON r.`timestamp` >= FROM_UNIXTIME(d.day_start_s)
                AND r.`timestamp` < FROM_UNIXTIME(d.day_start_s + 86400)
JOIN query_revision v ON v.id = r.query_rev_id
JOIN `query` q ON q.id = v.query_id
LEFT JOIN `query` p ON p.id = q.parent_id AND p.published = 1
WHERE q.published = 1
ORDER BY registered_s, r.id;

