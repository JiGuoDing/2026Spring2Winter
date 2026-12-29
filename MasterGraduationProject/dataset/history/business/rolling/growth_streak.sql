WITH changes AS (
 SELECT page_id,day_utc,visits,
        lag(day_utc) OVER w AS prev_day,lag(visits) OVER w AS prev_n
 FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
 WINDOW w AS (PARTITION BY page_id ORDER BY day_utc)
), marked AS (
 SELECT *,sum(CASE WHEN day_utc=prev_day+1 AND visits>prev_n THEN 0 ELSE 1 END)
 OVER (PARTITION BY page_id ORDER BY day_utc) AS run_id FROM changes
), runs AS (
 SELECT page_id,min(day_utc) AS since_day,count(*) AS days_up FROM marked
 GROUP BY page_id,run_id HAVING count(*)>=2
)
SELECT page_id,strftime(since_day,'%Y-%m-%d') AS since_day,days_up FROM runs
QUALIFY row_number() OVER (PARTITION BY page_id ORDER BY days_up DESC,since_day)=1
ORDER BY days_up DESC,page_id LIMIT $k
