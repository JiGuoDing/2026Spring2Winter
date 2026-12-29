WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), leaders AS (
    SELECT * FROM changes ORDER BY delta DESC,page_id LIMIT $k
), peak AS (
    SELECT page_id,delta,first(day_utc ORDER BY visits DESC,day_utc) AS peak_day
    FROM leaders JOIN traffic USING(page_id)
    WHERE day_utc>=$split::DATE AND day_utc<$stop::DATE GROUP BY page_id,delta
)
SELECT p.page_id,p.delta,p.peak_day,min(e.ts::DATE)-p.peak_day AS lag_days
FROM peak p LEFT JOIN edits e ON p.page_id=e.page_id AND e.ts>=p.peak_day AND e.ts<$stop::DATE
GROUP BY p.page_id,p.delta,p.peak_day ORDER BY p.delta DESC,p.page_id
