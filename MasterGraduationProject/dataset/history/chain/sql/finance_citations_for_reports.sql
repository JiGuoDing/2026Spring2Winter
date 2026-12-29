WITH visible AS (
    SELECT f.accession,f.cik,
           row_number() OVER (PARTITION BY f.cik ORDER BY f.period DESC,f.ready DESC,f.accession DESC) AS recency
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][], 1) AS pos,
           unnest($reports::VARCHAR[][]) AS ids
), matched AS (
    SELECT r.pos,v.cik,v.accession,v.recency
    FROM requested r JOIN visible v ON v.cik=r.ids[1] AND v.accession=r.ids[2]
)
SELECT m.cik,m.accession,m.recency=1 AS latest,count(q.qid) AS questions,
       coalesce(sum(q.ref_count),0) AS citations,coalesce(sum(q.matched),0) AS located
FROM matched m LEFT JOIN question_ref q USING(accession)
GROUP BY m.pos,m.cik,m.accession,m.recency ORDER BY m.pos
