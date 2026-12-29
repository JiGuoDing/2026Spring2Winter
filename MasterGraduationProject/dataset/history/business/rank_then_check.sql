WITH totals AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), growth AS (
    SELECT *, recent_visits - prior_visits AS delta FROM totals
), changes AS (
    SELECT page_id, count(*) AS revisions FROM edits
    WHERE ts >= $split::DATE AND ts < $stop::DATE GROUP BY page_id
), leaders AS (
    SELECT page_id, delta FROM growth ORDER BY delta DESC, page_id LIMIT $k
)
SELECT page_id, delta, coalesce(revisions,0) AS revisions, ref_count,
       CASE WHEN coalesce(revisions,0) < $min_edits THEN 'below'
            WHEN ref_count IS NULL THEN 'unknown'
            WHEN ref_count = 0 THEN 'match' ELSE 'cited' END AS outcome
FROM leaders LEFT JOIN changes USING (page_id) LEFT JOIN sources USING (page_id)
ORDER BY delta DESC, page_id
