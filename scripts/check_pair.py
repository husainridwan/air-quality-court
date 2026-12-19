"""Print the forecast inputs for one staged sensor reading.

uv run python scripts/check_pair.py 23534 "2026-12-17 10:30"
"""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb


def parse_timestamp(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "observed_at must be an ISO 8601 timestamp"
        ) from error


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sensor_id", type=int)
    parser.add_argument("observed_at", type=parse_timestamp)
    args = parser.parse_args(argv)

    observed_at = args.observed_at
    if observed_at.tzinfo is not None:
        observed_at = observed_at.astimezone(UTC).replace(tzinfo=None)

    con = duckdb.connect()
    try:
        con.execute("SET TimeZone = 'UTC'")
        row = con.execute(
            """
            SELECT city_id, observed_at, observed_to, fetched_at, lead_hours,
                   observed_value, forecast_value, error
            FROM 'data/staging/pairs.parquet'
            WHERE sensor_id = ? AND observed_at = ?
            ORDER BY fetched_at
            LIMIT 1
            """,
            [args.sensor_id, observed_at],
        ).fetchone()
    finally:
        con.close()

    if row is None:
        raise SystemExit("no pair for that sensor and hour")

    (
        city_id,
        start,
        end,
        fetched_at,
        lead_hours,
        observed_value,
        forecast_value,
        error,
    ) = row
    middle = start + (end - start) / 2
    print(f"reading   {start} to {end}  value {observed_value}")
    print(f"middle of the hour: {middle}")

    snapshot_path = None
    snapshot = None
    for path in sorted(Path("data/raw/forecast").glob(f"date=*/{city_id}.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        raw_fetched_at = datetime.fromisoformat(saved["fetched_at"])
        if as_utc(raw_fetched_at) == as_utc(fetched_at):
            snapshot_path = path
            snapshot = saved
            break

    if snapshot is None or snapshot_path is None:
        raise SystemExit(f"raw forecast snapshot not found for {fetched_at}")

    hourly = snapshot["response"]["hourly"]
    times = hourly.get("time")
    values = hourly.get("pm2_5")
    if (
        not isinstance(times, list)
        or not isinstance(values, list)
        or len(times) != len(values)
    ):
        raise ValueError(f"invalid hourly forecast data in {snapshot_path}")

    first = middle.replace(minute=0, second=0, microsecond=0)
    labels = [
        first.strftime("%Y-%m-%dT%H:%M"),
        (first + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
    ]
    try:
        first_value, next_value = (values[times.index(label)] for label in labels)
    except ValueError as error:
        raise ValueError(
            f"forecast hours {labels[0]} and {labels[1]} are missing from {snapshot_path}"
        ) from error

    fraction = (middle - first).total_seconds() / 3600
    calculated_forecast = first_value + (next_value - first_value) * fraction
    print(f"snapshot  {snapshot['fetched_at']}  ({snapshot_path})")
    for label, value in zip(labels, (first_value, next_value), strict=True):
        print(f"forecast  {label}  {value}")
    print(
        f"interpolation: {first_value} + ({next_value} - {first_value}) "
        f"* {fraction:.3f} = {calculated_forecast:.3f}"
    )
    print(
        f"the table says: forecast {forecast_value:.3f}, error {error:.3f}, "
        f"lead {lead_hours:.2f} h"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
