WITH visible AS (
    SELECT f.cik,f.accession,f.period,EXISTS(
        SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP
    ) AS held
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
          AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos,unnest($reports::VARCHAR[][]) AS key
), matched AS (
    SELECT r.pos,v.* FROM requested r JOIN visible v
    ON v.cik=r.key[1] AND v.accession=r.key[2]
), eligible AS (
    SELECT m.accession,x.tag,x.start_day,x.status,x.scaled
    FROM matched m JOIN fact x USING(accession)
    WHERE NOT m.held AND NOT x.has_dimensions AND x.span='duration' AND x.unit='iso4217:USD'
      AND x.end_day=m.period AND x.end_day-x.start_day+1 IN (364,365,366,371)
      AND x.tag IN ('us-gaap:NetCashProvidedByUsedInOperatingActivities',
                    'us-gaap:NetCashProvidedByUsedInInvestingActivities',
                    'us-gaap:NetCashProvidedByUsedInFinancingActivities')
), annual AS (
    SELECT accession,min(start_day) AS annual_start
    FROM eligible GROUP BY accession HAVING count(DISTINCT start_day)=1
), amounts AS (
    SELECT e.accession,e.tag,min(try_cast(e.scaled AS HUGEINT)) AS usd
    FROM eligible e JOIN annual USING(accession)
    GROUP BY e.accession,e.tag
    HAVING count(*)=count(*) FILTER (WHERE e.status='parsed' AND regexp_full_match(e.scaled,'-?[0-9]{1,17}'))
       AND count(DISTINCT try_cast(e.scaled AS HUGEINT))=1
), activity AS (
    SELECT m.pos,m.cik,m.accession,m.held,a.annual_start,
      max(usd) FILTER (WHERE tag='us-gaap:NetCashProvidedByUsedInOperatingActivities') AS operating,
      max(usd) FILTER (WHERE tag='us-gaap:NetCashProvidedByUsedInInvestingActivities') AS investing,
      max(usd) FILTER (WHERE tag='us-gaap:NetCashProvidedByUsedInFinancingActivities') AS financing
    FROM matched m LEFT JOIN annual a USING(accession) LEFT JOIN amounts USING(accession)
    GROUP BY m.pos,m.cik,m.accession,m.held,a.annual_start
)
SELECT pos AS list_position,cik,accession,annual_start,operating AS operating_usd,
       investing AS investing_usd,financing AS financing_usd,
       operating+investing AS before_financing_usd,
       operating+investing+financing AS three_activity_sum_usd,
       CASE WHEN held THEN 'pending_correction'
            WHEN operating+investing+financing IS NULL THEN 'incomplete'
            ELSE 'complete' END AS availability
FROM activity ORDER BY pos
