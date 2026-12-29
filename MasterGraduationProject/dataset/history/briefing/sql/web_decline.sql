-- Recent seven days vs the median of each weekday over the four prior weeks.
WITH candidates AS MATERIALIZED (
 SELECT page_id, sum(visits) AS total
 FROM web WHERE page_id>0 AND client IN ('desktop','mobile-web') AND ready<=$asof::TIMESTAMP
 AND day_utc>=$start::DATE AND day_utc<$start::DATE+28
 GROUP BY page_id ORDER BY total DESC,page_id LIMIT 2049
), daily AS (
 SELECT page_id,day_utc,sum(visits) AS n
 FROM web SEMI JOIN candidates USING (page_id)
 WHERE page_id>0 AND client IN ('desktop','mobile-web') AND ready<=$asof::TIMESTAMP
 AND day_utc>=$start::DATE AND day_utc<$start::DATE+35
 GROUP BY page_id,day_utc
), mixed AS (
 SELECT page_id,isodow(day_utc) AS wd,
   list(n ORDER BY n) FILTER (day_utc<$start::DATE+28) AS series,
   max(n) FILTER (day_utc>=$start::DATE+28) AS observed
 FROM daily GROUP BY page_id,isodow(day_utc) HAVING count(*)=5
), weekly AS (
 SELECT page_id,sum(series[2]+series[3]) AS twice_baseline,sum(observed) AS recent,
        count(*) FILTER (series[2]+series[3]>2*observed) AS down_days
 FROM mixed GROUP BY page_id HAVING count(*)=7
)
SELECT page_id,twice_baseline,recent,twice_baseline-2*recent AS twice_loss,down_days,
       (SELECT count(*) FROM candidates) AS tested,(SELECT min(total) FROM candidates) AS upper_bound
FROM weekly WHERE down_days>=5 AND twice_baseline>2*recent
ORDER BY twice_loss DESC,page_id LIMIT 20
