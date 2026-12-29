WITH parent_rows AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,
           unnest($peak_days::BIGINT[]) AS peak_days,
           unnest($edited_peak_days::BIGINT[]) AS edited_peak_days
), active AS (
    SELECT page_id,count(DISTINCT ts::DATE) AS active_days
    FROM edits WHERE ts>=$start::DATE AND ts<$stop::DATE GROUP BY page_id
), compare AS (
    SELECT r.*,($stop::DATE-$start::DATE)-r.peak_days AS other_days,
           coalesce(a.active_days,0)-r.edited_peak_days AS other_edited_days
    FROM parent_rows r LEFT JOIN active a USING(page_id)
)
SELECT list_position,page_id,peak_days,edited_peak_days,other_days,other_edited_days,
       CASE WHEN other_days>0 THEN edited_peak_days*other_days-other_edited_days*peak_days END AS diff_numerator,
       CASE WHEN other_days>0 THEN peak_days*other_days END AS diff_denominator
FROM compare ORDER BY list_position
