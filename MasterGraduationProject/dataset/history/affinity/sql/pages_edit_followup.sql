WITH first_days AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,unnest($edit_days::DATE[]) AS edit_day
), horizon AS (
    SELECT *,least(edit_day+3,$stop::DATE) AS stop_day FROM first_days WHERE edit_day >= $start::DATE
)
SELECT h.list_position,h.page_id,h.edit_day,h.stop_day-h.edit_day-1 AS days_observed,
       CASE WHEN h.stop_day>h.edit_day+1 THEN count(e.rev) END AS subsequent_edits,
       min(e.ts) AS first_subsequent_utc,
       CASE WHEN count(e.rev)>0 THEN 'edited_again'
            WHEN h.stop_day=h.edit_day+3 THEN 'none_in_two_days'
            ELSE 'right_censored' END AS followup_state
FROM horizon h LEFT JOIN edits e
  ON h.page_id=e.page_id AND e.ts>=h.edit_day+1 AND e.ts<h.stop_day
GROUP BY h.list_position,h.page_id,h.edit_day,h.stop_day ORDER BY h.list_position
