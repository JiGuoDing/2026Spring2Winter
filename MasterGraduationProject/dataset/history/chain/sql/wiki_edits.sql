WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[], 1) AS list_position
)
SELECT r.list_position,r.page_id,
       count(e.rev) FILTER (WHERE e.ts<$split::DATE) AS prior_edits,
       count(e.rev) FILTER (WHERE e.ts>=$split::DATE) AS recent_edits,
       count(DISTINCT e.ts::DATE) AS active_days,
       min(e.ts) AS first_edit_utc,max(e.ts) AS last_edit_utc
FROM requested r LEFT JOIN edits e ON e.page_id=r.page_id
     AND e.ts >= $start::DATE AND e.ts < $stop::DATE
GROUP BY r.list_position,r.page_id ORDER BY r.list_position
