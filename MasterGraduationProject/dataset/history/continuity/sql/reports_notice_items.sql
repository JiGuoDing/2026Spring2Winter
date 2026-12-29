WITH visible AS (
    SELECT f.accession,f.cik,f.symbol,f.period,f.ready
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($batches::VARCHAR[][],1) AS pos,unnest($batches::VARCHAR[][]) AS ids
), notices AS (
    SELECT v.ready,'annual' AS kind,v.cik,v.symbol,v.period,
           v.accession AS original_accession,v.accession AS notice_accession
    FROM visible v
    UNION ALL
    SELECT a.ready,'amendment',v.cik,v.symbol,v.period,v.accession,a.accession
    FROM visible v JOIN amendment a ON a.original=v.accession
    WHERE a.ready<=$clock::TIMESTAMP
)
SELECT r.pos AS batch_position,n.ready,n.kind,n.cik,n.symbol,n.period,n.original_accession,
       n.notice_accession,n.ready::DATE-n.period AS days_after_period
FROM requested r JOIN notices n ON n.ready=r.ids[1]::TIMESTAMP AND n.kind=r.ids[2]
ORDER BY r.pos,n.cik,n.notice_accession
