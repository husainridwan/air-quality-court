"""Fail when today's files have not been collected, or only partly."""

import math
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from aqcourt.config import load_yaml

KINDS = ("forecast", "measurements")


def expected_files(cities: list[dict]) -> dict[str, int]:
    """One forecast per city, one readings file per sensor."""
    sensors = sum(len(city["monitors"]) for city in cities)
    return {"forecast": len(cities), "measurements": sensors}


def incomplete(
    collected: Path, today: date, expected: dict[str, int], share: float
) -> list[str]:
    """One message for each kind with fewer than `share` of its files dated today."""
    problems = []
    for kind in KINDS:
        found = len(list((collected / kind / f"date={today}").glob("*.json")))
        if found < math.ceil(expected[kind] * share):
            problems.append(f"{kind}: {found} of {expected[kind]} files for {today}")
    return problems


def main(arguments: list[str], config: Path = Path("config")) -> int:
    today = datetime.now(UTC).date()
    cities = load_yaml(config / "cities.yml")["cities"]
    share = load_yaml(config / "monitoring.yml")["min_file_share"]
    problems = incomplete(Path(arguments[0]), today, expected_files(cities), share)
    if problems:
        print(f"stale: {'; '.join(problems)} (UTC)")
        return 1
    print(f"fresh: files for {today} (UTC) are there")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
