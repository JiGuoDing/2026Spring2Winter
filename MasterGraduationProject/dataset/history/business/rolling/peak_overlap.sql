WITH peaks AS (
 SELECT page_id,day_utc FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
 QUALIFY count(*) OVER (PARTITION BY page_id) = $stop::DATE-$start::DATE
 AND visits=max(visits) OVER (PARTITION BY page_id)
), edited AS (
 SELECT DISTINCT page_id,ts::DATE AS d FROM edits WHERE ts >= $start::DATE AND ts < $stop::DATE
)
SELECT p.page_id,count(*) AS peak_days,count(e.d) AS edited_peak_days
FROM peaks p LEFT JOIN edited e ON p.page_id=e.page_id AND p.day_utc=e.d
GROUP BY p.page_id ORDER BY p.page_id
