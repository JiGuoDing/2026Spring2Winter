SELECT target, min(page_id) AS only_page
FROM tokens WHERE kind='category' GROUP BY target HAVING count(DISTINCT page_id)=1
ORDER BY target LIMIT $k
