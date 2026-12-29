WITH paired AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_visits,
           sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_visits
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), changes AS (
    SELECT *, recent_visits-prior_visits AS delta FROM paired
), members AS (
    SELECT DISTINCT page_id,target FROM tokens WHERE kind='category'
), summary AS (
    SELECT target,count(*) AS comparable,sum(delta) AS net,max(delta) AS biggest,
           first(page_id ORDER BY delta DESC,page_id) AS top_id
    FROM members JOIN changes USING(page_id)
    GROUP BY target HAVING count(*)>=$min_members
)
SELECT target,comparable,net,top_id,net-biggest AS residual
FROM summary WHERE net>0 AND net<=biggest ORDER BY net DESC,target LIMIT $k
