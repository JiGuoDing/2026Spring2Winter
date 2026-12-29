-- Rank days by BOTH web channels combined, then project the middle pair onto each channel.
WITH ranked AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id
), daily AS (
 SELECT pos,page_id,day_utc,sum(visits) AS total,
        sum(visits) FILTER(client='desktop') AS desk,
        sum(visits) FILTER(client='mobile-web') AS mobile
 FROM web JOIN ranked USING(page_id)
 WHERE page_id IN (SELECT unnest($ids)) AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$start::DATE+35
 GROUP BY pos,page_id,day_utc
), numbered AS (
 SELECT *,day_utc>=$start::DATE+28 AS current_week,
        row_number() OVER (
          PARTITION BY pos,isodow(day_utc),day_utc>=$start::DATE+28 ORDER BY total,day_utc
        ) AS rn
 FROM daily
), parts AS (
 SELECT pos,page_id,channel,current_week,
        CASE WHEN channel='desktop' THEN desk ELSE mobile END AS n
 FROM numbered CROSS JOIN (VALUES ('desktop'),('mobile-web')) AS kind(channel)
 WHERE current_week OR rn IN (2,3)
), summary AS (
 SELECT pos,page_id,channel,count(n) FILTER(NOT current_week) AS observed_history,
        count(n) FILTER(current_week) AS observed_recent,
        CASE WHEN observed_history=14 THEN sum(n) FILTER(NOT current_week) END AS twice_baseline,
        CASE WHEN observed_recent=7 THEN sum(n) FILTER(current_week) END AS recent
 FROM parts GROUP BY pos,page_id,channel
)
SELECT pos,page_id,channel,observed_history,observed_recent,twice_baseline,recent,
       twice_baseline-2*recent AS twice_loss
FROM summary ORDER BY pos,channel
