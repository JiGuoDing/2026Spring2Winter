WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
)
SELECT page_id,count(*) FILTER (WHERE parent_bytes<$min_bytes AND child_bytes>=$min_bytes) AS enters,
       count(*) FILTER (WHERE parent_bytes>=$min_bytes AND child_bytes<$min_bytes) AS exits
FROM events GROUP BY page_id HAVING enters+exits>0 ORDER BY enters+exits DESC,page_id
