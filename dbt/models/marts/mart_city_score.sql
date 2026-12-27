-- TODO from {{ ref('fct_reading_lead') }}:
-- city_id, basis, lead_bucket, n_readings, n_sensors, mae, bias, rmse,
-- enough = n_readings at least {{ var('min_readings') }}
SELECT 
    city_id,
    basis,
    lead_bucket,
    COUNT(*) AS n_readings,
    COUNT(DISTINCT sensor_id) AS n_sensors,
    AVG(abs_error) AS mae,
    AVG(error) AS bias, 
    SQRT(AVG(squared_error)) AS rmse,
    CASE WHEN COUNT(*) >= {{ var('min_readings') }} THEN TRUE ELSE FALSE END AS enough
FROM {{ ref('fct_reading_lead') }}
GROUP BY city_id, basis, lead_bucket