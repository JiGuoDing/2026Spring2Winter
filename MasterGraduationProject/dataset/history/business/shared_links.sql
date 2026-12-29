WITH categories AS (
    SELECT DISTINCT page_id, rev, target AS category FROM tokens WHERE kind = 'category'
), links AS (
    SELECT DISTINCT page_id, rev, target FROM tokens WHERE kind = 'link'
)
SELECT category, target, count(*) AS members
FROM categories JOIN links USING (page_id,rev)
GROUP BY category, target HAVING count(*) >= $min_members
ORDER BY members DESC, category, target LIMIT $k
