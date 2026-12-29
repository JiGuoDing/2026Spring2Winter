WITH counts AS (
    SELECT page_id,count(*) AS n FROM edits WHERE ts >= $start::DATE AND ts < $stop::DATE GROUP BY page_id
), members AS (SELECT DISTINCT page_id,target FROM tokens WHERE kind='category')
SELECT target,count(*) AS members,count(n) AS edited_members,sum(n) AS revisions,
       max(n) AS most_on_one_page FROM members LEFT JOIN counts USING(page_id)
GROUP BY target HAVING count(n)>=$min_members ORDER BY revisions DESC,target LIMIT $k
