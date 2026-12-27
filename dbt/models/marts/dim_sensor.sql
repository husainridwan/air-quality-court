SELECT
    sensor_id,
    any_value(city_id) AS city_id,
    any_value(kind) AS kind,
    any_value(distance_km) AS distance_km
FROM {{ ref('stg_pairs') }}
GROUP BY sensor_id