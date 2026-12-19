"""Rebuild every staging table from the raw files.

uv run python -m aqcourt.transform.run
"""

import sys
from pathlib import Path

from aqcourt.config import load_yaml
from aqcourt.ingest.measurements import monitors_from
from aqcourt.transform.common import connect
from aqcourt.transform.pairs import build_pairs
from aqcourt.transform.staging import stage_forecast, stage_measurements

RAW = Path("data/raw")
STAGING = Path("data/staging")


def run(raw: Path, staging: Path, monitors: list[dict]) -> dict:
    """Raw files in, three Parquet files out. Safe to run any number of times."""
    con = connect()
    try:
        forecast_rows = stage_forecast(
            con, raw / "forecast", staging / "forecast.parquet"
        )
        measurements_summary = stage_measurements(
            con, raw / "measurements", staging / "measurements.parquet"
        )
        pair_rows = build_pairs(
            con,
            staging / "forecast.parquet",
            staging / "measurements.parquet",
            monitors,
            staging / "pairs.parquet",
        )
        return {
            "forecast_rows": forecast_rows,
            "measurements": measurements_summary,
            "pairs": pair_rows,
        }
    finally:
        con.close()


def main() -> int:
    """Load the monitors from config/cities.yml, run, and print a short summary. Return 0."""
    cities = load_yaml(Path("config/cities.yml"))["cities"]
    monitors = monitors_from(cities)
    summary = run(RAW, STAGING, monitors)
    print(
        f"forecast rows={summary['forecast_rows']} "
        f"measurement rows={summary['measurements']['rows']} "
        f"sensors={summary['measurements']['sensors']} "
        f"duplicates={summary['measurements']['seen_more_than_once']} "
        f"changed={summary['measurements']['value_changed']} "
        f"silent sensors={summary['measurements']['silent_sensors'] or 'none'} "
        f"pairs={summary['pairs']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
