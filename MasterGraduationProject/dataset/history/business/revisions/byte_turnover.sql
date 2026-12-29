WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
), activity AS (
    SELECT page_id,count(*) AS revisions,sum(abs(db)) AS movement,sum(db) AS net
    FROM events GROUP BY page_id HAVING count(*)>=2 AND count(db)=count(*)
), top_activity AS (
    SELECT * FROM activity ORDER BY movement DESC,page_id LIMIT $k
)
SELECT page_id,revisions,movement,net,movement-abs(net) AS excess_movement
FROM top_activity ORDER BY movement DESC,page_id
