"""Rebuild every table from the raw files, checking contracts first and judging readings after.

uv run python -m aqcourt.transform.run
"""

import sys
from pathlib import Path

from aqcourt.config import load_yaml
from aqcourt.ingest.measurements import monitors_from
from aqcourt.quality.contracts import ContractError, check_contract
from aqcourt.quality.gate import apply_gate, load_rules
from aqcourt.score.scores import build_scores, load_scoring
from aqcourt.transform.common import connect
from aqcourt.transform.pairs import build_pairs
from aqcourt.transform.staging import stage_forecast, stage_measurements

RAW = Path("data/raw")
DATA = Path("data")
CONTRACTS = Path("contracts")
RULES = Path("config/quality_rules.yml")
SCORING = Path("config/scoring.yml")


def run(
    raw: Path,
    data: Path,
    monitors: list[dict],
    contracts: Path,
    rules: list[dict],
    scoring: dict,
) -> dict:
    """Raw files in; staging, clean and quarantine tables out. Safe to run any number of times."""
    files = check_contract(
        raw / "forecast", contracts / "forecast_snapshot.schema.json"
    )
    files += check_contract(
        raw / "measurements", contracts / "measurement_file.schema.json"
    )

    con = connect()
    try:
        staging, clean = data / "staging", data / "clean"
        forecast_rows = stage_forecast(
            con, raw / "forecast", staging / "forecast.parquet"
        )
        measurements = stage_measurements(
            con, raw / "measurements", staging / "measurements.parquet"
        )
        quality = apply_gate(
            con,
            rules,
            staging / "measurements.parquet",
            clean / "measurements.parquet",
            data / "quarantine" / "measurements.parquet",
            clean / "qc_result.parquet",
        )
        pairs = build_pairs(
            con,
            staging / "forecast.parquet",
            clean / "measurements.parquet",
            monitors,
            clean / "pairs.parquet",
        )
        scores = build_scores(
            con,
            clean / "pairs.parquet",
            scoring,
            data / "scored" / "score_by_city.parquet",
            data / "scored" / "score_by_kind.parquet",
        )
        return {
            "scores": scores,
            "files_checked": files,
            "forecast_rows": forecast_rows,
            "measurements": measurements,
            "quality": quality,
            "pairs": pairs,
        }
    finally:
        con.close()


def main() -> int:
    """Load config, run, print a short summary. Return 0, or 1 if a raw file broke its contract."""
    monitors = monitors_from(load_yaml(Path("config/cities.yml"))["cities"])
    try:
        summary = run(
            RAW, DATA, monitors, CONTRACTS, load_rules(RULES), load_scoring(SCORING)
        )
    except ContractError as error:
        print(error)
        return 1
    measurements, quality = summary["measurements"], summary["quality"]
    print(f"contract checked:  {summary['files_checked']} raw files")
    print(f"forecast rows:     {summary['forecast_rows']}")
    print(
        f"readings:          {measurements['rows']} from {measurements['sensors']} sensors"
    )
    print(
        f"  seen more than once: {measurements['seen_more_than_once']}, changed: {measurements['value_changed']}"
    )
    print(f"  sensors with no rows: {measurements['silent_sensors'] or 'none'}")
    print(
        f"  trusted {quality['trusted']}, suspect {quality['suspect']}, rejected {quality['rejected']}"
    )
    print(f"  hits by rule: {quality['by_rule']}")
    print(f"pairs:             {summary['pairs']}")
    print(f"score rows:        {summary['scores']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
