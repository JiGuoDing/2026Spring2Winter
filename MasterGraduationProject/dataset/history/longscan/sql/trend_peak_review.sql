WITH listed AS (
    SELECT generate_subscripts($page_ids::BIGINT[],1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id,unnest($slope_nums::BIGINT[]) AS slope_num
), adjusted AS (
    SELECT l.list_position,l.page_id,v.day_utc,v.visits,
           360360*v.visits-l.slope_num*(v.day_utc-$start::DATE) AS score
    FROM listed l JOIN traffic v USING(page_id)
    WHERE v.day_utc >= $start::DATE AND v.day_utc < $stop::DATE AND v.ready <= $clock::TIMESTAMP
), ordered AS (
    SELECT *,list(score ORDER BY score) OVER (PARTITION BY page_id) AS scores
    FROM adjusted
    QUALIFY row_number() OVER (PARTITION BY page_id ORDER BY score DESC,day_utc)=1
), peak AS (
    SELECT list_position,page_id,day_utc,visits,score,scores[7]+scores[8] AS intercept_num
    FROM ordered WHERE len(scores)=14
)
SELECT p.list_position,p.page_id,p.day_utc,p.visits,p.intercept_num,
       2*p.score-p.intercept_num AS excess_num,720720::BIGINT AS denominator,
       count(e.rev) FILTER (WHERE e.ts::DATE=p.day_utc) AS revisions,
       CASE WHEN p.day_utc>$start::DATE
            THEN count(e.rev) FILTER (WHERE e.ts::DATE=p.day_utc-1) END AS prior_revisions
FROM peak p LEFT JOIN edits e ON e.page_id=p.page_id AND e.ts >= $start::DATE AND e.ts < $stop::DATE
                              AND e.ts <= $clock::TIMESTAMP
GROUP BY p.list_position,p.page_id,p.day_utc,p.visits,p.intercept_num,p.score
ORDER BY p.list_position
