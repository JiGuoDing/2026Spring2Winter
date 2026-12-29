-- The certified monthly partitions contain unique positive revision IDs.
-- 377580 is lcm(28,29,30,31), so monthly day fractions compare exactly.
WITH monthly AS (
    SELECT page_id,date_trunc('month',ts) AS m,
           count(DISTINCT ts::DATE) AS days_active,count(*) AS revisions
    FROM events
    WHERE ts >= $start::DATE AND ts < $stop::DATE AND ts < $asof::TIMESTAMP
      AND entity='revision' AND ns=0 AND page_id>0 AND rev>0
    GROUP BY page_id,m
)
SELECT page_id,min((days_active*377580)//day(last_day(m))) AS floor_num,
       377580::BIGINT AS floor_den,sum(days_active)::BIGINT AS active_days,
       sum(revisions)::BIGINT AS revisions
FROM monthly GROUP BY page_id
HAVING count(*)=date_diff('month',$start::DATE,$stop::DATE)
ORDER BY floor_num DESC,active_days DESC,revisions DESC,page_id
LIMIT 20
