WITH spans AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,unnest($beginnings::DATE[]) AS beginning,
           unnest($lengths::INTEGER[]) AS days_missing
), groups_in_window AS (
    SELECT * FROM spans WHERE beginning >= $start::DATE AND beginning+days_missing <= $stop::DATE
), activity AS (
    SELECT s.list_position,count(e.rev) AS edits,count(DISTINCT e.ts::DATE) AS edited_days
    FROM groups_in_window s LEFT JOIN edits e
      ON s.page_id=e.page_id AND e.ts>=s.beginning AND e.ts<s.beginning+s.days_missing
    GROUP BY s.list_position
)
SELECT s.list_position,s.page_id,s.beginning,s.beginning+s.days_missing-1 AS last_day,
       count(*) FILTER (WHERE c.state='other_id') AS other_id_days,
       count(*) FILTER (WHERE c.state='other_title') AS other_title_days,
       count(*) FILTER (WHERE c.state='missing_id_only') AS missing_id_days,
       count(*) FILTER (WHERE c.state='no_row') AS no_row_days,
       a.edited_days,a.edits
FROM groups_in_window s JOIN cells c
  ON s.page_id=c.page_id AND s.beginning<=c.day_utc AND c.day_utc<s.beginning+s.days_missing
JOIN activity a ON s.list_position=a.list_position
GROUP BY s.list_position,s.page_id,s.beginning,s.days_missing,a.edited_days,a.edits
ORDER BY s.list_position
