WITH requested AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,
           unnest($first_times::TIMESTAMP[]) AS first_at,
           unnest($last_times::TIMESTAMP[]) AS last_at
), neighbors AS (
    SELECT *,first_at::DATE-1 AS before_day,last_at::DATE+1 AS after_day
    FROM requested
)
SELECT n.list_position,n.page_id,n.first_at,n.last_at,
       n.before_day,
       CASE WHEN n.before_day < $start::DATE THEN 'outside'
            WHEN a.day_utc IS NULL THEN 'unobserved' ELSE 'observed' END AS before_state,
       a.visits AS before_visits,
       n.after_day,
       CASE WHEN n.after_day >= $stop::DATE THEN 'outside'
            WHEN b.day_utc IS NULL THEN 'unobserved' ELSE 'observed' END AS after_state,
       b.visits AS after_visits,
       b.visits-a.visits AS signed_change
FROM neighbors n
LEFT JOIN traffic a ON a.page_id=n.page_id AND a.day_utc=n.before_day AND a.day_utc >= $start::DATE
LEFT JOIN traffic b ON b.page_id=n.page_id AND b.day_utc=n.after_day AND b.day_utc < $stop::DATE
ORDER BY n.list_position
