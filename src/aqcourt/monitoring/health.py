"""Is the latest collection complete and of a normal size? And a history of every run.

python -m aqcourt.monitoring.health check data/raw [--report report.md]
python -m aqcourt.monitoring.health record ../data-branch
python -m aqcourt.monitoring.health history data/raw/_runs/history.jsonl
"""

import argparse
import json
import os
import statistics
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from aqcourt.config import load_yaml
from aqcourt.ingest.record import rows_in
from aqcourt.quality.freshness import KINDS, expected_files, incomplete


def day_folders(raw: Path, kind: str) -> dict[date, Path]:
    """Every collection day that has a folder, oldest first."""
    found = sorted((raw / kind).glob("date=*"))
    return {date.fromisoformat(path.name.removeprefix("date=")): path for path in found}


def day_rows(folder: Path) -> int:
    # counted from the files, not the run log: a second run on a day writes nothing
    return sum(rows_in(path) for path in folder.glob("*.json"))


def day_to_check(raw: Path, now: datetime, expected_by_utc_hour: int) -> date:
    """Today, unless nothing has arrived yet and it is still early: then yesterday."""
    today = now.date()
    arrived = any(today in day_folders(raw, kind) for kind in KINDS)
    if arrived or now.hour >= expected_by_utc_hour:
        return today
    return today - timedelta(days=1)


def volume_problems(raw: Path, day: date, rules: dict) -> list[str]:
    """Kinds whose row count on `day` is far below what the days before usually held."""
    problems = []
    for kind in KINDS:
        folders = day_folders(raw, kind)
        earlier = [folders[d] for d in folders if d < day][-rules["baseline_days"] :]
        if day not in folders or len(earlier) < rules["min_baseline_days"]:
            continue  # a missing day is reported by the completeness check
        usual = statistics.median(day_rows(folder) for folder in earlier)
        rows = day_rows(folders[day])
        if rows < usual * rules["min_rows_share"]:
            problems.append(
                f"{kind}: {rows} rows on {day}, under {rules['min_rows_share']:.0%} "
                f"of the recent median ({usual:.0f})"
            )
    return problems


def aborted_runs(raw: Path, day: date) -> list[str]:
    """Runs on `day` that stopped early, for example on a bad key or a rate limit."""
    problems = []
    for kind in KINDS:
        logs = sorted((raw / kind / "_runs").glob(f"{day:%Y%m%d}T*.json"))
        if logs:
            record = json.loads(logs[-1].read_text(encoding="utf-8"))
            if record.get("aborted"):
                problems.append(f"{kind} run stopped early: {record['aborted']}")
    return problems


def find_problems(raw: Path, day: date, expected: dict, rules: dict) -> list[str]:
    return (
        incomplete(raw, day, expected, rules["min_file_share"])
        + volume_problems(raw, day, rules)
        + aborted_runs(raw, day)
    )


def run_record(summary: dict, raw: Path, day: date, now: datetime) -> dict:
    """One line of history: what arrived, and what each stage made of it."""
    record = {
        "recorded_at": now.isoformat(),
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "day": day.isoformat(),
    }
    for kind in KINDS:
        folder = day_folders(raw, kind).get(day)
        record[f"{kind}_files"] = len(list(folder.glob("*.json"))) if folder else 0
        record[f"{kind}_rows"] = day_rows(folder) if folder else 0
    record["readings"] = summary["measurements"]["rows"]
    for name in ("trusted", "suspect", "rejected"):
        record[name] = summary["quality"][name]
    record["pairs"] = summary["pairs"]
    return record


def record_run(branch: Path, raw: Path, data: Path) -> dict:
    """Rebuild the tables, then append this run's counts to the data branch's history."""
    # imported here so that `check` does not need DuckDB to start
    from aqcourt.ingest.measurements import monitors_from
    from aqcourt.quality.gate import load_rules
    from aqcourt.score.scores import load_scoring
    from aqcourt.transform import run as transform

    cities = load_yaml(Path("config/cities.yml"))["cities"]
    summary = transform.run(
        raw,
        data,
        monitors_from(cities),
        transform.CONTRACTS,
        load_rules(transform.RULES),
        load_scoring(transform.SCORING),
    )
    now = datetime.now(UTC)
    rules = load_yaml(Path("config/monitoring.yml"))
    day = day_to_check(raw, now, rules["expected_by_utc_hour"])
    record = run_record(summary, raw, day, now)
    record["problems"] = find_problems(raw, day, expected_files(cities), rules)
    history = branch / "_runs" / "history.jsonl"
    history.parent.mkdir(parents=True, exist_ok=True)
    with history.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record) + "\n")
    return record


def table(history: Path, last: int = 14) -> str:
    columns = ["day", "forecast_files", "measurements_files", "measurements_rows"]
    columns += ["readings", "trusted", "suspect", "rejected", "pairs"]
    records = [json.loads(line) for line in history.read_text().splitlines() if line]
    lines = ["  ".join(f"{name[:18]:>18}" for name in columns)]
    for record in records[-last:]:
        lines.append("  ".join(f"{record.get(name, '-')!s:>18}" for name in columns))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "record", "history"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--report", type=Path, help="append problems to this file")
    args = parser.parse_args(argv)

    if args.command == "history":
        print(table(args.path))
        return 0
    if args.command == "record":
        record = record_run(args.path, Path("data/raw"), Path("data"))
        print(json.dumps(record, indent=2))
        return 0

    rules = load_yaml(Path("config/monitoring.yml"))
    cities = load_yaml(Path("config/cities.yml"))["cities"]
    day = day_to_check(args.path, datetime.now(UTC), rules["expected_by_utc_hour"])
    problems = find_problems(args.path, day, expected_files(cities), rules)
    for problem in problems:
        print(problem)
    print(f"checked {day}: {len(problems)} problem(s)")
    if args.report and problems:
        with args.report.open("a", encoding="utf-8") as file:
            file.writelines(f"- {problem}\n" for problem in problems)
    # finding problems is a successful check; only a crash should fail the job
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
