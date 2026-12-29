WITH steps AS (
  SELECT a.page_id, a.nbytes - b.nbytes AS diff
  FROM edit_size a LEFT JOIN edit_size b
    ON a.parent=b.rev AND a.page_id=b.page_id AND b.ts<=a.ts AND b.ts>=$start::DATE
  WHERE a.ts>=$start::DATE AND a.ts<$stop::DATE
)
SELECT page_id, count(diff) AS observed, count(*)-count(diff) AS missing,
       sum(CASE WHEN diff IS NOT NULL THEN greatest(diff,0) END) AS additions,
       sum(diff) AS net_change
FROM steps GROUP BY page_id ORDER BY page_id
