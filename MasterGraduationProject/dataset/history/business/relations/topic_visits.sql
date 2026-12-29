WITH totals AS (
    SELECT page_id,sum(visits) AS total FROM traffic
    WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc)=$stop::DATE-$start::DATE
), members AS (SELECT DISTINCT page_id,target FROM tokens WHERE kind='category')
SELECT target,count(*) AS members,count(total) AS complete_members,sum(total) AS matched_visits
FROM members LEFT JOIN totals USING(page_id) GROUP BY target HAVING count(total)>=$min_members
ORDER BY matched_visits DESC,target LIMIT $k
