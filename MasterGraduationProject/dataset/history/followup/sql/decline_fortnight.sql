-- Follow fixed IDs for 14 days, including every day on the calendar even if absent.
WITH ids AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id
), days AS MATERIALIZED (
 SELECT pos,day_utc-$start::DATE AS d,sum(visits) AS n
 FROM web JOIN ids USING(page_id)
 WHERE page_id IN (SELECT unnest($ids)) AND client IN ('desktop','mobile-web')
       AND day_utc>=$start::DATE AND day_utc<$start::DATE+49 AND ready<=$asof::TIMESTAMP
 GROUP BY pos,day_utc
), anchors AS (
 SELECT pos,d%7 AS weekday,list(n ORDER BY n) FILTER(d<28) AS hist,
        hist[2]+hist[3] AS twice_target,max(n) FILTER(d>=28) AS orig
 FROM days WHERE d<35 GROUP BY pos,d%7 HAVING count(*)=5
), track AS (
 SELECT i.pos,i.page_id,offset_day,a.twice_target,a.orig,t.n,
        CASE WHEN t.n IS NULL THEN NULL ELSE 2*t.n>=a.twice_target END AS meets
 FROM ids i CROSS JOIN range(14) AS cal(offset_day)
 JOIN anchors a ON i.pos=a.pos AND a.weekday=offset_day%7
 LEFT JOIN days t ON i.pos=t.pos AND t.d=offset_day+35
), sums AS (
 SELECT pos,page_id,sum(twice_target) FILTER(offset_day<7) AS twice_base,
        sum(orig) FILTER(offset_day<7) AS original,
        count(n) FILTER(offset_day<7) AS week1_days,count(n) FILTER(offset_day>=7) AS week2_days,
        CASE WHEN week1_days=7 THEN sum(n) FILTER(offset_day<7) END AS week1,
        CASE WHEN week2_days=7 THEN sum(n) FILTER(offset_day>=7) END AS week2,
        CASE WHEN count(n)=14 THEN count(*) FILTER(meets) END AS at_base_days,
        CASE WHEN count(n)=14 THEN 13-coalesce(max(offset_day) FILTER(NOT meets),-1) END AS ending_run,
        list(n ORDER BY offset_day) AS daily,list(twice_target ORDER BY offset_day) FILTER(offset_day<7) AS twice_daily_base
 FROM track GROUP BY pos,page_id HAVING count(*)=14
)
SELECT pos,page_id,twice_base,original,week1_days,week2_days,week1,week2,
       twice_base-2*week1 AS twice_gap1,twice_base-2*week2 AS twice_gap2,
       3*twice_base-2*(original+week1+week2) AS twice_gap_21d,at_base_days,ending_run,daily,twice_daily_base
FROM sums ORDER BY pos
