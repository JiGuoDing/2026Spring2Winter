-- Only explicit links on the same logged ID are evidence, even at tied timestamps.
WITH ranked AS (
    SELECT generate_subscripts($ids::BIGINT[],1) AS position,unnest($ids::BIGINT[]) AS page_id
), versions AS (
    SELECT page_id,rev,ts,parent,CASE WHEN regexp_full_match(content_hash,'[0-9a-z]{31}')
           AND content_hash<>repeat('0',31) THEN content_hash END AS digest
    FROM events SEMI JOIN ranked USING(page_id)
    WHERE ts >= $start::DATE AND ts < $stop::DATE AND ts < $asof::TIMESTAMP
      AND entity='revision' AND ns=0 AND page_id>0 AND rev>0
), examined AS (
    SELECT c.page_id,c.ts,
           CASE WHEN a.rev IS NULL THEN 'no_chain'
                WHEN a.digest IS NULL OR b.digest IS NULL OR c.digest IS NULL THEN 'unknown'
                WHEN a.digest=c.digest AND b.digest<>c.digest THEN 'restored'
                ELSE 'other' END AS evidence
    FROM versions c
    LEFT JOIN versions b ON c.page_id=b.page_id AND c.parent=b.rev AND b.ts<=c.ts AND c.rev<>b.rev
    LEFT JOIN versions a ON c.page_id=a.page_id AND b.parent=a.rev AND a.ts<=b.ts
                        AND a.rev<>b.rev AND a.rev<>c.rev
)
SELECT position,page_id,count(*) AS revisions,
       countif(evidence='no_chain') AS no_chain,countif(evidence='unknown') AS unknown_digest,
       countif(evidence IN ('restored','other')) AS comparable,
       countif(evidence='restored') AS restored,max(ts) FILTER (WHERE evidence='restored') AS latest_utc
FROM ranked JOIN examined USING(page_id)
GROUP BY position,page_id ORDER BY position
