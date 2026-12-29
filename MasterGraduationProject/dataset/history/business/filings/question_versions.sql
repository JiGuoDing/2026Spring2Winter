WITH visible AS (
    SELECT f.accession,f.cik,f.symbol,f.period,f.ready,
           EXISTS(SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP) AS held,
           row_number() OVER (PARTITION BY cik ORDER BY period DESC,ready DESC,accession DESC) AS recency
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
)
SELECT v.cik,v.accession,v.held,v.recency=1 AS latest,count(*) AS questions,
       sum(q.ref_count) AS citations,sum(q.matched) AS located
FROM visible v JOIN question_ref q USING(accession)
GROUP BY v.cik,v.accession,v.held,v.recency ORDER BY v.cik,v.accession
