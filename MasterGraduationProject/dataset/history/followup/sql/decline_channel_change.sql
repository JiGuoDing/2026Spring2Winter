-- Keep the two middle dates of the combined daily totals for both channels.
WITH ids AS (
  SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id
), days AS (
  SELECT pos,page_id,day_utc-$start::DATE AS d,sum(visits) AS n,
         sum(visits) FILTER(client='desktop') AS desk,
         sum(visits) FILTER(client='mobile-web') AS mob
  FROM web JOIN ids USING(page_id)
  WHERE page_id IN (SELECT unnest($ids)) AND client IN ('desktop','mobile-web')
        AND day_utc>=$start::DATE AND day_utc<$start::DATE+42 AND ready<=$asof::TIMESTAMP
  GROUP BY pos,page_id,day_utc
), selection AS (
  SELECT *,row_number() OVER (PARTITION BY pos,d%7,d>=28 ORDER BY n,d) AS rn FROM days
), pairs AS (
  SELECT pos,page_id,d,channel,CASE WHEN channel='desktop' THEN desk ELSE mob END AS v
  FROM selection CROSS JOIN (VALUES ('desktop'), ('mobile-web')) c(channel)
  WHERE d>=28 OR rn IN (2,3)
), rollup AS (
  SELECT pos,page_id,channel,count(v) FILTER(d<28) AS history_days,
         count(v) FILTER(d BETWEEN 28 AND 34) AS first_days,
         count(v) FILTER(d>=35) AS next_days,
         CASE WHEN history_days=14 THEN sum(v) FILTER(d<28) END AS twice_base,
         CASE WHEN first_days=7 THEN sum(v) FILTER(d BETWEEN 28 AND 34) END AS original,
         CASE WHEN next_days=7 THEN sum(v) FILTER(d>=35) END AS following
  FROM pairs GROUP BY pos,page_id,channel
)
SELECT pos,page_id,channel,history_days,first_days,next_days,twice_base,original,following,
       following-original AS change,twice_base-2*following AS twice_remaining
FROM rollup ORDER BY pos,channel
