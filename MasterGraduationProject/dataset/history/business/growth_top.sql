WITH totals AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), growth AS (
    SELECT *, recent_visits - prior_visits AS delta FROM totals
)
SELECT page_id, prior_visits, recent_visits, delta
FROM growth ORDER BY delta DESC, page_id LIMIT $k
