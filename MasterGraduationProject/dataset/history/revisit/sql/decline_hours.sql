-- The same two middle dates used for the daily baseline determine hourly values.
WITH ordered AS (
 SELECT generate_subscripts($ids,1) AS pos,unnest($ids) AS page_id
), raw AS MATERIALIZED (
 SELECT pos,page_id,day_utc,visits,hour_code FROM web JOIN ordered USING(page_id)
 WHERE page_id IN (SELECT unnest($ids)) AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE AND day_utc<$start::DATE+35
), selection AS (
 SELECT pos,day_utc,isodow(day_utc) AS dow,day_utc>=$start::DATE+28 AS is_recent,
        row_number() OVER(PARTITION BY pos,isodow(day_utc),day_utc>=$start::DATE+28
                          ORDER BY sum(visits),day_utc) AS rn
 FROM raw GROUP BY pos,day_utc
), decoded AS (
 SELECT pos,dow,is_recent,ascii(unnest(regexp_extract_all(hour_code,'[A-X]')))-65 AS hr,
        unnest(regexp_extract_all(hour_code,'[0-9]+'))::BIGINT AS n
 FROM raw JOIN selection USING(pos,day_utc) WHERE is_recent OR rn IN (2,3)
), hours AS (
 SELECT pos,dow,hr,sum(CASE WHEN is_recent THEN -2*n ELSE n END) AS diff
 FROM decoded GROUP BY pos,dow,hr
), filled AS (
 SELECT pos,page_id,dow,hr,coalesce(diff,0) AS loss
 FROM ordered CROSS JOIN range(1,8) AS dates(dow) CROSS JOIN range(24) AS clock(hr)
 LEFT JOIN hours USING(pos,dow,hr)
), run AS (
 SELECT *,sum(loss) OVER(PARTITION BY pos,dow ORDER BY hr ROWS BETWEEN CURRENT ROW AND 2 FOLLOWING) AS span_loss
 FROM filled
), stats AS (
 SELECT pos,page_id,sum(greatest(loss,0)) AS gross,sum(greatest(-loss,0)) AS gains,
        count(*) FILTER(loss>0) AS below_hours,
        first(dow ORDER BY span_loss DESC,dow,hr) FILTER(hr<22) AS first_day,
        first(hr ORDER BY span_loss DESC,dow,hr) FILTER(hr<22) AS first_hour,
        max(span_loss) FILTER(hr<22) AS worst_loss
 FROM run GROUP BY pos,page_id
)
SELECT pos,page_id,gross AS twice_gross_loss,gains AS twice_gross_gain,gross-gains AS twice_net,
       below_hours,$start::DATE+27+first_day::INT AS date_utc,first_hour,worst_loss AS twice_block_loss
FROM stats ORDER BY pos
