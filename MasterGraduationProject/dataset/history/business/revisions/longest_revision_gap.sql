WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
), adjacent AS (
    SELECT a.page_id,a.rev AS first_rev,b.rev AS next_rev,a.ts AS first_ts,b.ts AS next_ts,
           a.db AS earlier,b.db AS later
    FROM events a JOIN events b ON a.page_id=b.page_id AND a.rev=b.parent AND a.ts<b.ts
    WHERE a.status='paired' AND b.status='paired'
)
SELECT page_id,first_rev,next_rev,date_diff('second',first_ts,next_ts) AS gap_seconds
FROM adjacent QUALIFY row_number() OVER (
    PARTITION BY page_id ORDER BY next_ts-first_ts DESC,first_ts,first_rev,next_rev
)=1 ORDER BY gap_seconds DESC,page_id LIMIT $k
