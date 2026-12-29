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
)
SELECT page_id, delta, revisions
FROM growth JOIN changes USING (page_id) JOIN sources USING (page_id)
WHERE revisions >= $min_edits AND ref_count = 0
ORDER BY delta DESC, page_id LIMIT $k
