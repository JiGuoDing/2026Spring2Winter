WITH events AS (
    SELECT *,child_bytes-parent_bytes AS db,child_refs-parent_refs AS dr
    FROM pairs WHERE ts>=$start::DATE AND ts<$stop::DATE
), observed AS (
    SELECT a.page_id,a.rev,a.ts,min(b.ts) AS next_edit
    FROM events a LEFT JOIN events b ON a.page_id=b.page_id AND b.ts>a.ts
    GROUP BY a.page_id,a.rev,a.ts
)
SELECT ts::DATE AS edited_on,count(*) AS revisions,
    count(*) FILTER (WHERE next_edit < ts+interval '1 day') AS matched_again,
    count(*) FILTER (WHERE ts+interval '1 day'>$stop::DATE AND
        (next_edit IS NULL OR next_edit>=ts+interval '1 day')) AS censored
FROM observed GROUP BY edited_on ORDER BY edited_on
