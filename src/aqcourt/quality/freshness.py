"""Fail when today's files have not been collected yet."""

import sys
from datetime import UTC, date, datetime
from pathlib import Path

KINDS = ("forecast", "measurements")


def missing_today(collected: Path, today: date) -> list[str]:
    """The kinds with no file dated today, in the order forecast, measurements."""
    folder = f"date={today.isoformat()}"
    return [
        kind for kind in KINDS if not any((collected / kind / folder).glob("*.json"))
    ]


def main(arguments: list[str]) -> int:
    today = datetime.now(UTC).date()
    missing = missing_today(Path(arguments[0]), today)
    if missing:
        print(f"stale: no {' or '.join(missing)} files for {today} (UTC)")
        return 1
    print(f"fresh: files for {today} (UTC) are there")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
