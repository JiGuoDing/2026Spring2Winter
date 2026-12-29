WITH daily AS (
 SELECT a.page_id, a.day_utc, b.visits-a.visits AS gain
 FROM traffic a JOIN traffic b ON a.page_id=b.page_id
 AND b.day_utc=a.day_utc+CAST($split::DATE-$start::DATE AS INTEGER)
 WHERE a.day_utc >= $start::DATE AND a.day_utc < $split::DATE AND b.day_utc < $stop::DATE
)
SELECT page_id,min(gain) AS smallest_gain,sum(gain) AS total_gain
FROM daily GROUP BY page_id
HAVING count(*)=$split::DATE-$start::DATE AND min(gain)>0
ORDER BY smallest_gain DESC,total_gain DESC,page_id LIMIT $k
