WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
)
SELECT sign(db) AS byte_direction,sign(dr) AS ref_direction,count(*) AS revisions,
       count(DISTINCT page_id) AS affected
FROM events GROUP BY 1,2 ORDER BY 1 NULLS LAST,2 NULLS LAST
