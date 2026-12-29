-- The week total upper-bounds any one-day excess. The caller checks the cutoff.
WITH candidates AS MATERIALIZED (
 SELECT page_id, sum(visits) AS total
 FROM web WHERE page_id>0 AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$stop::DATE
 GROUP BY page_id ORDER BY total DESC,page_id LIMIT 2049
), daily AS (
 SELECT page_id,day_utc,sum(visits) AS n
 FROM web SEMI JOIN candidates USING (page_id)
 WHERE page_id>0 AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$stop::DATE
 GROUP BY page_id,day_utc
), weeks AS (
 SELECT page_id,first(day_utc ORDER BY n DESC,day_utc) AS peak_day,
        list(n ORDER BY n) AS v,sum(n) AS weekly
 FROM daily GROUP BY page_id HAVING count(*)=7
)
SELECT page_id,peak_day,v[7] AS peak_views,v[3]+v[4] AS twice_baseline,
       2*v[7]-v[3]-v[4] AS twice_excess,weekly,
       (SELECT count(*) FROM candidates) AS tested,
       (SELECT min(total) FROM candidates) AS upper_bound
FROM weeks WHERE 2*v[7]>v[3]+v[4]
ORDER BY twice_excess DESC,page_id LIMIT 20
