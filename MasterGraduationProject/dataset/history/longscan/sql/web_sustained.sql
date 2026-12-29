WITH daily AS (
 SELECT page_id,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+0) AS v0,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+1) AS v1,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+2) AS v2,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+3) AS v3,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+4) AS v4,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+5) AS v5,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+6) AS v6,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+7) AS v7,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+8) AS v8,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+9) AS v9,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+10) AS v10,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+11) AS v11,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+12) AS v12,
        sum(visits) FILTER (WHERE day_utc=$start::DATE+13) AS v13
 FROM web
 WHERE page_id>0 AND client IN ('desktop','mobile-web')
   AND ready <= $asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$stop::DATE
 GROUP BY page_id
), weeks AS (
 SELECT page_id,v0+v1+v2+v3+v4+v5+v6 AS prior_visits,v7+v8+v9+v10+v11+v12+v13 AS recent_visits,
        (v7>v0)::INTEGER+(v8>v1)::INTEGER+(v9>v2)::INTEGER+(v10>v3)::INTEGER+(v11>v4)::INTEGER+(v12>v5)::INTEGER+(v13>v6)::INTEGER AS up_days
 FROM daily
)
SELECT page_id,prior_visits,recent_visits,recent_visits-prior_visits AS increase,up_days
FROM weeks
WHERE up_days>=5 AND recent_visits>prior_visits
ORDER BY increase DESC,page_id LIMIT 20
