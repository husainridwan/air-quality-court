import json
from datetime import UTC, date, datetime, timedelta

from aqcourt.ingest.record import finish_record, rows_in
from aqcourt.monitoring import health

DAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)
RULES = {
    "min_file_share": 0.9,
    "min_rows_share": 0.7,
    "baseline_days": 7,
    "min_baseline_days": 3,
}


def collect(raw, kind, day, rows, name="1"):
    folder = raw / kind / f"date={day}"
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "forecast":
        document = {"response": {"hourly": {"time": list(range(rows))}}}
    else:
        document = {"responses": [{"results": [{}] * rows}]}
    path = folder / f"{name}.json"
    path.write_text(json.dumps(document))
    return path


def history(raw, *rows_by_day_before):
    for back, rows in enumerate(reversed(rows_by_day_before), start=1):
        collect(raw, "measurements", DAY - timedelta(days=back), rows)


def test_rows_are_counted_for_both_kinds_of_file(tmp_path):
    assert rows_in(collect(tmp_path, "forecast", DAY, 4)) == 4
    assert rows_in(collect(tmp_path, "measurements", DAY, 7)) == 7


def test_a_normal_day_has_no_volume_problem(tmp_path):
    history(tmp_path, 100, 100, 100)
    collect(tmp_path, "measurements", DAY, 80)
    assert health.volume_problems(tmp_path, DAY, RULES) == []


def test_a_sharp_drop_is_reported(tmp_path):
    history(tmp_path, 100, 100, 100)
    collect(tmp_path, "measurements", DAY, 40)
    [problem] = health.volume_problems(tmp_path, DAY, RULES)
    assert "40 rows" in problem and "(100)" in problem


def test_volume_is_not_judged_on_too_little_history(tmp_path):
    history(tmp_path, 100, 100)
    collect(tmp_path, "measurements", DAY, 1)
    assert health.volume_problems(tmp_path, DAY, RULES) == []


def test_early_in_the_day_yesterday_still_counts(tmp_path):
    assert health.day_to_check(tmp_path, NOW, 12) == DAY - timedelta(days=1)
    assert health.day_to_check(tmp_path, NOW.replace(hour=13), 12) == DAY
    collect(tmp_path, "forecast", DAY, 1)
    assert health.day_to_check(tmp_path, NOW, 12) == DAY


def test_a_run_that_stopped_early_is_reported(tmp_path):
    runs = tmp_path / "measurements" / "_runs"
    runs.mkdir(parents=True)
    (runs / "20261228T060000Z.json").write_text('{"aborted": "HTTP 429 on sensor 1"}')
    (runs / "20261227T060000Z.json").write_text("{}")  # an old record has no new keys
    assert health.aborted_runs(tmp_path, DAY) == [
        "measurements run stopped early: HTTP 429 on sensor 1"
    ]


def test_the_status_says_success_partial_or_failed(tmp_path):
    def status(written, failed):
        record = {"written": written, "skipped": [], "failed": failed}
        return finish_record(record, NOW, [], lambda: NOW)["status"]

    assert status(["a"], {}) == "success"
    assert status(["a"], {"b": "boom"}) == "partial"
    assert status([], {"b": "boom"}) == "failed"


def test_history_is_printed_as_a_table(tmp_path):
    path = tmp_path / "history.jsonl"
    path.write_text('{"day": "2026-12-28", "pairs": 5}\n')
    printed = health.table(path)
    assert "2026-12-28" in printed and printed.splitlines()[0].split()[0] == "day"
