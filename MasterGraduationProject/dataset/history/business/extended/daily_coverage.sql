SELECT strftime(day_utc,'%Y-%m-%d') AS day,state,count(*) AS pages,
       sum(exact_visits) AS exact_total, sum(unnumbered) AS no_id_total
FROM cells WHERE day_utc>=$start::DATE AND day_utc<$stop::DATE
GROUP BY day_utc,state ORDER BY day_utc,state
