WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[], 1) AS list_position
), paired AS (
    SELECT r.list_position,r.page_id,a.day_utc AS prior_day,b.day_utc AS recent_day,
           b.visits-a.visits AS gain
    FROM requested r JOIN traffic a USING (page_id)
    JOIN traffic b ON b.page_id=r.page_id AND b.day_utc=a.day_utc+CAST($split::DATE-$start::DATE AS INTEGER)
    WHERE $start::DATE<=a.day_utc AND a.day_utc<$split::DATE
      AND $split::DATE<=b.day_utc AND b.day_utc<$stop::DATE
)
SELECT list_position,page_id,first(prior_day ORDER BY gain DESC,prior_day) AS prior_day,
       first(recent_day ORDER BY gain DESC,prior_day) AS recent_day,
       max(gain) AS peak_gain,sum(gain)-max(gain) AS remaining_gain,
       count(*) FILTER (WHERE gain>0) AS positive_days,
       count(*) FILTER (WHERE gain<0) AS negative_days
FROM paired GROUP BY list_position,page_id ORDER BY list_position
