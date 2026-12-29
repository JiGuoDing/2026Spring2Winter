WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), volumes AS (
    SELECT 'prior' AS half,page_id,prior_visits AS visits FROM changes
    UNION ALL SELECT 'recent',page_id,recent_visits FROM changes
), ranked AS (
    SELECT *,sum(visits) OVER (PARTITION BY half) AS total,
           sum(visits) OVER (PARTITION BY half ORDER BY visits DESC,page_id) AS cumulative,
           row_number() OVER (PARTITION BY half ORDER BY visits DESC,page_id) AS position
    FROM volumes
)
SELECT half,total,min(position) FILTER (WHERE 2*cumulative>=total AND total>0) AS pages_to_half
FROM ranked GROUP BY half,total ORDER BY half
