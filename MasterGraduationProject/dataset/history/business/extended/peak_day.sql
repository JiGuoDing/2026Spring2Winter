WITH ordered AS (
    SELECT page_id,day_utc,visits,
           row_number() OVER (PARTITION BY page_id ORDER BY visits DESC,day_utc) AS rn,
           count(*) OVER (PARTITION BY page_id) AS days_seen
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
)
SELECT page_id,strftime(day_utc,'%Y-%m-%d') AS peak_day,visits,days_seen
FROM ordered WHERE rn=1 AND days_seen=$stop::DATE-$start::DATE
ORDER BY visits DESC,page_id LIMIT $k
