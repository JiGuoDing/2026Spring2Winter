WITH members AS (SELECT DISTINCT page_id,target FROM tokens WHERE kind='category')
SELECT a.target AS first_category,b.target AS second_category,count(*) AS shared
FROM members a JOIN members b USING(page_id) WHERE a.target<b.target
GROUP BY a.target,b.target HAVING count(*) >= $min_members
ORDER BY shared DESC,first_category,second_category LIMIT $k
