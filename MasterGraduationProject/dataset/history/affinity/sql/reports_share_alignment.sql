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
    SELECT generate_subscripts($pairs::VARCHAR[][],1) AS pos,unnest($pairs::VARCHAR[][]) AS key
), matched AS (
    SELECT r.pos,a.cik,a.accession AS cur,b.accession AS prev,r.key[4]::INTEGER AS direction
    FROM requested r JOIN visible a ON a.cik=r.key[1] AND a.period=r.key[2]::DATE
                     JOIN visible b ON b.cik=r.key[1] AND b.period=r.key[3]::DATE
), amounts AS (
    SELECT v.accession,f.tag,min(try_cast(f.scaled AS HUGEINT)) AS usd
    FROM visible v JOIN fact f USING(accession)
    WHERE v.accession IN (SELECT cur FROM matched UNION ALL SELECT prev FROM matched)
      AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
      AND f.start_day=v.period AND f.end_day=v.period
      AND f.tag IN ('us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')
    GROUP BY v.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
), balances AS (
    SELECT accession,max(usd) FILTER (WHERE tag='us-gaap:AssetsCurrent') AS ca,
           max(usd) FILTER (WHERE tag='us-gaap:LiabilitiesCurrent') AS cl
    FROM amounts GROUP BY accession
), pairs AS (
    SELECT m.*,a.ca AS current_assets,a.cl AS current_debt,b.ca AS prior_assets,b.cl AS prior_debt
    FROM matched m LEFT JOIN balances a ON a.accession=m.cur
                   LEFT JOIN balances b ON b.accession=m.prev
), changes AS (
    SELECT *,CASE WHEN current_debt>0 AND prior_debt>0
        THEN current_assets*prior_debt-prior_assets*current_debt END AS change_numerator
    FROM pairs
)
SELECT pos AS list_position,cik,cur AS latest_accession,prev AS prior_accession,
       change_numerator,CASE WHEN change_numerator IS NOT NULL THEN current_debt*prior_debt END AS common_denominator,
       CASE WHEN change_numerator IS NULL THEN NULL
            WHEN direction=0 AND change_numerator=0 THEN 'both_flat'
            WHEN direction=0 THEN 'share_flat'
            WHEN change_numerator=0 THEN 'ratio_flat'
            WHEN sign(change_numerator)=direction THEN 'same_direction'
            ELSE 'opposite_direction' END AS alignment
FROM changes ORDER BY pos
