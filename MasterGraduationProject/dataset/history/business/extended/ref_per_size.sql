SELECT CASE WHEN p.nbytes<$min_bytes THEN 'short' ELSE 'long' END AS size_group,
       count(*) AS pages, count(s.ref_count) AS known_pages, sum(s.ref_count) AS marks,
       sum(p.nbytes) FILTER (WHERE s.ref_count IS NOT NULL) AS known_bytes
FROM pages p LEFT JOIN sources s USING(page_id,rev)
GROUP BY size_group ORDER BY size_group
