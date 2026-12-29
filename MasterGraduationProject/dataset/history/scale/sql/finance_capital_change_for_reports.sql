WITH visible AS (
    SELECT f.accession,f.cik,f.period,f.ready,
           EXISTS (SELECT 1 FROM amendment a
                   WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP) AS held
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][], 1) AS pos,
           unnest($reports::VARCHAR[][]) AS ids
), matched AS (
    SELECT r.pos,v.cik,v.accession,p.accession AS prior_accession
    FROM requested r JOIN visible v ON v.cik=r.ids[1] AND v.accession=r.ids[2]
    LEFT JOIN visible p ON p.cik=v.cik AND p.period<v.period
    QUALIFY row_number() OVER (PARTITION BY r.pos ORDER BY p.period DESC,p.ready DESC,p.accession DESC)=1
), amounts AS (
    SELECT v.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM visible v JOIN fact f USING(accession)
    WHERE v.accession IN (SELECT accession FROM matched UNION SELECT prior_accession FROM matched)
        AND NOT v.held AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
        AND f.start_day=v.period AND f.end_day=v.period
        AND f.tag IN ('us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')
    GROUP BY v.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), balances AS (
    SELECT v.accession,v.period,
           max(usd) FILTER (WHERE tag='us-gaap:AssetsCurrent') AS ca,
           max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS cl
    FROM visible v LEFT JOIN amounts USING(accession)
    GROUP BY v.accession,v.period
)
SELECT m.cik,m.accession,m.prior_accession,b.period AS prior_period,
       a.ca-b.ca AS current_assets_change,a.cl-b.cl AS current_liabilities_change,
       (a.ca-a.cl)-(b.ca-b.cl) AS working_capital_change
FROM matched m JOIN balances a ON a.accession=m.accession
LEFT JOIN balances b ON b.accession=m.prior_accession
ORDER BY m.pos
