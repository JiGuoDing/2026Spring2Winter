WITH active AS (
    SELECT DISTINCT page_id,ts::DATE AS dt FROM edits
    WHERE ts >= $start::DATE AND ts < $stop::DATE
)
SELECT state,count(*) AS edited_days,count(DISTINCT a.page_id) AS pages
FROM active a JOIN cells c ON a.page_id=c.page_id AND a.dt=c.day_utc
GROUP BY state ORDER BY state
