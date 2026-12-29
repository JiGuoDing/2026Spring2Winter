-- A page's cohort is fixed from the complete calendar week before ranking.
-- Selection never reads the peak week or any subsequent observation.
WITH ranked AS (
    SELECT generate_subscripts($ids::BIGINT[],1) AS position,
           unnest($ids::BIGINT[]) AS page_id,unnest($dates::DATE[]) AS peak_day
), sizes AS MATERIALIZED (
    SELECT page_id,sum(visits)::BIGINT AS volume
    FROM prior_web
    WHERE page_id>0 AND client IN ('desktop','mobile-web')
      AND day_utc >= $start::DATE-7 AND day_utc < $start::DATE AND ready<=$asof
    -- Bit i is set when day i has at least one observation, including zero.
    GROUP BY page_id HAVING bit_or(1 << (day_utc-($start::DATE-7)))=127
), targets AS MATERIALIZED (
    SELECT r.*,s.volume FROM ranked r LEFT JOIN sizes s USING(page_id)
), buckets AS MATERIALIZED (
    -- At most one ID per bucket may be excluded (the target itself).
    SELECT volume,min(page_id,21) AS ids FROM sizes GROUP BY volume
), nearest AS (
    -- Each distinct distance has at least one candidate before self-exclusion.
    -- Preserve both equidistant volume levels. Ignore only strictly farther levels.
    SELECT t.position,t.page_id,t.peak_day,b.volume,abs(t.volume-b.volume) AS gap
    FROM targets t CROSS JOIN (SELECT volume FROM buckets) b
    WHERE t.volume IS NOT NULL
    QUALIFY dense_rank() OVER (PARTITION BY position ORDER BY gap)<=21
), candidates AS (
    SELECT n.*,unnest(b.ids) AS member_id
    FROM nearest n JOIN buckets b USING(volume)
), members AS MATERIALIZED (
    SELECT position,page_id,peak_day,page_id AS member_id,volume,0 AS ordinal FROM targets
    UNION ALL
    SELECT position,page_id,peak_day,member_id,volume,
           row_number() OVER (PARTITION BY position ORDER BY gap,member_id) AS ordinal
    FROM candidates WHERE member_id<>page_id QUALIFY ordinal<=20
), lookup AS (
    -- Give the optimizer a small build side even when prior volume buckets
    -- have uncertain cardinality. No page ID limit is applied to this lookup.
    SELECT list(DISTINCT member_id) AS ids FROM members
), daily AS MATERIALIZED (
    SELECT page_id,day_utc,sum(visits) AS n
    FROM web WHERE page_id IN (SELECT unnest(ids) FROM lookup)
      AND ready<=$asof AND client IN ('desktop','mobile-web')
    GROUP BY page_id,day_utc
), series AS MATERIALIZED (
    SELECT m.position,m.page_id,m.peak_day,m.member_id,m.volume,m.ordinal,
           CASE WHEN count(d.n) FILTER (WHERE d.day_utc<m.peak_day)=7
                THEN sum(d.n) FILTER (WHERE d.day_utc<m.peak_day) END AS pre,
           CASE WHEN count(d.n) FILTER (WHERE d.day_utc>m.peak_day)=7
                THEN sum(d.n) FILTER (WHERE d.day_utc>m.peak_day) END AS post
    FROM members m LEFT JOIN daily d ON d.page_id=m.member_id AND
      (d.day_utc BETWEEN m.peak_day-7 AND m.peak_day-1 OR
       d.day_utc BETWEEN m.peak_day+8 AND m.peak_day+14)
    GROUP BY m.position,m.page_id,m.peak_day,m.member_id,m.volume,m.ordinal
), paired AS (
    SELECT s.position,s.page_id,s.peak_day,s.volume AS match_views,s.pre AS before_views,
           s.post AS second_views,p.member_id,p.ordinal,p.volume,p.pre,p.post,
           CASE WHEN s.pre>0 AND p.pre>0 THEN s.post*p.pre-p.post*s.pre END AS rate_gap
    FROM series s LEFT JOIN series p ON s.position=p.position AND p.ordinal>0
    WHERE s.ordinal=0
)
SELECT position,page_id,peak_day,match_views,before_views,second_views,
       count(member_id) AS selected,count(post-pre) AS complete,
       CASE WHEN count(post-pre)>0 THEN count(*) FILTER (WHERE post>pre) END AS peer_up,
       CASE WHEN count(post-pre)>0 THEN count(*) FILTER (WHERE post=pre) END AS peer_flat,
       CASE WHEN count(post-pre)>0 THEN count(*) FILTER (WHERE post<pre) END AS peer_down,
       count(rate_gap) AS comparable,
       CASE WHEN count(rate_gap)>0 THEN count(*) FILTER (WHERE rate_gap>0) END AS ahead,
       CASE WHEN count(rate_gap)>0 THEN count(*) FILTER (WHERE rate_gap=0) END AS tied,
       CASE WHEN count(rate_gap)>0 THEN count(*) FILTER (WHERE rate_gap<0) END AS behind,
       coalesce(list(member_id ORDER BY ordinal) FILTER (WHERE member_id IS NOT NULL),[]) AS peer_ids,
       coalesce(list(volume ORDER BY ordinal) FILTER (WHERE member_id IS NOT NULL),[]) AS peer_match,
       coalesce(list(pre ORDER BY ordinal) FILTER (WHERE member_id IS NOT NULL),[]) AS peer_before,
       coalesce(list(post ORDER BY ordinal) FILTER (WHERE member_id IS NOT NULL),[]) AS peer_second
FROM paired GROUP BY position,page_id,peak_day,match_views,before_views,second_views
ORDER BY position
