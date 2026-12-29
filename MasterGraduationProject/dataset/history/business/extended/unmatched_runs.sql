WITH gaps AS (
    SELECT page_id,day_utc,
           day_utc - CAST(row_number() OVER (PARTITION BY page_id ORDER BY day_utc) AS INTEGER) AS group_key
    FROM cells WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE AND exact_visits IS NULL
), runs AS (
    SELECT page_id,min(day_utc) AS beginning,count(*) AS span FROM gaps GROUP BY page_id,group_key
)
SELECT page_id, strftime(beginning,'%Y-%m-%d') AS start_day,span
FROM runs WHERE span>=$min_days ORDER BY span DESC,page_id,beginning LIMIT $k
