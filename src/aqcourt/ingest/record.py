"""What every collector writes down about its own run."""

import json
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path


def rows_in(path: Path) -> int:
    """Hourly rows in one raw file, whether it holds a forecast or a sensor's readings."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if "response" in document:
        return len(document["response"]["hourly"]["time"])
    return sum(len(page["results"]) for page in document.get("responses", []))


def finish_record(
    record: dict,
    started: datetime,
    written: list[Path],
    clock: Callable[[], datetime],
) -> dict:
    """Add the run's id, end time, row count and one-word status. Only adds keys."""
    broken = bool(record["failed"]) or bool(record.get("aborted"))
    saved = bool(record["written"]) or bool(record["skipped"])
    record["run_id"] = (
        os.environ.get("GITHUB_RUN_ID") or f"local-{started:%Y%m%dT%H%M%SZ}"
    )
    record["finished_at"] = clock().isoformat()
    record["rows"] = sum(rows_in(path) for path in written)
    record["status"] = "success" if not broken else "partial" if saved else "failed"
    return record
