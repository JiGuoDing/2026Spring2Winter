WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), leaders AS (
    SELECT * FROM changes ORDER BY delta DESC,page_id LIMIT $k
), day_pairs AS (
    SELECT a.page_id,b.day_utc AS recent_day,b.visits-a.visits AS day_gain
    FROM traffic a JOIN traffic b ON a.page_id=b.page_id
        AND b.day_utc-a.day_utc=$split::DATE-$start::DATE
    WHERE a.day_utc >= $start::DATE AND a.day_utc < $split::DATE
)
SELECT page_id,delta,first(recent_day ORDER BY day_gain DESC,recent_day) AS peak_gain_day,
       max(day_gain) AS peak_gain,delta-max(day_gain) AS remainder
FROM leaders JOIN day_pairs USING(page_id)
GROUP BY page_id,delta ORDER BY delta DESC,page_id
