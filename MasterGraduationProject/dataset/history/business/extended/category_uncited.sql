WITH members AS (
    SELECT DISTINCT page_id,rev,target FROM tokens WHERE kind='category'
)
SELECT target, count(*) AS members, countif(ref_count=0) AS uncited, countif(ref_count IS NULL) AS unknown_count
FROM members JOIN sources USING (page_id,rev)
GROUP BY target HAVING count(*) >= $min_members
ORDER BY uncited DESC,members DESC,target LIMIT $k
