WITH visible AS (
    SELECT f.accession,f.cik,f.period,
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
    SELECT r.pos,v.cik,v.accession,v.period,v.held
    FROM requested r JOIN visible v ON v.cik=r.ids[1] AND v.accession=r.ids[2]
), amounts AS (
    SELECT m.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM matched m JOIN fact f USING(accession)
    WHERE NOT m.held AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
        AND f.start_day=m.period AND f.end_day=m.period
        AND f.tag IN ('us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent','us-gaap:Assets','us-gaap:Liabilities')
    GROUP BY m.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), balances AS (
    SELECT m.pos,m.cik,m.accession,
           max(usd) FILTER (WHERE tag='us-gaap:AssetsCurrent')
             - max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS capital,
           max(usd) FILTER (WHERE tag='us-gaap:Assets') AS assets,
           max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS current_liabilities,
           max(usd) FILTER (WHERE tag='us-gaap:Liabilities') AS liabilities
    FROM matched m LEFT JOIN amounts USING(accession)
    GROUP BY m.pos,m.cik,m.accession
)
SELECT cik,accession,
       CASE WHEN assets>0 THEN capital END AS capital_numerator,
       CASE WHEN assets>0 AND capital IS NOT NULL THEN assets END AS assets_denominator,
       CASE WHEN liabilities>0 THEN current_liabilities END AS current_liabilities_numerator,
       CASE WHEN liabilities>0 AND current_liabilities IS NOT NULL THEN liabilities END AS liabilities_denominator
FROM balances ORDER BY pos
