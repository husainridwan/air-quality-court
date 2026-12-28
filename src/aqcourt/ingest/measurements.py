"""Save the last few days of hourly PM2.5 readings for every monitor, exactly as received."""

import argparse
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from aqcourt.config import load_yaml
from aqcourt.ingest.files import write_json_atomic
from aqcourt.ingest.http import get_json
from aqcourt.ingest.record import finish_record

RAW_ROOT = Path("data/raw/measurements")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PAGE_SIZE = 1000  # rows per page; the value your selection script already used
MAX_PAGES = 20  # a safety stop: 20,000 hours is far more than any window needs
STOP_STATUSES = {401, 403, 429}


def monitors_from(cities: list[dict]) -> list[dict]:
    """Every monitor of every city as one flat list, each carrying its city_id."""
    return [
        {**monitor, "city_id": city["city_id"]}
        for city in cities
        for monitor in city["monitors"]
    ]


def time_window(now: datetime, days: int) -> tuple[str, str]:
    """(from, to) as UTC text like 2026-12-15T06:00:00Z: now rounded down to the hour, and `days` earlier."""
    to = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    from_ = to - timedelta(days=days)
    return from_.strftime(TIME_FORMAT), to.strftime(TIME_FORMAT)


def snapshot_path(root: Path, sensor_id: int, fetched_at: datetime) -> Path:
    """root/date=YYYY-MM-DD/<sensor_id>.json, using the UTC date of the fetch."""
    # the same idea as forecast.snapshot_path
    date = fetched_at.astimezone(UTC).date()
    return root / f"date={date}" / f"{sensor_id}.json"


def check_measurements(payload: object) -> None:
    """Raise ValueError unless the payload is an object holding a list called results."""
    if not isinstance(payload, dict):
        raise ValueError("measurements must be an object")  # noqa: TRY004
    if "results" not in payload:
        raise ValueError("missing results")
    if not isinstance(payload["results"], list):
        raise ValueError("results must be a list")  # noqa: TRY004


def fetch_pages(
    client: httpx.Client,
    sensor_id: int,
    params: dict,
    settings: dict,
    sleep: Callable[[float], None] = time.sleep,
    page_size: int = PAGE_SIZE,
    max_pages: int = MAX_PAGES,
) -> list[dict]:
    """Fetch page 1, 2, 3... of one sensor's hours until a page comes back short."""
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    if max_pages <= 0:
        raise ValueError("max_pages must be positive")
    requests_per_minute = settings["requests_per_minute"]
    if requests_per_minute <= 0:
        raise ValueError("requests_per_minute must be positive")

    pause = 60 / requests_per_minute * 1.1
    pages = []
    for page in range(1, max_pages + 1):
        sleep(pause)
        payload = get_json(
            client,
            f"sensors/{sensor_id}/hours",
            {**params, "limit": page_size, "page": page},
            max_retries=settings["max_retries"],
            sleep=sleep,
        )
        check_measurements(payload)
        pages.append(payload)
        if len(payload["results"]) < page_size:
            return pages

    raise ValueError(f"API returned more than {max_pages} pages")


def take_measurements(
    client: httpx.Client,
    monitor: dict,
    settings: dict,
    root: Path,
    now: datetime,
    days: int,
    sleep: Callable[[float], None] = time.sleep,
    page_size: int = PAGE_SIZE,
) -> str:
    """Save one sensor's recent hours. Return "skipped" if today's file exists, else "written"."""
    sensor_id = monitor["sensor_id"]
    path = snapshot_path(root, sensor_id, now)
    if path.exists():
        return "skipped"

    datetime_from, datetime_to = time_window(now, days)
    params = {
        "datetime_from": datetime_from,
        "datetime_to": datetime_to,
        "page_size": page_size,
    }
    responses = fetch_pages(
        client,
        sensor_id,
        {"datetime_from": datetime_from, "datetime_to": datetime_to},
        settings,
        sleep,
        page_size,
    )
    write_json_atomic(
        path,
        {
            "sensor_id": sensor_id,
            "location_id": monitor["location_id"],
            "city_id": monitor["city_id"],
            "fetched_at": now.isoformat(),
            "params": params,
            "monitor": {
                "name": monitor["name"],
                "kind": monitor["kind"],
                "provider": monitor["provider"],
                "licence": monitor["licence"],
            },
            "responses": responses,
        },
    )
    return "written"


def run(
    client: httpx.Client,
    monitors: list[dict],
    settings: dict,
    root: Path,
    now: datetime,
    days: int,
    sleep: Callable[[float], None] = time.sleep,
    page_size: int = PAGE_SIZE,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict:
    """Save every monitor. A bad sensor is recorded; a bad key or rate limit stops the run."""
    record = {
        "started_at": now.isoformat(),
        "days": days,
        "written": [],
        "skipped": [],
        "failed": {},
        "aborted": None,
    }
    written = []
    for monitor in monitors:
        sensor_id = monitor["sensor_id"]
        try:
            result = take_measurements(
                client, monitor, settings, root, now, days, sleep, page_size
            )
        except httpx.HTTPStatusError as error:
            status_code = error.response.status_code
            if status_code in STOP_STATUSES:
                record["aborted"] = f"HTTP {status_code} on sensor {sensor_id}"
                break
            record["failed"][sensor_id] = str(error)
        except (httpx.HTTPError, ValueError) as error:
            record["failed"][sensor_id] = str(error)
        else:
            record[result].append(sensor_id)
            if result == "written":
                written.append(snapshot_path(root, sensor_id, now))

    finish_record(record, now, written, clock)
    run_time = now.astimezone(UTC)
    run_path = root / "_runs" / f"{run_time:%Y%m%dT%H%M%SZ}.json"
    write_json_atomic(run_path, record)
    return record


def main(argv: list[str] | None = None) -> int:
    """Load config, run, print one summary line. Return 0 if all is well, 1 if not, 2 if no key."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=3)
    args = parser.parse_args(argv)
    if args.days <= 0:
        parser.error("--days must be positive")

    api_key = os.environ.get("OPENAQ_API_KEY")
    if not api_key:
        print("Set OPENAQ_API_KEY before running measurements ingestion.")
        return 2

    settings = load_yaml(Path("config/sources.yml"))["openaq"]
    cities = load_yaml(Path("config/cities.yml"))["cities"]
    monitors = monitors_from(cities)
    now = datetime.now(UTC)
    with httpx.Client(
        base_url=settings["base_url"],
        headers={"X-API-Key": api_key},
        timeout=settings["timeout_seconds"],
    ) as client:
        record = run(client, monitors, settings, RAW_ROOT, now, args.days)

    print(
        f"measurements: written={len(record['written'])} "
        f"skipped={len(record['skipped'])} failed={len(record['failed'])}"
    )
    if record["aborted"]:
        print(f"aborted: {record['aborted']}")
    return int(bool(record["failed"] or record["aborted"]))


if __name__ == "__main__":
    sys.exit(main())
