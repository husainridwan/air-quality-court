"""Save today's PM2.5 forecast for every city, exactly as received."""

import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

from aqcourt.config import load_yaml
from aqcourt.ingest.files import write_json_atomic
from aqcourt.ingest.http import get_json
from aqcourt.ingest.record import finish_record

RAW_ROOT = Path("data/raw/forecast")


def check_forecast(payload: dict) -> None:
    """Raise ValueError unless hourly time and pm2_5 exist, match in length and are mostly numbers.

    An hour may be null: the far end of the forecast is sometimes not filled in yet.
    """
    if not isinstance(payload, dict):
        raise ValueError("forecast must be an object")  # noqa: TRY004
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict):
        raise ValueError("missing hourly")  # noqa: TRY004
    times = hourly.get("time")
    if not isinstance(times, list):
        raise ValueError("missing hourly time")  # noqa: TRY004
    values = hourly.get("pm2_5")
    if not isinstance(values, list):
        raise ValueError("missing hourly pm2_5")  # noqa: TRY004
    if len(times) != len(values):
        raise ValueError("mismatched lengths")
    if not all(
        value is None
        or (isinstance(value, (int, float)) and not isinstance(value, bool))
        for value in values
    ):
        raise ValueError("hourly pm2_5 must be numbers or null")
    filled = sum(value is not None for value in values)
    if not filled or filled < len(values) / 2:
        raise ValueError(f"hourly pm2_5 is mostly empty: {filled} of {len(values)}")


def snapshot_path(root: Path, city_id: str, fetched_at: datetime) -> Path:
    """root/date=YYYY-MM-DD/<city_id>.json, using the UTC date."""
    date = fetched_at.astimezone(UTC).date()
    return root / f"date={date}" / f"{city_id}.json"


def take_snapshot(
    client: httpx.Client,
    city: dict,
    settings: dict,
    root: Path,
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Save one city's forecast. Return "skipped" if today's file exists, else "written"."""
    path = snapshot_path(root, city["city_id"], now)
    if path.exists():
        return "skipped"

    params = {
        "latitude": city["lat"],
        "longitude": city["lon"],
        "hourly": "pm2_5",
        "forecast_days": settings["forecast_days"],
        "timezone": "UTC",
    }
    sleep(1.1)
    response = get_json(
        client,
        settings["base_url"],
        params,
        max_retries=settings["max_retries"],
        sleep=sleep,
    )
    check_forecast(response)
    write_json_atomic(
        path,
        {
            "city_id": city["city_id"],
            "fetched_at": now.isoformat(),
            "params": params,
            "response": response,
        },
    )
    return "written"


def run(
    client: httpx.Client,
    cities: list[dict],
    settings: dict,
    root: Path,
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict:
    """Snapshot every city, carry on past failures, and save a record of the run."""
    record = {
        "started_at": now.isoformat(),
        "written": [],
        "skipped": [],
        "failed": {},
    }
    written = []
    for city in cities:
        city_id = city["city_id"]
        try:
            status = take_snapshot(client, city, settings, root, now, sleep)
        except (httpx.HTTPError, ValueError) as error:
            record["failed"][city_id] = str(error)
        else:
            record[status].append(city_id)
            if status == "written":
                written.append(snapshot_path(root, city_id, now))

    finish_record(record, now, written, clock)
    run_time = now.astimezone(UTC)
    run_path = root / "_runs" / f"{run_time:%Y%m%dT%H%M%SZ}.json"
    write_json_atomic(run_path, record)
    return record


def main() -> int:
    """Load config, run, print a one-line summary. Return 1 if any city failed, else 0."""
    settings = load_yaml(Path("config/sources.yml"))["open_meteo"]
    cities = load_yaml(Path("config/cities.yml"))["cities"]
    now = datetime.now(UTC)
    with httpx.Client(timeout=settings["timeout_seconds"]) as client:
        record = run(client, cities, settings, RAW_ROOT, now)

    print(
        f"forecasts: written={len(record['written'])} "
        f"skipped={len(record['skipped'])} failed={len(record['failed'])}"
    )
    return int(bool(record["failed"]))


if __name__ == "__main__":
    sys.exit(main())
