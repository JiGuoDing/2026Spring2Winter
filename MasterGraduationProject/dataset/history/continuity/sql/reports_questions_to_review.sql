WITH visible AS (
    SELECT f.accession,f.cik,f.period
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos,unnest($reports::VARCHAR[][]) AS ids
)
SELECT r.pos AS review_position,v.cik,v.accession,v.period,q.qid,
       q.ref_count AS citations,q.matched AS located,q.answer_state
FROM requested r JOIN visible v ON v.cik=r.ids[1] AND v.accession=r.ids[2]
JOIN question_ref q ON q.accession=v.accession
ORDER BY r.pos,q.qid
