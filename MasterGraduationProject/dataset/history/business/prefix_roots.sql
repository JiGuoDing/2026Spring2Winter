SELECT p.page_id, e.rev, strftime(e.ts, '%Y-%m-%dT%H:%M:%S') AS utc_time
FROM pages p JOIN edits e USING (page_id)
WHERE starts_with(p.title, $prefix) AND e.parent = 0
  AND e.ts >= $start::DATE AND e.ts < $stop::DATE
ORDER BY e.ts, p.page_id, e.rev
