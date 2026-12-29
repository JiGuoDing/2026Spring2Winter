WITH totals AS (
 SELECT page_id, sum(visits) FILTER (WHERE day_utc < $split::DATE) AS prior_n,
        sum(visits) FILTER (WHERE day_utc >= $split::DATE) AS recent_n
 FROM traffic WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE
 GROUP BY page_id HAVING count(*) = $stop::DATE - $start::DATE
), ranked AS (
 SELECT page_id, row_number() OVER (ORDER BY prior_n DESC,page_id) AS before_rank,
        row_number() OVER (ORDER BY recent_n DESC,page_id) AS after_rank FROM totals
)
SELECT page_id,before_rank,after_rank FROM ranked
WHERE (before_rank <= $k) <> (after_rank <= $k)
ORDER BY page_id
