from datetime import UTC, date, datetime

from aqcourt.quality.freshness import incomplete, main

TODAY = date(2026, 12, 28)


def collect(root, kind, day, files=1):
    folder = root / kind / f"date={day}"
    folder.mkdir(parents=True)
    for n in range(files):
        (folder / f"{n}.json").write_text("{}")


EXPECTED = {"forecast": 2, "measurements": 10}


def test_a_full_collection_has_no_problems(tmp_path):
    collect(tmp_path, "forecast", TODAY, 2)
    collect(tmp_path, "measurements", TODAY, 9)  # 9 of 10 is within the 90% share
    assert incomplete(tmp_path, TODAY, EXPECTED, 0.9) == []


def test_yesterdays_files_do_not_count(tmp_path):
    collect(tmp_path, "forecast", date(2026, 12, 27), 2)
    assert len(incomplete(tmp_path, TODAY, EXPECTED, 0.9)) == 2


def test_a_half_finished_collection_is_caught(tmp_path):
    collect(tmp_path, "forecast", TODAY, 2)
    collect(tmp_path, "measurements", TODAY, 5)
    assert incomplete(tmp_path, TODAY, EXPECTED, 0.9) == [
        f"measurements: 5 of 10 files for {TODAY}"
    ]


def test_the_command_fails_on_stale_files_and_passes_on_fresh_ones(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "cities.yml").write_text(
        "cities: [{city_id: a, monitors: [{sensor_id: 1}]}]"
    )
    (config / "monitoring.yml").write_text("min_file_share: 0.9")
    assert main([str(tmp_path)], config) == 1
    today = datetime.now(UTC).date()
    collect(tmp_path, "forecast", today)
    collect(tmp_path, "measurements", today)
    assert main([str(tmp_path)], config) == 0
