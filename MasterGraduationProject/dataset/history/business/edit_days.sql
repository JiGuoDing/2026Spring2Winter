WITH calendar AS (
    SELECT d::DATE AS dt FROM generate_series(
        $start::DATE, $stop::DATE - 1, INTERVAL 1 DAY
    ) AS days(d)
)
SELECT strftime(dt, '%Y-%m-%d') AS day_utc, count(DISTINCT e.page_id) AS pages_edited,
       count(e.rev) AS revisions
FROM calendar LEFT JOIN edits e ON e.ts::DATE = dt
GROUP BY dt ORDER BY dt
