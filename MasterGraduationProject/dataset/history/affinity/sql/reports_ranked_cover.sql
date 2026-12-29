WITH visible AS (
    SELECT f.accession,f.cik,f.period
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
          AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    ) AND NOT EXISTS (
        SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos,unnest($reports::VARCHAR[][]) AS key
), matched AS (
    SELECT r.pos,v.* FROM requested r JOIN visible v
        ON v.cik=r.key[1] AND v.accession=r.key[2]
), amounts AS (
    SELECT v.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM matched v JOIN fact f USING(accession)
    WHERE NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
      AND f.start_day=v.period AND f.end_day=v.period
      AND f.tag IN ('us-gaap:CashAndCashEquivalentsAtCarryingValue','us-gaap:LiabilitiesCurrent')
    GROUP BY v.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), values_by_report AS (
    SELECT v.pos,v.cik,v.accession,
           max(usd) FILTER (WHERE tag='us-gaap:CashAndCashEquivalentsAtCarryingValue') AS cash,
           max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS due
    FROM matched v LEFT JOIN amounts USING(accession)
    GROUP BY v.pos,v.cik,v.accession
), comparable AS (
    SELECT *,row_number() OVER (ORDER BY pos) AS capital_rank
    FROM values_by_report WHERE cash>=0 AND due>0
), ranks AS (
    SELECT a.pos,a.capital_rank,1+count(*) FILTER (
      WHERE b.cash*a.due>a.cash*b.due OR (b.cash*a.due=a.cash*b.due AND b.cik<a.cik)
    ) AS cash_rank
    FROM comparable a CROSS JOIN comparable b GROUP BY a.pos,a.capital_rank
)
SELECT v.pos AS list_position,v.cik,v.accession,v.cash AS cash_usd,v.due AS current_liabilities_usd,
       r.capital_rank AS comparable_capital_rank,r.cash_rank AS cash_cover_rank,
       r.capital_rank-r.cash_rank AS positions_gained
FROM values_by_report v LEFT JOIN ranks r USING(pos)
ORDER BY v.pos
