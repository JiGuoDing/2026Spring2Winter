WITH visible AS (
    SELECT f.accession,f.cik,f.symbol,f.period,f.ready,
           EXISTS(SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP) AS held,
           row_number() OVER (PARTITION BY cik ORDER BY period DESC,ready DESC,accession DESC) AS recency
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), amounts AS (
    SELECT v.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM visible v JOIN fact f USING(accession)
    WHERE NOT v.held AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
        AND f.start_day=v.period AND f.end_day=v.period
        AND f.tag IN ('us-gaap:Assets','us-gaap:Liabilities','us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')
    GROUP BY v.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), statements AS (
    SELECT v.cik,v.symbol,v.period,v.accession,v.held,v.recency,
        max(usd) FILTER (WHERE tag='us-gaap:Assets') AS assets,
        max(usd) FILTER (WHERE tag='us-gaap:Liabilities') AS liabilities,
        max(usd) FILTER (WHERE tag='us-gaap:AssetsCurrent') AS current_assets,
        max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS current_liabilities
    FROM visible v LEFT JOIN amounts USING(accession)
    GROUP BY v.cik,v.symbol,v.period,v.accession,v.held,v.recency
), ranked AS (
    SELECT *,current_assets-current_liabilities AS working_capital FROM statements
    WHERE period=$report_day::DATE AND current_assets IS NOT NULL AND current_liabilities IS NOT NULL
    ORDER BY working_capital DESC,cik LIMIT $k
)
SELECT r.cik,r.accession,r.working_capital,r.assets,r.liabilities,
       count(q.qid) AS questions_on_report
FROM ranked r LEFT JOIN question_ref q USING(accession)
GROUP BY r.cik,r.accession,r.working_capital,r.assets,r.liabilities
ORDER BY r.working_capital DESC,r.cik
