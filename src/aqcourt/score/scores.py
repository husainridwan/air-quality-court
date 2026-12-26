"""Turn pairs into error scores, per city and lead time, and per sensor kind and lead time."""

from pathlib import Path

import duckdb

from aqcourt.config import load_yaml
from aqcourt.transform.common import quote, write_parquet

# "trusted" scores only trusted readings; "all" also includes suspect ones. Showing both
# tells you how much the doubtful readings move each score.
BASES = {"trusted": "('trusted')", "all": "('trusted', 'suspect')"}


def load_scoring(path: Path) -> dict:
    """Read the scoring settings and refuse nonsense, so a typo cannot quietly change a score."""
    settings = load_yaml(path)
    if settings["lead_bucket_hours"] <= 0:
        raise ValueError("lead_bucket_hours must be above 0")
    if settings["min_readings"] < 1:
        raise ValueError("min_readings must be at least 1")
    return settings


def _score_sql(group_by: str, pairs: Path, settings: dict) -> str:
    """One query: every basis, one row per group and lead bucket.

    Stage 1 collapses the pairs of one reading in one lead bucket into ONE row, so a reading that
    several snapshots predicted does not count several times. Stage 2 averages those rows.
    """
    width = int(settings["lead_bucket_hours"])
    parts = []
    for basis, statuses in BASES.items():
        parts.append(
            f"""
            SELECT {group_by}, '{basis}' AS basis, bucket AS lead_bucket,
                   count(*) AS n_readings,
                   count(DISTINCT sensor_id) AS n_sensors,
                   avg(mean_abs_error) AS mae,
                   avg(mean_error) AS bias,
                   sqrt(avg(mean_squared_error)) AS rmse
            FROM (
                SELECT city_id, kind, sensor_id, observed_at,
                       CAST(floor(lead_hours / {width}) AS INTEGER) AS bucket,
                       avg(abs(error)) AS mean_abs_error,
                       avg(error) AS mean_error,
                       avg(error * error) AS mean_squared_error
                FROM read_parquet({quote(pairs)})
                WHERE reading_status IN {statuses} AND error IS NOT NULL
                GROUP BY city_id, kind, sensor_id, observed_at, bucket
            )
            GROUP BY {group_by}, bucket
            """
        )
    return " UNION ALL ".join(parts)


def build_scores(
    con: duckdb.DuckDBPyConnection,
    pairs: Path,
    settings: dict,
    by_city: Path,
    by_kind: Path,
) -> dict:
    """Write the two score tables and return how many rows each has."""
    width = int(settings["lead_bucket_hours"])
    minimum = int(settings["min_readings"])
    counts = {}
    for group_by, target, name in (
        ("city_id", by_city, "by_city"),
        ("kind", by_kind, "by_kind"),
    ):
        query = f"""
            SELECT *,
                   lead_bucket * {width} || ' to ' || (lead_bucket + 1) * {width} || ' h' AS lead_label,
                   n_readings >= {minimum} AS enough
            FROM ({_score_sql(group_by, pairs, settings)})
            ORDER BY {group_by}, basis, lead_bucket
        """
        write_parquet(con, query, target)
        counts[name] = con.execute(
            f"SELECT count(*) FROM read_parquet({quote(target)})"
        ).fetchone()[0]
    return counts
