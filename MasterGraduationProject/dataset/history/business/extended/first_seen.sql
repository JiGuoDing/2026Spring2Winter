SELECT page_id, strftime(min(ts), '%Y-%m-%dT%H:%M:%S') AS first_edit_utc,
       count(*) AS edits_in_window
FROM edits WHERE ts >= $start::DATE AND ts < $stop::DATE
GROUP BY page_id ORDER BY first_edit_utc, page_id LIMIT $k
