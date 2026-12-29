-- One verified row per page and date. The fourteen slots stay within each page.
WITH observations AS (
    SELECT page_id, day_utc-$start::DATE AS day_idx, visits
    FROM traffic
    WHERE day_utc >= $start::DATE AND day_utc < $stop::DATE AND ready <= $clock::TIMESTAMP
), complete AS (
    SELECT page_id,
           max(visits) FILTER (WHERE day_idx=0) AS d0,
           max(visits) FILTER (WHERE day_idx=1) AS d1,
           max(visits) FILTER (WHERE day_idx=2) AS d2,
           max(visits) FILTER (WHERE day_idx=3) AS d3,
           max(visits) FILTER (WHERE day_idx=4) AS d4,
           max(visits) FILTER (WHERE day_idx=5) AS d5,
           max(visits) FILTER (WHERE day_idx=6) AS d6,
           max(visits) FILTER (WHERE day_idx=7) AS d7,
           max(visits) FILTER (WHERE day_idx=8) AS d8,
           max(visits) FILTER (WHERE day_idx=9) AS d9,
           max(visits) FILTER (WHERE day_idx=10) AS d10,
           max(visits) FILTER (WHERE day_idx=11) AS d11,
           max(visits) FILTER (WHERE day_idx=12) AS d12,
           max(visits) FILTER (WHERE day_idx=13) AS d13
    FROM observations
    GROUP BY page_id HAVING count(*)=14
), ranked AS (
    -- lag 1..13, then earlier day. Each multiplier is lcm(1..13) / lag.
    -- The discrete median is the 46th of 91 exact integer slopes.
    SELECT page_id, list_aggregate([
             (d1-d0)*360360,(d2-d1)*360360,(d3-d2)*360360,(d4-d3)*360360,(d5-d4)*360360,(d6-d5)*360360,
             (d7-d6)*360360,(d8-d7)*360360,(d9-d8)*360360,(d10-d9)*360360,(d11-d10)*360360,(d12-d11)*360360,
             (d13-d12)*360360,
             (d2-d0)*180180,(d3-d1)*180180,(d4-d2)*180180,(d5-d3)*180180,(d6-d4)*180180,(d7-d5)*180180,
             (d8-d6)*180180,(d9-d7)*180180,(d10-d8)*180180,(d11-d9)*180180,(d12-d10)*180180,(d13-d11)*180180,
             (d3-d0)*120120,(d4-d1)*120120,(d5-d2)*120120,(d6-d3)*120120,(d7-d4)*120120,(d8-d5)*120120,
             (d9-d6)*120120,(d10-d7)*120120,(d11-d8)*120120,(d12-d9)*120120,(d13-d10)*120120,
             (d4-d0)*90090,(d5-d1)*90090,(d6-d2)*90090,(d7-d3)*90090,(d8-d4)*90090,(d9-d5)*90090,
             (d10-d6)*90090,(d11-d7)*90090,(d12-d8)*90090,(d13-d9)*90090,
             (d5-d0)*72072,(d6-d1)*72072,(d7-d2)*72072,(d8-d3)*72072,(d9-d4)*72072,(d10-d5)*72072,
             (d11-d6)*72072,(d12-d7)*72072,(d13-d8)*72072,
             (d6-d0)*60060,(d7-d1)*60060,(d8-d2)*60060,(d9-d3)*60060,(d10-d4)*60060,(d11-d5)*60060,
             (d12-d6)*60060,(d13-d7)*60060,
             (d7-d0)*51480,(d8-d1)*51480,(d9-d2)*51480,(d10-d3)*51480,(d11-d4)*51480,(d12-d5)*51480,
             (d13-d6)*51480,
             (d8-d0)*45045,(d9-d1)*45045,(d10-d2)*45045,(d11-d3)*45045,(d12-d4)*45045,(d13-d5)*45045,
             (d9-d0)*40040,(d10-d1)*40040,(d11-d2)*40040,(d12-d3)*40040,(d13-d4)*40040,
             (d10-d0)*36036,(d11-d1)*36036,(d12-d2)*36036,(d13-d3)*36036,
             (d11-d0)*32760,(d12-d1)*32760,(d13-d2)*32760,
             (d12-d0)*30030,(d13-d1)*30030,
             (d13-d0)*27720
           ],'quantile_disc',0.5) AS slope_num
    FROM complete
    ORDER BY slope_num DESC,page_id LIMIT $k
)
SELECT page_id,slope_num,360360::BIGINT AS slope_den
FROM ranked WHERE slope_num>0 ORDER BY slope_num DESC,page_id
