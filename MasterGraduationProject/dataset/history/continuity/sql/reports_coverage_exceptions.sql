WITH visible AS (
    SELECT f.accession,f.cik,f.period,
           EXISTS(SELECT 1 FROM amendment a WHERE a.original=f.accession
                  AND a.ready<=$clock::TIMESTAMP) AS held
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
            AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($periods::DATE[],1) AS pos,unnest($periods::DATE[]) AS period
), candidates AS (
    SELECT r.pos,v.* FROM requested r JOIN visible v USING(period)
), usable AS (
    SELECT v.accession,f.tag
    FROM candidates v JOIN fact f USING(accession)
    WHERE NOT v.held AND NOT f.has_dimensions AND f.span='instant' AND f.unit='iso4217:USD'
      AND f.start_day=v.period AND f.end_day=v.period
      AND f.tag IN ('us-gaap:Assets','us-gaap:Liabilities','us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')
    GROUP BY v.accession,f.tag
    HAVING count(*)=count(*) FILTER (WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1
)
SELECT v.pos AS period_position,v.period,v.cik,v.accession,v.held AS pending_correction,
       count(*) FILTER (WHERE u.tag='us-gaap:Assets')>0 AS assets_usable,
       count(*) FILTER (WHERE u.tag='us-gaap:Liabilities')>0 AS liabilities_usable,
       count(*) FILTER (WHERE u.tag='us-gaap:AssetsCurrent')>0 AS current_assets_usable,
       count(*) FILTER (WHERE u.tag='us-gaap:LiabilitiesCurrent')>0 AS current_liabilities_usable
FROM candidates v LEFT JOIN usable u USING(accession)
GROUP BY v.pos,v.period,v.cik,v.accession,v.held
HAVING count(u.tag)<4
ORDER BY v.pos,v.cik,v.accession
