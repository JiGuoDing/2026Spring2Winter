SELECT count(*) AS occurrences, count(DISTINCT page_id) AS source_pages,
       count(DISTINCT target) AS targets, count(DISTINCT (page_id,target)) AS distinct_edges
FROM tokens WHERE kind='link' AND starts_with(target,$prefix)
