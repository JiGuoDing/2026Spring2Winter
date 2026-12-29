WITH visible AS (
    -- Rank the entire original portfolio before joining the old list.
    SELECT f.cik,f.accession,f.period,
           EXISTS(SELECT 1 FROM amendment a WHERE a.original=f.accession
                  AND a.ready<=$clock::TIMESTAMP) AS held
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS original_rank,
           unnest($reports::VARCHAR[][]) AS ids
), original AS (
    SELECT r.original_rank,f.cik,f.accession
    FROM requested r JOIN visible f ON f.cik=r.ids[1] AND f.accession=r.ids[2]
    WHERE f.period=$report_day::DATE AND NOT f.held
), later AS (
    SELECT * FROM visible WHERE period=$next_day::DATE
), facts AS (
    SELECT l.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM later l JOIN fact f USING(accession)
    WHERE NOT l.held AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
        AND f.start_day=l.period AND f.end_day=l.period
        AND f.tag IN ('us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')
    GROUP BY l.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), balances AS (
    SELECT l.cik,
           max(f.usd) FILTER (WHERE f.tag='us-gaap:AssetsCurrent')
          -max(f.usd) FILTER (WHERE f.tag='us-gaap:LiabilitiesCurrent') AS capital
    FROM later l JOIN facts f USING(accession)
    GROUP BY l.cik
), scored AS (
    SELECT cik,capital,row_number() OVER (ORDER BY capital DESC,cik) AS next_rank
    FROM balances WHERE capital IS NOT NULL
), threshold AS (
    SELECT count(*) AS eligible_count,
           max(capital) FILTER (WHERE next_rank=$k::INTEGER) AS cutoff_usd,
           max(cik) FILTER (WHERE next_rank=$k::INTEGER) AS cutoff_cik
    FROM scored
)
SELECT o.original_rank,o.cik,o.accession AS original_accession,
       l.accession AS next_accession,s.capital AS next_capital_usd,s.next_rank,
       t.eligible_count,t.cutoff_cik,t.cutoff_usd,s.capital-t.cutoff_usd AS margin_usd,
       CASE WHEN l.accession IS NULL THEN 'no_visible_filing'
            WHEN l.held THEN 'pending_correction'
            WHEN s.capital IS NULL THEN 'missing_balance'
            WHEN s.next_rank<=$k::INTEGER THEN 'retained'
            ELSE 'below_cut' END AS outcome
FROM original o CROSS JOIN threshold t
LEFT JOIN later l ON o.cik=l.cik
LEFT JOIN scored s ON o.cik=s.cik
ORDER BY o.original_rank
