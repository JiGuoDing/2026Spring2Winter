-- Each target weekday has four preceding observations, latest first.
WITH ranked AS (
    SELECT generate_subscripts($ids::BIGINT[],1) AS position,unnest($ids::BIGINT[]) AS page_id,
           unnest($dates::DATE[]) AS peak_day
), target AS (
    SELECT position,page_id,peak_day,i,peak_day+7+i::INT AS second_day,
           CASE WHEN i=7 THEN peak_day-7 ELSE peak_day+i::INT-7 END AS before_day
    FROM ranked CROSS JOIN range(1,8) AS offsets(i)
), daily AS MATERIALIZED (
    SELECT page_id,day_utc,sum(visits) AS views
    FROM web JOIN ranked USING(page_id)
    WHERE ready<=$asof::TIMESTAMP AND client IN ('desktop','mobile-web')
      AND (day_utc BETWEEN peak_day-28 AND peak_day-1 OR day_utc BETWEEN peak_day+8 AND peak_day+14)
    GROUP BY page_id,day_utc
), history AS (
    SELECT t.position,t.page_id,t.peak_day,t.i,t.second_day,
           list(p.views ORDER BY k) AS prev,count(p.views) AS n
    FROM target t CROSS JOIN range(4) AS weeks(k)
    LEFT JOIN daily p ON p.page_id=t.page_id AND p.day_utc=t.before_day-(7*k)::INT
    GROUP BY t.position,t.page_id,t.peak_day,t.i,t.second_day
), aligned AS (
    SELECT h.*,h.prev[1] AS prior,d.views AS wk2,
           CASE WHEN n=4 THEN list_sort(prev)[2]+list_sort(prev)[3] END AS twice_med
    FROM history h LEFT JOIN daily d ON d.page_id=h.page_id AND d.day_utc=h.second_day
)
SELECT position,page_id,peak_day,count(prior) AS before_days,count(wk2) AS second_days,
       count(twice_med) AS baseline_days,
       CASE WHEN count(prior)=7 THEN sum(prior) END AS before_views,
       CASE WHEN count(wk2)=7 THEN sum(wk2) END AS second_views,
       CASE WHEN count(twice_med)=7 THEN sum(twice_med) END AS twice_baseline,
       CASE WHEN count(wk2-prior)=7 THEN sum(wk2-prior) END AS second_minus_before,
       CASE WHEN count(2*wk2-twice_med)=7 THEN sum(2*wk2-twice_med) END AS twice_second_minus_baseline,
       CASE WHEN count(wk2-prior)=7 THEN countif(wk2>prior) END AS second_up_before,
       CASE WHEN count(2*wk2-twice_med)=7 THEN countif(2*wk2>twice_med) END AS second_up_baseline,
       list(prior ORDER BY i) AS before_by_day,list(wk2 ORDER BY i) AS second_by_day,
       list(twice_med ORDER BY i) AS twice_baseline_by_day,list(prev ORDER BY i) AS history_by_day
FROM aligned GROUP BY position,page_id,peak_day ORDER BY position
