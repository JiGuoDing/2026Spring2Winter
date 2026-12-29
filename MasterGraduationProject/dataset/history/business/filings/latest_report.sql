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
SELECT cik,symbol,period,accession,ready,held FROM visible WHERE recency=1 ORDER BY cik
