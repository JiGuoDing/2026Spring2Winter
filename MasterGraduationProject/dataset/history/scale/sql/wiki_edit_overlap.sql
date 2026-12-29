WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[], 1) AS list_position
), paired AS (
    SELECT r.list_position,r.page_id,b.day_utc AS recent_day,b.visits-a.visits AS gain
    FROM requested r JOIN traffic a USING (page_id)
    JOIN traffic b ON b.page_id=r.page_id
                  AND b.day_utc=a.day_utc+CAST($split::DATE-$start::DATE AS INTEGER)
    WHERE $start::DATE<=a.day_utc AND a.day_utc<$split::DATE
      AND $split::DATE<=b.day_utc AND b.day_utc<$stop::DATE
), edited AS (
    SELECT DISTINCT e.page_id,e.ts::DATE AS edit_day
    FROM requested r JOIN edits e USING (page_id)
    WHERE $split::DATE <= e.ts AND e.ts < $stop::DATE
)
SELECT d.list_position,d.page_id,
       count(e.edit_day) AS edited_days,
       count(e.edit_day) FILTER (WHERE d.gain>0) AS edited_positive_days,
       count(*) FILTER (WHERE e.edit_day IS NULL) AS unedited_days,
       sum(d.gain) FILTER (WHERE e.edit_day IS NOT NULL) AS edited_gain,
       sum(d.gain) FILTER (WHERE e.edit_day IS NULL) AS unedited_gain
FROM paired d LEFT JOIN edited e ON d.page_id=e.page_id AND d.recent_day=e.edit_day
GROUP BY d.list_position,d.page_id ORDER BY d.list_position
