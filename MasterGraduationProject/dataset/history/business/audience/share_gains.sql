WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), scope AS (
    SELECT sum(prior_visits) AS before_total,sum(recent_visits) AS after_total FROM changes
)
SELECT page_id,delta,recent_visits*before_total-prior_visits*after_total AS numerator,
       before_total*after_total AS denominator
FROM changes CROSS JOIN scope WHERE before_total>0 AND after_total>0
    AND recent_visits*before_total>prior_visits*after_total
ORDER BY numerator DESC,page_id LIMIT $k
