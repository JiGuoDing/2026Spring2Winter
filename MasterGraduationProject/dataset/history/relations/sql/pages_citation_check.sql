WITH requested AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,
           unnest($moments::TIMESTAMP[]) AS change_at,
           unnest($directions::VARCHAR[]) AS direction
), sequence AS (
    SELECT page_id,rev,ts,parent_refs,child_refs,
           lead(rev) OVER w AS next_rev,lead(ts) OVER w AS next_at,lead(parent) OVER w AS next_parent,
           lead(parent_refs) OVER w AS next_before,lead(child_refs) OVER w AS next_after
    FROM pairs WHERE ts >= $start::DATE AND ts < $stop::DATE
    WINDOW w AS (PARTITION BY page_id ORDER BY ts,rev)
), checked AS (
    SELECT r.*,v.rev,v.next_rev,v.next_at,v.next_after,
           CASE WHEN v.next_rev IS NULL THEN 'no_later_revision'
                WHEN v.next_parent IS DISTINCT FROM v.rev THEN 'unlinked'
                WHEN v.next_before IS DISTINCT FROM v.child_refs OR v.next_after IS NULL THEN 'unverified'
                WHEN (v.child_refs>0)=(v.next_after>0) THEN 'retained'
                ELSE 'reversed' END AS outcome
    FROM requested r JOIN sequence v ON v.page_id=r.page_id AND v.ts=r.change_at
      AND ((r.direction='gained' AND v.parent_refs=0 AND v.child_refs>0)
        OR (r.direction='lost' AND v.parent_refs>0 AND v.child_refs=0))
)
SELECT list_position,page_id,change_at,direction,rev,next_at,next_rev,
       CASE WHEN outcome IN ('retained','reversed') THEN next_after END AS next_refs,outcome
FROM checked ORDER BY list_position
