-- The peak date and page are taken from the ordered rank, not chosen by the caller.
WITH targets AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id,unnest($dates)::DATE AS day_utc
), decoded AS (
 SELECT pos,ascii(unnest(regexp_extract_all(hour_code,'[A-X]')))-65 AS hr,
        unnest(regexp_extract_all(hour_code,'[0-9]+'))::BIGINT AS n
 FROM web JOIN targets USING (page_id,day_utc)
 WHERE client IN ('desktop','mobile-web') AND ready<=$asof::TIMESTAMP
), hourly AS (
 SELECT pos,hr,sum(n) AS hits FROM decoded GROUP BY pos,hr
), filled AS (
 SELECT pos,page_id,hr,coalesce(hits,0) AS views
 FROM targets CROSS JOIN range(24) AS hours(hr)
 LEFT JOIN hourly USING(pos,hr)
), triples AS (
 SELECT pos,page_id,hr,views,
        sum(views) OVER (PARTITION BY pos ORDER BY hr ROWS BETWEEN CURRENT ROW AND 2 FOLLOWING) AS triple
 FROM filled
)
SELECT pos,page_id,first(hr ORDER BY triple DESC,hr) FILTER (hr<22) AS start_hour,
       max(triple) FILTER (hr<22) AS three_hours, sum(views) AS daily
FROM triples GROUP BY pos,page_id ORDER BY pos
