WITH stacked AS (
    SELECT
        city_id,
        sensor_id,
        observed_at,
        lead_bucket,
        'trusted' AS basis,
        AVG(ABS(error)) AS abs_error,
        AVG(error) AS error,
        AVG(POW(error, 2)) AS squared_error
    FROM {{ ref('stg_pairs') }}
    WHERE reading_status = 'trusted'
    GROUP BY city_id, sensor_id, observed_at, lead_bucket

    UNION ALL

    SELECT
        city_id,
        sensor_id,
        observed_at,
        lead_bucket,
        'all' AS basis,
        AVG(ABS(error)) AS abs_error,
        AVG(error) AS error,
        AVG(POW(error, 2)) AS squared_error
    FROM {{ ref('stg_pairs') }}
    WHERE reading_status IN ('trusted', 'suspect')
    GROUP BY city_id, sensor_id, observed_at, lead_bucket
)

SELECT *
FROM stacked