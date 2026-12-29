-- Input order and dates come only from the upstream peak_week result.
WITH ranked AS (
    SELECT generate_subscripts($ids::BIGINT[],1) AS position,
           unnest($ids::BIGINT[]) AS page_id,unnest($dates::DATE[]) AS peak_day
), targets AS (
    SELECT position,page_id,peak_day,i,peak_day+i::INT AS later,
           CASE WHEN i=7 THEN peak_day-7 ELSE peak_day+i::INT-7 END AS earlier
    FROM ranked CROSS JOIN range(1,8) AS days(i)
), daily AS MATERIALIZED (
    SELECT page_id,day_utc,sum(visits) AS views
    FROM web JOIN ranked USING(page_id)
    WHERE ready<=$asof::TIMESTAMP AND client IN ('desktop','mobile-web')
      AND day_utc BETWEEN peak_day-7 AND peak_day+7 AND day_utc<>peak_day
    GROUP BY page_id,day_utc
), pairs AS (
    SELECT t.*,b.views AS prior,a.views AS subsequent
    FROM targets t
    LEFT JOIN daily b ON b.page_id=t.page_id AND b.day_utc=t.earlier
    LEFT JOIN daily a ON a.page_id=t.page_id AND a.day_utc=t.later
)
SELECT position,page_id,peak_day,count(prior) AS before_days,count(subsequent) AS after_days,
       count(subsequent-prior) AS paired_days,
       CASE WHEN count(prior)=7 THEN sum(prior) END AS before_views,
       CASE WHEN count(subsequent)=7 THEN sum(subsequent) END AS after_views,
       CASE WHEN count(subsequent-prior)=7 THEN sum(subsequent-prior) END AS change,
       CASE WHEN count(subsequent-prior)=7 THEN countif(subsequent>prior) END AS up_days,
       CASE WHEN count(subsequent-prior) FILTER (WHERE i>=5)=3
            THEN sum(subsequent-prior) FILTER (WHERE i>=5) END AS final_three_change
FROM pairs GROUP BY position,page_id,peak_day ORDER BY position
