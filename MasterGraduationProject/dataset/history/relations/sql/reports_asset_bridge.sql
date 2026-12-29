WITH visible AS (
    SELECT f.cik,f.accession,f.period
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
          AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    ) AND NOT EXISTS (
        SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($pairs::VARCHAR[][],1) AS pos,unnest($pairs::VARCHAR[][]) AS key
), matched AS (
    SELECT r.pos,a.cik,a.accession AS cur,b.accession AS prev,r.key[4]::HUGEINT AS asset_delta
    FROM requested r JOIN visible a ON a.cik=r.key[1] AND a.period=r.key[2]::DATE
                     JOIN visible b ON b.cik=r.key[1] AND b.period=r.key[3]::DATE
), liabilities AS (
    SELECT v.accession,min(try_cast(x.scaled AS HUGEINT)) AS usd
    FROM visible v JOIN fact x USING(accession)
    WHERE v.accession IN (SELECT cur FROM matched UNION ALL SELECT prev FROM matched)
      AND NOT x.has_dimensions AND x.span='instant' AND x.unit='iso4217:USD'
      AND x.start_day=v.period AND x.end_day=v.period AND x.tag='us-gaap:Liabilities'
    GROUP BY v.accession
    HAVING count(*)=count(*) FILTER (WHERE x.status='parsed' AND regexp_full_match(x.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(x.scaled AS HUGEINT))=1
), amounts AS (
    SELECT m.*,a.usd AS latest_liabilities_usd,b.usd AS prior_liabilities_usd,
           a.usd-b.usd AS liabilities_change_usd,m.asset_delta-(a.usd-b.usd) AS net_assets_change_usd
    FROM matched m LEFT JOIN liabilities a ON a.accession=m.cur
                   LEFT JOIN liabilities b ON b.accession=m.prev
)
SELECT pos AS list_position,cik,cur AS latest_accession,prev AS prior_accession,
       latest_liabilities_usd,prior_liabilities_usd,liabilities_change_usd,net_assets_change_usd,
       sign(liabilities_change_usd)*sign(net_assets_change_usd)<0 AS offset_each_other
FROM amounts ORDER BY pos
