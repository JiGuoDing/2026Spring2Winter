WITH internal AS (
    SELECT DISTINCT t.page_id AS a,p.page_id AS b FROM tokens t JOIN pages p ON t.target=p.title
    WHERE t.kind='link' AND t.page_id<>p.page_id
)
SELECT x.a,x.b FROM internal x JOIN internal y ON x.a=y.b AND y.a=x.b
WHERE x.a<x.b ORDER BY x.a,x.b
