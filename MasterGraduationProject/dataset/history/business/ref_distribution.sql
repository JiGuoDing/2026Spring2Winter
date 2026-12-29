SELECT CASE WHEN ref_count IS NULL THEN 'unknown'
            WHEN ref_count = 0 THEN 'zero'
            WHEN ref_count < $threshold THEN 'low' ELSE 'high' END AS band,
       count(*) AS page_count
FROM pages LEFT JOIN sources USING (page_id,rev)
GROUP BY band ORDER BY band
