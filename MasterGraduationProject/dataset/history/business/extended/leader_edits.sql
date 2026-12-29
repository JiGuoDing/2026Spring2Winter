WITH leaders AS (
  SELECT page_id,sum(CASE WHEN day_utc >= $split::DATE THEN visits ELSE -visits END) AS delta
  FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
  GROUP BY page_id HAVING count(*)=$stop::DATE-$start::DATE
  ORDER BY delta DESC,page_id LIMIT $k
)
SELECT l.page_id,l.delta,count(e.rev) FILTER (WHERE e.ts < $split::DATE) AS early_edits,
       count(e.rev) FILTER (WHERE e.ts >= $split::DATE) AS late_edits
FROM leaders l LEFT JOIN edits e ON e.page_id=l.page_id AND e.ts>=$start::DATE AND e.ts<$stop::DATE
GROUP BY l.page_id,l.delta ORDER BY l.delta DESC,l.page_id
