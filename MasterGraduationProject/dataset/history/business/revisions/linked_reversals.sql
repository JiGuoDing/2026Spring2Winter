WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
), adjacent AS (
    SELECT a.page_id,a.rev AS first_rev,b.rev AS next_rev,a.ts AS first_ts,b.ts AS next_ts,
           a.db AS earlier,b.db AS later
    FROM events a JOIN events b ON a.page_id=b.page_id AND a.rev=b.parent AND a.ts<b.ts
    WHERE a.status='paired' AND b.status='paired'
)
SELECT page_id,count(*) AS adjacent_pairs,
       count(*) FILTER (WHERE earlier>0 AND later<0) AS up_down,
       count(*) FILTER (WHERE earlier<0 AND later>0) AS down_up,
       sum(CASE WHEN sign(earlier)*sign(later)=-1 THEN least(abs(earlier),abs(later)) ELSE 0 END) AS offset_bytes
FROM adjacent GROUP BY page_id ORDER BY page_id
