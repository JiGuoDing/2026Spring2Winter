-- Pinned ranking membership. Resolve the preceding report before looking at its facts.
WITH keys AS (
    SELECT generate_subscripts($reports::VARCHAR[][],1) AS pos, unnest($reports::VARCHAR[][]) AS ids
), visible AS (
    SELECT a.cik,a.acc,a.period,a.ready,
           EXISTS (SELECT 1 FROM changes x WHERE x.cik=a.cik AND x.period=a.period
                   AND x.ready<=$clock::TIMESTAMP) AS held
    FROM annual a WHERE a.ready<=$clock::TIMESTAMP AND list_contains($members::VARCHAR[],a.cik)
    AND EXISTS (SELECT 1 FROM policy p WHERE p.tenant=$tenant AND p.scope='filings'
                AND p.valid_from<=$clock::TIMESTAMP AND $clock::TIMESTAMP<p.valid_until)
), matched AS (
    SELECT k.pos, c.cik, c.acc, c.period, c.held, p.acc AS prior_acc, p.period AS prior_period, p.held AS prior_held
    FROM keys k JOIN visible c ON c.cik=k.ids[1] AND c.acc=k.ids[2]
    LEFT JOIN visible p ON p.cik=c.cik AND p.period<c.period
    QUALIFY row_number() OVER (PARTITION BY k.pos ORDER BY p.period DESC,p.ready DESC,p.acc DESC)=1
)
SELECT m.cik,m.acc,m.prior_acc,m.prior_period,
       c.ca-p.ca,c.cl-p.cl,(c.ca-c.cl)-(p.ca-p.cl),
       c.ca-b.ca,c.cl-b.cl,(c.ca-c.cl)-(b.ca-b.cl)
FROM matched m
LEFT JOIN balances c ON c.acc=m.acc AND c.period=m.period AND NOT m.held
LEFT JOIN balances p ON p.acc=m.prior_acc AND p.period=m.prior_period AND NOT m.prior_held
LEFT JOIN balances b ON b.acc=m.acc AND b.period=m.prior_period AND NOT m.prior_held
ORDER BY m.pos
