WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), leaders AS (
    SELECT * FROM changes ORDER BY delta DESC,page_id LIMIT $k
), inbound AS (
    SELECT DISTINCT p.page_id,t.page_id AS origin
    FROM tokens t JOIN pages p ON t.target=p.title
    WHERE t.kind='link' AND t.page_id<>p.page_id
)
SELECT l.page_id,l.delta,count(i.origin) AS observed_origins,count(c.page_id) AS comparable,
       sum(c.recent_visits) AS source_visits
FROM leaders l LEFT JOIN inbound i USING(page_id) LEFT JOIN changes c ON c.page_id=i.origin
GROUP BY l.page_id,l.delta ORDER BY l.delta DESC,l.page_id
