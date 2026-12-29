SELECT target, count(DISTINCT page_id) AS members
FROM tokens WHERE kind = 'category'
GROUP BY target ORDER BY members DESC, target LIMIT $k
