SELECT page_id, rev, nbytes
FROM pages JOIN sources USING (page_id,rev)
WHERE nbytes >= $min_bytes AND ref_count = 0
ORDER BY nbytes DESC, page_id LIMIT $k
