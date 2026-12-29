WITH edges AS (
    SELECT DISTINCT page_id,target FROM tokens WHERE kind='link'
), classified AS (
    SELECT e.page_id,e.target,
        CASE WHEN p.page_id=e.page_id THEN 'self'
             WHEN p.page_id IS NULL THEN 'outside_or_unmatched'
             WHEN p.body='text_checked' THEN 'local_checked'
             ELSE 'local_unchecked' END AS bucket
    FROM edges e LEFT JOIN pages p ON p.title=e.target
)
SELECT bucket,count(*) AS edges,count(DISTINCT page_id) AS origins,count(DISTINCT target) AS targets
FROM classified GROUP BY bucket ORDER BY bucket
