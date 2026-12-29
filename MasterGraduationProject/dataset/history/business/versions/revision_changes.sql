SELECT page_id, count(*) AS revisions, count(diff) AS paired,
       count(*)-count(diff) AS unknown_pairs,
       sum(CASE WHEN diff IS NOT NULL THEN greatest(diff,0) END) AS added_bytes,
       sum(diff) AS net_bytes
FROM (
    SELECT page_id,child_bytes-parent_bytes AS diff FROM pairs
    WHERE ts >= $start::DATE AND ts < $stop::DATE
) GROUP BY page_id ORDER BY page_id
