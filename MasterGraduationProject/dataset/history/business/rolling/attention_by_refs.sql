WITH observed AS (
 SELECT page_id,sum(visits) AS n FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
 GROUP BY page_id HAVING count(*)=$stop::DATE-$start::DATE
), labeled AS (
 SELECT o.page_id, o.n, CASE WHEN s.ref_count IS NULL THEN 'unknown'
 WHEN s.ref_count=0 THEN 'zero' WHEN s.ref_count<$threshold THEN 'low' ELSE 'high' END AS band
 FROM observed o LEFT JOIN sources s USING(page_id)
)
SELECT band,count(*) AS pages,sum(n) AS visits FROM labeled GROUP BY band ORDER BY band
