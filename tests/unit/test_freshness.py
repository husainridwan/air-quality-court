from datetime import UTC, date, datetime

from aqcourt.quality.freshness import main, missing_today

TODAY = date(2026, 12, 28)


def collect(root, kind, day):
    folder = root / kind / f"date={day}"
    folder.mkdir(parents=True)
    (folder / "one.json").write_text("{}")


def test_nothing_missing_when_both_kinds_are_there(tmp_path):
    collect(tmp_path, "forecast", TODAY)
    collect(tmp_path, "measurements", TODAY)
    assert missing_today(tmp_path, TODAY) == []


def test_yesterdays_files_do_not_count(tmp_path):
    collect(tmp_path, "forecast", date(2026, 12, 27))
    collect(tmp_path, "measurements", date(2026, 12, 27))
    assert missing_today(tmp_path, TODAY) == ["forecast", "measurements"]


def test_an_empty_folder_does_not_count(tmp_path):
    collect(tmp_path, "forecast", TODAY)
    (tmp_path / "measurements" / f"date={TODAY}").mkdir(parents=True)
    assert missing_today(tmp_path, TODAY) == ["measurements"]


def test_the_command_fails_on_stale_files_and_passes_on_fresh_ones(tmp_path):
    assert main([str(tmp_path)]) == 1
    today = datetime.now(UTC).date()
    collect(tmp_path, "forecast", today)
    collect(tmp_path, "measurements", today)
    assert main([str(tmp_path)]) == 0
