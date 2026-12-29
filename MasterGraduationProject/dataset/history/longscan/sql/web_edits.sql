WITH ranked AS (
 SELECT generate_subscripts($ids::BIGINT[],1) AS position,unnest($ids::BIGINT[]) AS page_id
), revisions AS (
 SELECT page_id,rev,ts FROM edits SEMI JOIN ranked USING(page_id)
 WHERE ts>=$start::DATE AND ts<$stop::DATE AND ts<$asof::TIMESTAMP
   AND entity='revision' AND ns=0 AND rev>0
)
SELECT position,page_id,
       count(DISTINCT rev) FILTER (WHERE ts<$start::DATE+7) AS prior_revisions,
       count(DISTINCT rev) FILTER (WHERE ts>=$start::DATE+7) AS recent_revisions,
       count(DISTINCT ts::DATE) FILTER (WHERE ts>=$start::DATE+7) AS recent_edit_days,
       max(ts) FILTER (WHERE ts>=$start::DATE+7) AS last_recent_utc
FROM ranked LEFT JOIN revisions USING(page_id)
GROUP BY position,page_id ORDER BY position
