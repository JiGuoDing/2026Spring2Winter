-- All dates and ranks are derived from the same verified peak_week output.
WITH ranked AS (
    SELECT generate_subscripts($ids::BIGINT[],1) AS position,unnest($ids::BIGINT[]) AS page_id,
           unnest($dates::DATE[]) AS peak_day
), targets AS (
    SELECT position,page_id,peak_day,i,peak_day+i::INT AS first_day,
           peak_day+i::INT+7 AS second_day,
           CASE WHEN i=7 THEN peak_day-7 ELSE peak_day+i::INT-7 END AS before_day
    FROM ranked CROSS JOIN range(1,8) AS weekdays(i)
), daily AS MATERIALIZED (
    SELECT page_id,day_utc,sum(visits) AS views
    FROM web JOIN ranked USING(page_id)
    WHERE ready<=$asof::TIMESTAMP AND client IN ('desktop','mobile-web')
      AND day_utc BETWEEN peak_day-7 AND peak_day+14 AND day_utc<>peak_day
    GROUP BY page_id,day_utc
), triples AS (
    SELECT t.*,p.views AS prior,a.views AS wk1,b.views AS wk2
    FROM targets t
    LEFT JOIN daily p ON p.page_id=t.page_id AND p.day_utc=t.before_day
    LEFT JOIN daily a ON a.page_id=t.page_id AND a.day_utc=t.first_day
    LEFT JOIN daily b ON b.page_id=t.page_id AND b.day_utc=t.second_day
)
SELECT position,page_id,peak_day,count(prior) AS before_days,count(wk1) AS first_days,count(wk2) AS second_days,
       CASE WHEN count(prior)=7 THEN sum(prior) END AS before_views,
       CASE WHEN count(wk1)=7 THEN sum(wk1) END AS first_views,
       CASE WHEN count(wk2)=7 THEN sum(wk2) END AS second_views,
       CASE WHEN count(wk1-prior)=7 THEN sum(wk1-prior) END AS first_minus_before,
       CASE WHEN count(wk2-prior)=7 THEN sum(wk2-prior) END AS second_minus_before,
       CASE WHEN count(wk2-wk1)=7 THEN sum(wk2-wk1) END AS second_minus_first,
       CASE WHEN count(wk2-prior)=7 THEN countif(wk2>prior) END AS second_up_days,
       list(prior ORDER BY i) AS before_by_day,
       list(wk1 ORDER BY i) AS first_by_day,
       list(wk2 ORDER BY i) AS second_by_day
FROM triples GROUP BY position,page_id,peak_day ORDER BY position
