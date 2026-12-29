WITH members AS (
    SELECT DISTINCT page_id,target FROM tokens WHERE kind='category'
), labeled AS (
    SELECT *,count(*) OVER (PARTITION BY page_id) AS multiplicity FROM members
)
SELECT target,count(*) AS members,countif(multiplicity=1) AS exclusive_members
FROM labeled GROUP BY target HAVING count(*) >= $min_members
ORDER BY exclusive_members DESC,members DESC,target LIMIT $k
