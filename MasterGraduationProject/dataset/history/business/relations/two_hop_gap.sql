WITH edges AS (
    SELECT DISTINCT t.page_id AS a,p.page_id AS b FROM tokens t JOIN pages p ON t.target=p.title
    WHERE t.kind='link' AND t.page_id<>p.page_id
)
SELECT x.a,y.b,count(*) AS intermediaries FROM edges x JOIN edges y ON x.b=y.a
ANTI JOIN edges z ON z.a=x.a AND z.b=y.b WHERE x.a<>y.b
GROUP BY x.a,y.b ORDER BY intermediaries DESC,x.a,y.b LIMIT $k
