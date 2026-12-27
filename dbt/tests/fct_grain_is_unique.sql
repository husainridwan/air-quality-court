-- Returns any repeated (basis, sensor_id, observed_at, lead_bucket).
SELECT 
    basis, 
    sensor_id, 
    observed_at, 
    lead_bucket, 
    COUNT(*) AS n
FROM {{ ref('fct_reading_lead') }}
GROUP BY basis, sensor_id, observed_at, lead_bucket
HAVING COUNT(*) > 1