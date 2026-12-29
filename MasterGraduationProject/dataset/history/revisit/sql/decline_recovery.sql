-- Keep the original baseline fixed. Do not select a new top 20 on the follow-up date.
WITH ordered AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id
), daily AS (
 SELECT pos,page_id,day_utc-$start::DATE AS i,sum(visits) AS n
 FROM web JOIN ordered USING(page_id)
 WHERE page_id IN (SELECT unnest($ids)) AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$start::DATE+42
 GROUP BY pos,page_id,day_utc
), paired AS (
 SELECT pos,page_id,i%7 AS wd,list(n ORDER BY n) FILTER(i<28) AS past,
        max(n) FILTER(i BETWEEN 28 AND 34) AS first_n, max(n) FILTER(i>=35) AS next_n
 FROM daily GROUP BY pos,page_id,i%7
), weekly AS (
 SELECT pos,page_id,count(next_n) AS observed,sum(past[2]+past[3]) AS twice_baseline,
        sum(first_n) AS original,CASE WHEN observed=7 THEN sum(next_n) END AS following,
        CASE WHEN observed=7 THEN count(*) FILTER(next_n>first_n) END AS days_up,
        CASE WHEN observed=7 THEN count(*) FILTER(2*next_n>=past[2]+past[3]) END AS days_at_base,
        list(next_n ORDER BY wd) AS following_days
 FROM paired GROUP BY pos,page_id HAVING count(first_n)=7 AND min(len(past))=4
)
SELECT pos,page_id,observed,twice_baseline,original,following,following-original AS change,
       twice_baseline-2*following AS twice_remaining_loss,days_up,days_at_base,following_days
FROM weekly ORDER BY pos
