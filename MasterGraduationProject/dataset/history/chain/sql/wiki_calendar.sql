WITH requested AS (
    SELECT unnest($page_ids::BIGINT[]) AS page_id,
           generate_subscripts($page_ids::BIGINT[], 1) AS list_position
)
SELECT r.list_position,r.page_id,t.day_utc,
       CASE WHEN t.day_utc < $split::DATE THEN 'prior' ELSE 'recent' END AS period,
       t.visits
FROM requested r JOIN traffic t USING (page_id)
WHERE $start::DATE <= t.day_utc AND t.day_utc < $stop::DATE
ORDER BY r.list_position,t.day_utc
