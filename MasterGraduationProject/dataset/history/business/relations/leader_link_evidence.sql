WITH totals AS (
    SELECT page_id,sum(visits) FILTER (WHERE day_utc >= $split::DATE)
           -sum(visits) FILTER (WHERE day_utc < $split::DATE) AS delta
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc)=$stop::DATE-$start::DATE
), leaders AS (SELECT * FROM totals ORDER BY delta DESC,page_id LIMIT $k),
links AS (SELECT DISTINCT page_id,target FROM tokens WHERE kind='link')
SELECT l.page_id,l.delta,CASE WHEN s.parsed='ok' THEN count(e.target) END AS names,
       CASE WHEN s.parsed='ok' THEN count(p.page_id) END AS other_local_pages
FROM leaders l LEFT JOIN sources s USING(page_id) LEFT JOIN links e USING(page_id)
LEFT JOIN pages p ON p.title=e.target AND p.page_id<>l.page_id
GROUP BY l.page_id,l.delta,s.parsed ORDER BY l.delta DESC,l.page_id
