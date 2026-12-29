-- A sensor has one kept reading per hour. (Rejected ones may repeat: duplicates are a reason to reject.)
select sensor_id, observed_at, count(*) as n
from {{ source('pipeline', 'clean_readings') }}
group by sensor_id, observed_at
having count(*) > 1
