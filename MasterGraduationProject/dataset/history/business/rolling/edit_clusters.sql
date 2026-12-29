WITH prev AS (
 SELECT page_id,ts,rev,lag(ts) OVER (PARTITION BY page_id ORDER BY ts,rev) AS prev_ts
 FROM edits WHERE ts >= $start::DATE AND ts < $stop::DATE
), grouped AS (
 SELECT *,sum(CASE WHEN ts-prev_ts <= INTERVAL '1 hour' THEN 0 ELSE 1 END)
 OVER (PARTITION BY page_id ORDER BY ts,rev) AS cluster_id FROM prev
)
SELECT page_id,strftime(min(ts),'%Y-%m-%d %H:%M:%S') AS first_at,
       strftime(max(ts),'%Y-%m-%d %H:%M:%S') AS last_at,count(*) AS revisions
FROM grouped GROUP BY page_id,cluster_id HAVING count(*)>=2
ORDER BY revisions DESC,page_id,first_at LIMIT $k
