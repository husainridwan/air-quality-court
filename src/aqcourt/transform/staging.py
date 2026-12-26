"""Turn raw JSON files into tidy tables: one row per forecast hour, one row per reading."""

from pathlib import Path

import duckdb

from aqcourt.transform.common import quote, raw_pattern, write_parquet

FORECAST_COLUMNS = """{
    'city_id': 'VARCHAR',
    'fetched_at': 'VARCHAR',
    'response': 'STRUCT(latitude DOUBLE, longitude DOUBLE,
                        hourly STRUCT("time" VARCHAR[], pm2_5 DOUBLE[]))'
}"""

MEASUREMENT_COLUMNS = """{
    'sensor_id': 'BIGINT',
    'location_id': 'BIGINT',
    'city_id': 'VARCHAR',
    'fetched_at': 'VARCHAR',
    'monitor': 'STRUCT(kind VARCHAR, provider VARCHAR, licence VARCHAR)',
    'responses': 'STRUCT(results STRUCT(
                     value VARCHAR,
                     period STRUCT(datetimeFrom STRUCT(utc VARCHAR),
                                   datetimeTo STRUCT(utc VARCHAR))
                   )[])[]'
}"""


def stage_forecast(con: duckdb.DuckDBPyConnection, raw_root: Path, out: Path) -> int:
    """One row per city, snapshot and forecast hour. Return the number of rows written."""
    source = (
        f"read_json({quote(Path(raw_pattern(raw_root)))}, "
        f"filename = true, columns = {FORECAST_COLUMNS})"
    )
    bad_files = con.execute(
        f"""
        SELECT DISTINCT filename
        FROM {source}
        WHERE response.hourly."time" IS NULL
            OR response.hourly.pm2_5 IS NULL
            OR array_length(response.hourly."time")
                != array_length(response.hourly.pm2_5)
        ORDER BY filename
        """
    ).fetchall()
    if bad_files:
        filenames = ", ".join(row[0] for row in bad_files)
        raise ValueError(f"invalid forecast hourly lists in: {filenames}")

    query = f"""
        SELECT DISTINCT
            city_id,
            fetched_at,
            CAST(hour_label AS TIMESTAMP) AS valid_at,
            cell_lat,
            cell_lon,
            pm2_5
        FROM (
            SELECT
                city_id,
                CAST(fetched_at AS TIMESTAMPTZ)::TIMESTAMP AS fetched_at,
                response.latitude AS cell_lat,
                response.longitude AS cell_lon,
                UNNEST(response.hourly."time") AS hour_label,
                UNNEST(response.hourly.pm2_5) AS pm2_5
            FROM {source}
        )
        ORDER BY city_id, fetched_at, valid_at
    """
    rows = write_parquet(con, query, out)
    unique_hours = con.execute(
        f"""
        SELECT count(*)
        FROM (
            SELECT city_id, fetched_at, valid_at
            FROM read_parquet({quote(out)})
            GROUP BY city_id, fetched_at, valid_at
        )
        """
    ).fetchone()
    if unique_hours is None:
        raise RuntimeError("DuckDB did not return the forecast hour count")
    if unique_hours[0] != rows:
        raise ValueError(
            "forecast snapshots contain different values for the same hour"
        )
    return rows


def stage_measurements(
    con: duckdb.DuckDBPyConnection, raw_root: Path, out: Path
) -> dict:
    """One row per sensor and hour, newest copy winning. Return a summary of what happened."""
    source = (
        f"read_json({quote(Path(raw_pattern(raw_root)))}, "
        f"filename = true, columns = {MEASUREMENT_COLUMNS})"
    )
    bad_files = con.execute(
        f"""
        SELECT DISTINCT filename
        FROM {source}
        WHERE responses IS NULL
        ORDER BY filename
        """
    ).fetchall()
    if bad_files:
        filenames = ", ".join(row[0] for row in bad_files)
        raise ValueError(f"measurement files have missing responses: {filenames}")

    raw_sensors = {
        row[0]
        for row in con.execute(
            f"SELECT DISTINCT sensor_id FROM {source} WHERE sensor_id IS NOT NULL"
        ).fetchall()
    }

    query = f"""
        WITH raw_readings AS (
            SELECT
                sensor_id,
                city_id,
                location_id,
                monitor.kind AS kind,
                monitor.provider AS provider,
                monitor.licence AS licence,
                CAST(fetched_at AS TIMESTAMPTZ)::TIMESTAMP AS fetched_at,
                reading.value AS value_text,
                TRY_CAST(reading.value AS DOUBLE) AS value,
                CAST(reading.period.datetimeFrom.utc AS TIMESTAMPTZ)::TIMESTAMP
                    AS observed_at,
                CAST(reading.period.datetimeTo.utc AS TIMESTAMPTZ)::TIMESTAMP
                    AS observed_to
            FROM {source},
                UNNEST(responses) AS page,
                UNNEST(page.results) AS reading
        ),
        ranked_readings AS (
            SELECT DISTINCT *,
                rank() OVER (
                    PARTITION BY sensor_id, observed_at
                    ORDER BY fetched_at DESC
                ) AS rank,
                count(*) OVER (
                    PARTITION BY sensor_id, observed_at
                ) AS n_versions,
                count(DISTINCT value) OVER (
                    PARTITION BY sensor_id, observed_at
                ) > 1 AS value_changed
            FROM raw_readings
        )
        SELECT
            sensor_id,
            city_id,
            location_id,
            kind,
            provider,
            licence,
            fetched_at,
            observed_at,
            observed_to,
            value,
            value_text,
            n_versions,
            value_changed
        FROM ranked_readings
        WHERE rank = 1
        ORDER BY sensor_id, observed_at
    """
    rows = write_parquet(con, query, out)

    summary = con.execute(
        f"""
        SELECT
            count(DISTINCT sensor_id),
            count(*) FILTER (WHERE n_versions > 1),
            count(*) FILTER (WHERE value_changed)
        FROM read_parquet({quote(out)})
        """
    ).fetchone()
    if summary is None:
        raise RuntimeError("DuckDB did not return the measurement summary")

    output_sensors = {
        row[0]
        for row in con.execute(
            f"SELECT DISTINCT sensor_id FROM read_parquet({quote(out)})"
        ).fetchall()
    }
    return {
        "rows": rows,
        "sensors": summary[0],
        "silent_sensors": sorted(raw_sensors - output_sensors),
        "seen_more_than_once": summary[1],
        "value_changed": summary[2],
    }
