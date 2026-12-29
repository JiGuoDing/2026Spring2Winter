WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[], 1) AS list_position
), paired AS (
    SELECT r.page_id,b.day_utc AS recent_day,b.visits-a.visits AS gain
    FROM requested r JOIN traffic a USING (page_id)
    JOIN traffic b ON b.page_id=r.page_id
                  AND b.day_utc=a.day_utc+CAST($split::DATE-$start::DATE AS INTEGER)
    WHERE $start::DATE<=a.day_utc AND a.day_utc<$split::DATE
      AND $split::DATE<=b.day_utc AND b.day_utc<$stop::DATE
), positive AS (
    SELECT page_id,recent_day,gain,
           recent_day-CAST(row_number() OVER (PARTITION BY page_id ORDER BY recent_day) AS INTEGER) AS run_id
    FROM paired WHERE gain>0
), runs AS (
    SELECT page_id,min(recent_day) AS first_recent_day,max(recent_day) AS last_recent_day,
           count(*) AS positive_span_days,sum(gain) AS streak_gain
    FROM positive GROUP BY page_id,run_id
), longest AS (
    SELECT * FROM runs
    QUALIFY row_number() OVER (PARTITION BY page_id ORDER BY positive_span_days DESC,first_recent_day)=1
)
SELECT r.list_position,r.page_id,l.first_recent_day,l.last_recent_day,
       coalesce(l.positive_span_days,0) AS positive_span_days,coalesce(l.streak_gain,0) AS streak_gain
FROM requested r LEFT JOIN longest l USING (page_id)
ORDER BY r.list_position
