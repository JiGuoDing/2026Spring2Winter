WITH visible AS (
    SELECT f.accession,f.cik,f.symbol,f.period,f.ready,
           EXISTS(SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP) AS held,
           row_number() OVER (PARTITION BY cik ORDER BY period DESC,ready DESC,accession DESC) AS recency
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), notices AS (
    SELECT ready,'annual' AS kind,cik FROM visible
    UNION ALL
    SELECT a.ready,'amendment',v.cik FROM amendment a JOIN visible v ON v.accession=a.original
    WHERE a.ready<=$clock::TIMESTAMP
)
SELECT ready,kind,count(*) AS notices,count(DISTINCT cik) AS companies
FROM notices WHERE ready>$clock::TIMESTAMP-($days::INTEGER*INTERVAL '1 day')
GROUP BY ready,kind ORDER BY ready,kind
