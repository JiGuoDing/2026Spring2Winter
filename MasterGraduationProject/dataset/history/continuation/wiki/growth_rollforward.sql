-- The previous subscription supplies an ordered list. Re-rank all eligible
-- members of the same scope, including pages absent from that earlier ranking.
WITH requested AS (
    SELECT generate_subscripts($page_ids::BIGINT[], 1) AS list_position,
           unnest($page_ids::BIGINT[]) AS page_id, unnest($old_deltas::HUGEINT[]) AS old_delta
), current_totals AS (
    SELECT page_id, sum(visits) FILTER (WHERE day_utc >= $split::DATE)
                  - sum(visits) FILTER (WHERE day_utc < $split::DATE) AS new_delta
    FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
    GROUP BY page_id HAVING count(DISTINCT day_utc) = $stop::DATE - $start::DATE
), ranked AS (
    SELECT *, row_number() OVER (ORDER BY new_delta DESC, page_id) AS new_rank FROM current_totals
), cutoff AS (
    SELECT count(*) AS eligible_count, max(page_id) FILTER (WHERE new_rank=$k) AS cutoff_page_id,
           max(new_delta) FILTER (WHERE new_rank=$k) AS cutoff_delta FROM ranked
), boundary_days AS (
    SELECT page_id, max(visits) FILTER (WHERE day_utc=$start::DATE-1) AS dropped_visits,
           max(visits) FILTER (WHERE day_utc=$split::DATE-1) AS crossed_visits,
           max(visits) FILTER (WHERE day_utc=$stop::DATE-1) AS added_visits
    FROM traffic SEMI JOIN requested USING(page_id)
    WHERE day_utc IN ($start::DATE-1,$split::DATE-1,$stop::DATE-1) GROUP BY page_id
)
SELECT r.list_position,r.page_id,r.old_delta,b.dropped_visits,b.crossed_visits,b.added_visits,
       b.dropped_visits::HUGEINT - 2::HUGEINT*b.crossed_visits + b.added_visits AS delta_change,
       s.new_delta,s.new_rank,t.eligible_count,t.cutoff_page_id,t.cutoff_delta,
       CASE WHEN b.added_visits IS NULL THEN 'missing_new_day'
            WHEN s.new_rank <= $k THEN 'retained' ELSE 'below_cut' END AS outcome
FROM requested r CROSS JOIN cutoff t LEFT JOIN boundary_days b USING(page_id)
LEFT JOIN ranked s USING(page_id) ORDER BY r.list_position
