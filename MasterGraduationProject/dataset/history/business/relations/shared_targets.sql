WITH edges AS (SELECT DISTINCT page_id,target FROM tokens WHERE kind='link'),
members AS (SELECT DISTINCT page_id,target AS category FROM tokens WHERE kind='category'),
scope AS (SELECT target,count(*) AS pages FROM edges GROUP BY target HAVING count(*) >= $min_members)
SELECT s.target,s.pages,count(DISTINCT m.category) AS categories
FROM scope s JOIN edges e USING(target) LEFT JOIN members m USING(page_id)
GROUP BY s.target,s.pages ORDER BY categories DESC,s.pages DESC,s.target LIMIT $k
