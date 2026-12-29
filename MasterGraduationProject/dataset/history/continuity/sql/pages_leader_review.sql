WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[],1) AS list_position
), peaks AS (
    SELECT r.list_position,r.page_id,count(*) AS observed_days,
           first(t.day_utc ORDER BY t.visits DESC,t.day_utc) AS peak_day,
           max(t.visits) AS peak_visits
    FROM requested r JOIN traffic t USING(page_id)
    WHERE t.day_utc >= $start::DATE AND t.day_utc < $stop::DATE
    GROUP BY r.list_position,r.page_id
)
SELECT p.list_position,p.page_id,p.observed_days,p.peak_day,p.peak_visits,
       count(e.rev) FILTER (WHERE e.ts::DATE=p.peak_day) AS peak_day_edits,
       count(e.rev) AS window_edits
FROM peaks p LEFT JOIN edits e ON p.page_id=e.page_id
    AND e.ts >= $start::DATE AND e.ts < $stop::DATE
GROUP BY p.list_position,p.page_id,p.observed_days,p.peak_day,p.peak_visits
ORDER BY p.list_position
