WITH ranked AS (
 SELECT generate_subscripts($ids::BIGINT[],1) AS position,unnest($ids::BIGINT[]) AS page_id
), channels AS (
 SELECT page_id,client,count(DISTINCT day_utc) AS observed,
        sum(visits) FILTER (WHERE day_utc<$start::DATE+7) AS prior_visits,
        sum(visits) FILTER (WHERE day_utc>=$start::DATE+7) AS recent_visits
 FROM web SEMI JOIN ranked USING(page_id)
 WHERE ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$stop::DATE
   AND client IN ('desktop','mobile-web')
 GROUP BY page_id,client
)
SELECT position,ranked.page_id,channel,coalesce(observed,0) AS observed_days,
       prior_visits,recent_visits,
       CASE WHEN observed=14 THEN recent_visits-prior_visits END AS change_if_complete
FROM ranked CROSS JOIN (VALUES ('desktop'),('mobile-web')) AS names(channel)
LEFT JOIN channels ON ranked.page_id=channels.page_id AND channel=client
ORDER BY position,channel
