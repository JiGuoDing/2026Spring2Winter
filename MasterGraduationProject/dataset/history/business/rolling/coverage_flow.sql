WITH observed AS (
 SELECT p.page_id,count(t.day_utc) FILTER (WHERE t.day_utc<$split::DATE) AS earlier,
        count(t.day_utc) FILTER (WHERE t.day_utc>=$split::DATE) AS later
 FROM pages p LEFT JOIN traffic t ON p.page_id=t.page_id
 AND t.day_utc >= $start::DATE AND t.day_utc < $stop::DATE GROUP BY p.page_id
)
SELECT earlier,later,count(*) AS pages FROM observed GROUP BY earlier,later ORDER BY earlier,later
