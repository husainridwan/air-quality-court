"""Pair every reading with each forecast made for it, ready to be scored."""

from pathlib import Path

import duckdb

from aqcourt.transform.common import quote, write_parquet


def build_pairs(
    con: duckdb.DuckDBPyConnection,
    forecast: Path,
    measurements: Path,
    monitors: list[dict],
    out: Path,
) -> int:
    """One row per reading and per forecast snapshot that predicted it. Return the row count."""
    con.execute(
        """
        CREATE OR REPLACE TEMPORARY TABLE monitor (
            sensor_id BIGINT,
            lat DOUBLE,
            lon DOUBLE
        )
        """
    )
    monitor_rows = [
        (monitor["sensor_id"], monitor["lat"], monitor["lon"]) for monitor in monitors
    ]
    if monitor_rows:
        con.executemany("INSERT INTO monitor VALUES (?, ?, ?)", monitor_rows)

    forecast_path = quote(forecast)
    measurements_path = quote(measurements)
    query = f"""
        WITH reading AS (
            SELECT
                m.sensor_id,
                r.city_id,
                r.kind,
                r.observed_at,
                r.observed_to,
                r.value,
                r.status,
                m.lat,
                m.lon,
                r.observed_at + (r.observed_to - r.observed_at) / 2 AS middle
            FROM read_parquet({measurements_path}) AS r
            JOIN monitor AS m USING (sensor_id)
            WHERE r.value IS NOT NULL
                AND r.observed_to IS NOT NULL
        ),

        claim AS (
            SELECT
                city_id,
                fetched_at,
                valid_at,
                pm2_5,
                cell_lat,
                cell_lon
            FROM read_parquet({forecast_path})
            WHERE pm2_5 IS NOT NULL
                AND valid_at > fetched_at
        ),

        paired AS (
            SELECT
                r.city_id,
                r.sensor_id,
                r.kind,
                r.observed_at,
                r.observed_to,
                a.fetched_at,
                (epoch(r.middle) - epoch(a.fetched_at)) / 3600.0 AS lead_hours,
                r.value AS observed_value,
                r.status AS reading_status,
                a.pm2_5 + (b.pm2_5 - a.pm2_5)
                    * ((epoch(r.middle) - epoch(a.valid_at)) / 3600.0)
                    AS forecast_value,
                6371.0 * 2.0 * asin(
                    sqrt(
                        least(
                            1.0,
                            pow(
                                sin(radians(r.lat - a.cell_lat) / 2.0),
                                2
                            )
                            + cos(radians(r.lat))
                                * cos(radians(a.cell_lat))
                                * pow(
                                    sin(radians(r.lon - a.cell_lon) / 2.0),
                                    2
                                )
                        )
                    )
                ) AS distance_km
            FROM reading AS r
            JOIN claim AS a
                ON a.city_id = r.city_id
                AND a.valid_at = date_trunc('hour', r.middle)
            JOIN claim AS b
                ON b.city_id = a.city_id
                AND b.fetched_at = a.fetched_at
                AND b.valid_at = a.valid_at + INTERVAL 1 HOUR
        )
        SELECT
            city_id,
            sensor_id,
            kind,
            observed_at,
            observed_to,
            fetched_at,
            lead_hours,
            observed_value,
            forecast_value,
            forecast_value - observed_value AS error,
            distance_km,
            reading_status
        FROM paired
        ORDER BY sensor_id, observed_at, fetched_at
    """
    return write_parquet(con, query, out)
