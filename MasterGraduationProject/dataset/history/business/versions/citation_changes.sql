SELECT page_id, count(*) AS revisions, count(diff) AS paired,
       count(*) FILTER (WHERE diff>0) AS increased,
       count(*) FILTER (WHERE diff<0) AS decreased,
       count(*) FILTER (WHERE diff=0) AS unchanged,
       count(*)-count(diff) AS unknown_pairs, sum(diff) AS net_marks
FROM (
    SELECT page_id,child_refs-parent_refs AS diff FROM pairs
    WHERE ts >= $start::DATE AND ts < $stop::DATE
) GROUP BY page_id ORDER BY page_id
