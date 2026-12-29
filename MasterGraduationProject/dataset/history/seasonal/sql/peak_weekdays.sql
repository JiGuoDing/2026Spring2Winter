-- A missing day is unknown even if three other weekdays have records.
WITH ranked AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id,
        unnest($dates)::DATE AS peak_day,unnest($totals)::BIGINT AS peak_n
), targets AS (
 SELECT pos,page_id,peak_n,k,peak_day-(7*k)::INT AS day_utc
 FROM ranked CROSS JOIN range(1,5) AS weeks(k)
), daily AS (
 SELECT pos,page_id,peak_n,k,sum(visits) AS n
 FROM targets LEFT JOIN (
   SELECT page_id,day_utc,visits FROM web
   WHERE ready<=$asof::TIMESTAMP AND client IN ('desktop','mobile-web') AND page_id IN (SELECT unnest($ids))
 ) USING(page_id,day_utc)
 GROUP BY pos,page_id,peak_n,k
), summary AS (
 SELECT pos,page_id,peak_n,count(n) AS observed,list(n ORDER BY n) AS v,list(n ORDER BY k) AS s
 FROM daily GROUP BY pos,page_id,peak_n
)
SELECT pos,page_id,s[1] AS w1,s[2] AS w2,s[3] AS w3,s[4] AS w4,observed,
       CASE WHEN observed=4 THEN v[2]+v[3] END AS twice_median,
       CASE WHEN observed=4 THEN 2*peak_n-v[2]-v[3] END AS twice_gap
FROM summary ORDER BY pos
