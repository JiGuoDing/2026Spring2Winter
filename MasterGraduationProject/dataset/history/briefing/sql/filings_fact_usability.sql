WITH visible AS (
    SELECT f.cik,f.accession,f.period,
           EXISTS (SELECT 1 FROM amendment a WHERE a.original=f.accession AND a.ready<=$clock::TIMESTAMP) AS held
    FROM filing f
    WHERE f.ready<=$clock::TIMESTAMP AND EXISTS (
        SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
          AND p.valid_from<=$clock::TIMESTAMP AND p.valid_until>$clock::TIMESTAMP
    )
), requested AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos,unnest($reports::VARCHAR[][]) AS key
), documents AS (
    SELECT r.pos,v.* FROM requested r JOIN visible v ON v.cik=r.key[1] AND v.accession=r.key[2]
), facts AS (
    SELECT d.pos,f.tag,f.span,f.ordinal,f.context_ref,f.has_dimensions,p.unit_code,p.usd,p.precision_label,
           f.end_day=d.period AND f.start_day=CASE WHEN f.span='instant' THEN d.period ELSE p.year_start END AS active
    FROM documents d JOIN fact f ON d.accession=f.accession
    JOIN checked_facts p ON p.acc=f.accession AND p.ordinal=f.ordinal
    WHERE NOT d.held
), flags AS (
    SELECT *,active AND unit_code='USD' AND NOT has_dimensions AS candidate FROM facts
), names AS (
    SELECT pos,tag,span,count(*) AS observations,
           bool_or(active) AS present,
           bool_or(active AND unit_code='USD') AS dollars,
           bool_or(active) AND bool_or(NOT active) AS mixed_period,
           bool_or(has_dimensions) AND bool_or(NOT has_dimensions) AS mixed_scope,
           min(unit_code)<>max(unit_code) AS mixed_unit,
           count(*) FILTER (WHERE candidate) AS n,
           bool_or(candidate AND usd IS NULL) AS unreadable,
           min(usd) FILTER (WHERE candidate)<>max(usd) FILTER (WHERE candidate) AS conflict,
           bool_or(candidate AND precision_label IS NULL)
             OR min(precision_label) FILTER (WHERE candidate)<>max(precision_label) FILTER (WHERE candidate) AS precision_gap
    FROM flags GROUP BY pos,tag,span
), classified AS (
    SELECT *,CASE WHEN NOT present THEN 'other_period_only'
                  WHEN NOT dollars THEN 'no_current_usd'
                  WHEN n=0 THEN 'dimensional_only'
                  WHEN unreadable THEN 'unreadable'
                  WHEN conflict THEN 'conflict'
                  WHEN precision_gap THEN 'precision_mismatch'
                  ELSE 'usable' END AS state
    FROM names
), totals AS (
    SELECT pos,sum(observations)::BIGINT AS observations,count(*) AS item_count,
           count(*) FILTER (WHERE state='usable') AS usable,
           count(*) FILTER (WHERE state='other_period_only') AS other_period_only,
           count(*) FILTER (WHERE state='no_current_usd') AS no_current_usd,
           count(*) FILTER (WHERE state='dimensional_only') AS dimensional_only,
           count(*) FILTER (WHERE state='unreadable') AS unreadable,
           count(*) FILTER (WHERE state='conflict') AS conflict,
           count(*) FILTER (WHERE state='precision_mismatch') AS precision_mismatch,
           count(*) FILTER (WHERE mixed_period) AS mixed_period,
           count(*) FILTER (WHERE mixed_scope) AS mixed_scope,
           count(*) FILTER (WHERE mixed_unit) AS mixed_unit,
           count(*) FILTER (WHERE n>1 AND state='usable') AS agreeing_repeats
    FROM classified GROUP BY pos
), exceptions AS (
    SELECT f.pos,to_json(list(struct_pack(tag:=f.tag,period_kind:=f.span,reason:=c.state,
                  ordinal:=f.ordinal,context_ref:=f.context_ref,usd:=f.usd,decimals:=f.precision_label)
                  ORDER BY f.tag,f.span,f.ordinal))::VARCHAR AS review
    FROM flags f JOIN classified c USING(pos,tag,span)
    WHERE f.candidate AND c.state IN ('unreadable','conflict','precision_mismatch')
    GROUP BY f.pos
)
SELECT d.pos AS list_position,d.cik,d.accession,
       CASE WHEN d.held THEN 'pending_correction'
            WHEN t.pos IS NULL THEN 'no_standard_facts' ELSE 'available' END AS evidence,
       t.observations,t.item_count,t.usable,t.other_period_only,t.no_current_usd,t.dimensional_only,
       t.unreadable,t.conflict,t.precision_mismatch,t.mixed_period,t.mixed_scope,t.mixed_unit,t.agreeing_repeats,
       CASE WHEN t.pos IS NOT NULL THEN coalesce(e.review,'[]') END AS review
FROM documents d LEFT JOIN totals t USING(pos) LEFT JOIN exceptions e USING(pos)
ORDER BY d.pos
