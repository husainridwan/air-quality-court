SELECT 
    city_id, 
    sensor_id, 
    kind, 
    observed_at, 
    fetched_at, 
    lead_hours, 
    observed_value,
    forecast_value, 
    error, 
    distance_km, 
    reading_status,
    FLOOR(lead_hours / {{ var('lead_bucket_hours') }}) AS lead_bucket
FROM {{ source('pipeline', 'pairs') }}
WHERE error IS NOT NULL