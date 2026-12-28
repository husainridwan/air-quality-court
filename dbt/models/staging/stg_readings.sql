SELECT sensor_id, city_id, kind, observed_at, value, status
FROM {{ source('pipeline', 'clean_readings') }}
UNION ALL
SELECT sensor_id, city_id, kind, observed_at, value, status
FROM {{ source('pipeline', 'rejected_readings') }}
