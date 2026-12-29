WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), leaders AS (
    SELECT * FROM changes ORDER BY delta DESC,page_id LIMIT $k
), members AS (
    SELECT DISTINCT page_id,target FROM tokens WHERE kind='category'
), peers AS (
    SELECT DISTINCT a.page_id,b.page_id AS other
    FROM leaders JOIN members a USING(page_id)
    JOIN members b ON a.target=b.target AND a.page_id<>b.page_id
)
SELECT l.page_id,l.delta,CASE WHEN s.parsed='ok' THEN count(p.other) END AS linked_members,
       CASE WHEN s.parsed='ok' THEN count(c.page_id) END AS comparable,
       CASE WHEN s.parsed='ok' THEN count(c.page_id) FILTER (WHERE c.delta>0) END AS rising
FROM leaders l LEFT JOIN sources s USING(page_id) LEFT JOIN peers p USING(page_id)
LEFT JOIN changes c ON c.page_id=p.other
GROUP BY l.page_id,l.delta,s.parsed ORDER BY l.delta DESC,l.page_id
