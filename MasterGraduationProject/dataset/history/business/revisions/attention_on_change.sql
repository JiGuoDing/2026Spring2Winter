WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
), activity AS (
    SELECT page_id,count(*) AS revisions,sum(abs(db)) AS movement,sum(db) AS net
    FROM events GROUP BY page_id HAVING count(*)>=2 AND count(db)=count(*)
), top_activity AS (
    SELECT * FROM activity ORDER BY movement DESC,page_id LIMIT $k
), peaks AS (
    SELECT a.page_id,a.movement,e.ts::DATE AS change_day,e.rev,e.db
    FROM top_activity a JOIN events e USING(page_id)
    QUALIFY row_number() OVER (PARTITION BY a.page_id ORDER BY abs(e.db) DESC,e.ts,e.rev)=1
)
SELECT p.page_id,p.rev,p.change_day,p.db,t.visits
FROM peaks p LEFT JOIN traffic t ON t.page_id=p.page_id AND t.day_utc=p.change_day
ORDER BY p.movement DESC,p.page_id
