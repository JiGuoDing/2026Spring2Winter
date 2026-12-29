WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
)
SELECT page_id,min(ts) FILTER (WHERE parent_refs=0 AND child_refs>0) AS first_positive,
       min(ts) FILTER (WHERE parent_refs>0 AND child_refs=0) AS first_empty,
       count(*)-count(dr) AS unknown
FROM events GROUP BY page_id ORDER BY page_id
