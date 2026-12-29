WITH pivot_day AS (
 SELECT page_id,min(ts)::DATE AS d FROM edits
 WHERE ts >= $start::DATE AND ts < $stop::DATE GROUP BY page_id
)
SELECT p.page_id,strftime(d,'%Y-%m-%d') AS edit_day,
       a.visits AS prior_n,b.visits AS later_n,b.visits-a.visits AS delta
FROM pivot_day p LEFT JOIN traffic a ON p.page_id=a.page_id AND a.day_utc=d-1 AND d-1 >= $start::DATE
LEFT JOIN traffic b ON p.page_id=b.page_id AND b.day_utc=d+1 AND d+1 < $stop::DATE
ORDER BY p.page_id
