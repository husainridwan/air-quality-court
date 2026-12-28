WITH latest AS (
    -- the newest reading anywhere; rejected rows are left out, as one may be dated in the future
    SELECT MAX(observed_at) AS latest_at
    FROM {{ ref('stg_readings') }}
    WHERE status <> 'rejected'
),
health AS (
    SELECT
        sensor_id,
        city_id,
        kind,
        COUNT(*) AS n_readings,
        COUNT(*) / (date_diff('hour', MIN(observed_at), ANY_VALUE(latest.latest_at)) + 1) AS completeness,
        AVG(CASE WHEN status = 'trusted' THEN 1.0 ELSE 0 END) AS trusted_share,
        AVG(CASE WHEN value = 0 THEN 1.0 ELSE 0 END) AS zero_share
    FROM {{ ref('stg_readings') }}
    CROSS JOIN latest
    GROUP BY sensor_id, city_id, kind
),
trusted AS (
    SELECT sensor_id, city_id, observed_at, value
    FROM {{ ref('stg_readings') }}
    WHERE status = 'trusted'
),
per_hour AS (
    SELECT a.sensor_id, a.observed_at, abs(a.value - AVG(b.value)) AS gap
    FROM trusted AS a
    JOIN trusted AS b
        ON b.city_id = a.city_id
        AND b.observed_at = a.observed_at
        AND b.sensor_id <> a.sensor_id
    GROUP BY a.sensor_id, a.observed_at, a.value
),
peers AS (
    SELECT sensor_id, COUNT(*) AS n_compared, AVG(gap) AS peer_gap
    FROM per_hour
    GROUP BY sensor_id
)
SELECT
    health.*,
    COALESCE(peers.n_compared, 0) AS n_compared,
    peers.peer_gap,
    CASE
        WHEN completeness < {{ var('trust_min_completeness') }}
          OR trusted_share < {{ var('trust_min_trusted_share') }} THEN 'patchy'
        WHEN COALESCE(peers.n_compared, 0) < {{ var('min_readings') }} THEN 'unproven'
        WHEN peers.peer_gap > {{ var('trust_max_peer_gap') }} THEN 'disagrees'
        ELSE 'agrees'
    END AS grade
FROM health
LEFT JOIN peers USING (sensor_id)
