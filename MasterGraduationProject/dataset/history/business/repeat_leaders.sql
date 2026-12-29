WITH daily AS (
    SELECT day_utc, page_id, row_number() OVER
        (PARTITION BY day_utc ORDER BY visits DESC, page_id) AS position
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
)
SELECT page_id, count(*) AS days_listed, min(position) AS best_rank
FROM daily WHERE position <= $k GROUP BY page_id HAVING count(*) >= $min_days
ORDER BY days_listed DESC, best_rank, page_id
