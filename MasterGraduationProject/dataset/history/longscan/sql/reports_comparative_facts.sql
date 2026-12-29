WITH visible AS (
    SELECT f.cik,f.accession,f.period
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
          AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos,unnest($reports::VARCHAR[][]) AS key
), candidates AS (
    SELECT r.pos,v.cik,v.accession,v.period,p.acc AS prior_accession,p.period AS prior_period,
           p.annual_start,p.available
    FROM requested r JOIN visible v ON v.cik=r.key[1] AND v.accession=r.key[2]
    LEFT JOIN annual_history p ON p.cik=v.cik AND p.period<v.period AND p.ready<=$clock::TIMESTAMP
    QUALIFY row_number() OVER (PARTITION BY r.pos ORDER BY p.period DESC,p.ready DESC,p.acc DESC)=1
), holds AS (
    SELECT DISTINCT cik,period FROM filing_corrections WHERE ready<=$clock::TIMESTAMP
), pairs AS (
    SELECT c.*,h.cik IS NOT NULL AS current_held,b.cik IS NOT NULL AS prior_held,
           CASE WHEN c.prior_accession IS NULL THEN 'no_predecessor'
                WHEN h.cik IS NOT NULL OR b.cik IS NOT NULL THEN 'pending_correction'
                WHEN NOT c.available THEN 'original_unavailable'
                ELSE 'available' END AS evidence
    FROM candidates c LEFT JOIN holds h USING(cik,period)
    LEFT JOIN holds b ON c.cik=b.cik AND c.prior_period=b.period
), sides AS (
    SELECT pos,TRUE AS comparative,accession AS acc,prior_period,annual_start FROM pairs WHERE evidence='available'
    UNION ALL
    SELECT pos,FALSE,prior_accession,prior_period,annual_start FROM pairs WHERE evidence='available'
), observations AS (
    SELECT s.pos,s.comparative,f.period_kind,f.tag,f.taxonomy,f.usd,f.precision_label
    FROM sides s JOIN consolidated_facts f ON f.acc=s.acc AND f.end_day=s.prior_period
    WHERE (f.period_kind='instant' AND f.start_day=s.prior_period)
       OR (f.period_kind='duration' AND f.start_day=s.annual_start)
), items AS (
    SELECT pos,period_kind,tag,
        count(*) FILTER (WHERE comparative) AS n_cmp,
        count(*) FILTER (WHERE NOT comparative) AS n_orig,
        min(usd) FILTER (WHERE comparative) AS cmp,
        min(usd) FILTER (WHERE NOT comparative) AS orig,
        min(taxonomy) FILTER (WHERE comparative) AS cmp_year,
        min(taxonomy) FILTER (WHERE NOT comparative) AS orig_year,
        min(precision_label) AS decimals,
        count(usd)<>count(*) AS unreadable,
        count(DISTINCT usd) FILTER (WHERE comparative)>1 OR
          count(DISTINCT usd) FILTER (WHERE NOT comparative)>1 AS conflict,
        count(precision_label)<>count(*) OR min(precision_label)<>max(precision_label) AS precision_gap,
        min(taxonomy)<>max(taxonomy) AS edition_change
    FROM observations GROUP BY pos,period_kind,tag
), classified AS (
    SELECT *,CASE WHEN n_cmp=0 THEN 'original_only'
                  WHEN n_orig=0 THEN 'comparative_only'
                  WHEN unreadable THEN 'unreadable'
                  WHEN conflict THEN 'conflict'
                  WHEN precision_gap THEN 'precision_mismatch'
                  WHEN cmp=orig THEN 'same' ELSE 'different' END AS state
    FROM items
), summary AS (
    SELECT pos,count(*) AS item_count,
           count(*) FILTER (WHERE state IN ('same','different')) AS comparable,
           count(*) FILTER (WHERE state='different') AS changed,
           count(*) FILTER (WHERE state='original_only') AS original_only,
           count(*) FILTER (WHERE state='comparative_only') AS comparative_only,
           count(*) FILTER (WHERE state='unreadable') AS unreadable,
           count(*) FILTER (WHERE state='conflict') AS conflict,
           count(*) FILTER (WHERE state='precision_mismatch') AS precision_mismatch,
           count(*) FILTER (WHERE state IN ('same','different') AND edition_change) AS different_edition,
           to_json(list(struct_pack(period_kind:=period_kind,tag:=tag,decimals:=decimals,
                                    original_edition:=orig_year,comparative_edition:=cmp_year,original_usd:=orig,
                                    comparative_usd:=cmp,difference_usd:=cmp-orig)
                        ORDER BY period_kind,tag) FILTER (WHERE state='different'))::VARCHAR AS differences
    FROM classified GROUP BY pos
)
SELECT p.pos AS list_position,p.cik,p.accession,p.prior_accession,p.prior_period,
       p.available AS prior_file_available,p.current_held,p.prior_held,
       CASE WHEN p.evidence='available' AND s.item_count IS NULL THEN 'no_eligible_facts'
            ELSE p.evidence END AS evidence,
       s.item_count,s.comparable,s.changed,s.original_only,s.comparative_only,s.unreadable,
       s.conflict,s.precision_mismatch,s.different_edition,
       CASE WHEN s.item_count IS NOT NULL THEN coalesce(s.differences,'[]') END AS differences
FROM pairs p LEFT JOIN summary s USING(pos)
ORDER BY p.pos
