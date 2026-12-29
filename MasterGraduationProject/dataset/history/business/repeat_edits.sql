SELECT page_id, count(DISTINCT ts::DATE) AS active_days, count(*) AS revisions
FROM edits WHERE ts >= $start::DATE AND ts < $stop::DATE
GROUP BY page_id HAVING count(DISTINCT ts::DATE) >= $min_days
ORDER BY active_days DESC, revisions DESC, page_id
