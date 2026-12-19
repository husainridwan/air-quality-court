import json
from datetime import datetime, timedelta

import pytest

from aqcourt.transform import pairs, run, staging
from aqcourt.transform.common import connect


def write_raw(root, date, name, data):
    """Save one raw file the way the ingest jobs do: root/date=YYYY-MM-DD/name.json."""
    folder = root / f"date={date}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data))


def forecast_file(city, fetched_at, start_hour, values, cell=(0.0, 0.0)):
    """A forecast snapshot whose hours start at start_hour (e.g. "2026-12-15T10:00")."""
    first = datetime.fromisoformat(start_hour)
    times = [
        (first + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
        for i in range(len(values))
    ]
    return {
        "city_id": city,
        "fetched_at": fetched_at,
        "response": {
            "latitude": cell[0],
            "longitude": cell[1],
            "hourly": {"time": times, "pm2_5": values},
        },
    }


def reading(start, end, value):
    """One OpenAQ hourly row, in the documented shape."""
    return {
        "value": value,
        "period": {"datetimeFrom": {"utc": start}, "datetimeTo": {"utc": end}},
    }


def measurement_file(sensor, fetched_at, *pages, city="delhi"):
    """A measurement file; each page is a list of readings."""
    return {
        "sensor_id": sensor,
        "location_id": 1,
        "city_id": city,
        "fetched_at": fetched_at,
        "monitor": {
            "kind": "reference",
            "provider": "AirNow",
            "licence": "US Public Domain",
        },
        "responses": [{"results": list(page)} for page in pages],
    }


def rows(con, path, columns="*", order=""):
    return con.execute(
        f"SELECT {columns} FROM read_parquet('{path}') {order}"
    ).fetchall()


# ---------- forecast staging ----------


def test_forecast_becomes_one_row_per_hour_in_utc(tmp_path):
    raw = tmp_path / "raw"
    data = forecast_file(
        "delhi", "2026-12-15T07:30:00+01:00", "2026-12-15T00:00", [1.0, 2.0, 3.0]
    )
    write_raw(raw, "2026-12-15", "delhi", data)
    out = tmp_path / "forecast.parquet"
    assert staging.stage_forecast(connect(), raw, out) == 3
    first = rows(
        connect(), out, "city_id, fetched_at, valid_at, pm2_5", "ORDER BY valid_at"
    )[0]
    assert first == (
        "delhi",
        datetime(2026, 12, 15, 6, 30),
        datetime(2026, 12, 15, 0, 0),
        1.0,
    )


def test_the_same_forecast_file_twice_is_one_set_of_rows(tmp_path):
    raw = tmp_path / "raw"
    data = forecast_file(
        "delhi", "2026-12-15T06:30:00+00:00", "2026-12-15T00:00", [1.0, 2.0]
    )
    write_raw(raw, "2026-12-15", "delhi", data)
    write_raw(raw, "2026-12-16", "delhi", data)  # a stray copy
    assert staging.stage_forecast(connect(), raw, tmp_path / "f.parquet") == 2


def test_conflicting_copies_of_one_forecast_hour_stop_the_run(tmp_path):
    raw = tmp_path / "raw"
    fetched = "2026-12-15T06:30:00+00:00"
    write_raw(
        raw,
        "2026-12-15",
        "a",
        forecast_file("delhi", fetched, "2026-12-15T00:00", [1.0]),
    )
    write_raw(
        raw,
        "2026-12-16",
        "a",
        forecast_file("delhi", fetched, "2026-12-15T00:00", [9.0]),
    )
    with pytest.raises(ValueError, match="different values"):
        staging.stage_forecast(connect(), raw, tmp_path / "f.parquet")


def test_no_raw_files_is_an_error_not_an_empty_table(tmp_path):
    with pytest.raises(FileNotFoundError):
        staging.stage_forecast(connect(), tmp_path / "raw", tmp_path / "f.parquet")


@pytest.mark.parametrize(
    "response",
    [
        {"latitude": 0, "longitude": 0},
        {"latitude": 0, "longitude": 0, "hourly": {"time": ["2026-12-15T00:00"]}},
        {"latitude": 0, "longitude": 0, "hourly": {"time": ["a", "b"], "pm2_5": [1.0]}},
    ],
)
def test_a_forecast_file_that_would_parse_to_nothing_is_named_and_stops_the_run(
    tmp_path, response
):
    raw = tmp_path / "raw"
    write_raw(
        raw,
        "2026-12-15",
        "bad",
        {"city_id": "x", "fetched_at": "2026-12-15T06:30:00Z", "response": response},
    )
    with pytest.raises(ValueError, match="bad.json"):
        staging.stage_forecast(connect(), raw, tmp_path / "f.parquet")


# ---------- measurement staging ----------


def test_pages_are_flattened_and_times_are_utc(tmp_path):
    raw = tmp_path / "raw"
    page_1 = [reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", 5.0)]
    page_2 = [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 6.0)]
    write_raw(
        raw,
        "2026-12-15",
        "7",
        measurement_file(7, "2026-12-15T12:00:00+00:00", page_1, page_2),
    )
    out = tmp_path / "m.parquet"
    summary = staging.stage_measurements(connect(), raw, out)
    assert summary["rows"] == 2 and summary["sensors"] == 1
    assert rows(
        connect(), out, "observed_at, observed_to, value, kind", "ORDER BY observed_at"
    )[0] == (
        datetime(2026, 12, 15, 9),
        datetime(2026, 12, 15, 10),
        5.0,
        "reference",
    )


def test_newest_copy_of_an_hour_wins_and_the_change_is_counted(tmp_path):
    raw = tmp_path / "raw"
    old = [reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", 5.0)]
    new = [
        reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", 7.0),
        reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0),
    ]
    write_raw(
        raw, "2026-12-15", "7", measurement_file(7, "2026-12-15T12:00:00+00:00", old)
    )
    write_raw(
        raw, "2026-12-16", "7", measurement_file(7, "2026-12-16T12:00:00+00:00", new)
    )
    out = tmp_path / "m.parquet"
    summary = staging.stage_measurements(connect(), raw, out)
    assert summary["rows"] == 2
    assert summary["seen_more_than_once"] == 1 and summary["value_changed"] == 1
    assert rows(
        connect(), out, "value, n_versions, value_changed", "ORDER BY observed_at"
    )[0] == (7.0, 2, True)


def test_the_same_reading_twice_is_one_row_and_no_change(tmp_path):
    raw = tmp_path / "raw"
    same = [reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", 5.0)]
    write_raw(
        raw, "2026-12-15", "7", measurement_file(7, "2026-12-15T12:00:00+00:00", same)
    )
    write_raw(
        raw, "2026-12-16", "7", measurement_file(7, "2026-12-16T12:00:00+00:00", same)
    )
    summary = staging.stage_measurements(connect(), raw, tmp_path / "m.parquet")
    assert (
        summary["rows"],
        summary["seen_more_than_once"],
        summary["value_changed"],
    ) == (1, 1, 0)


def test_a_sensor_with_no_readings_is_reported_not_hidden(tmp_path):
    raw = tmp_path / "raw"
    write_raw(
        raw, "2026-12-15", "7", measurement_file(7, "2026-12-15T12:00:00+00:00", [])
    )
    full = [reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", 5.0)]
    write_raw(
        raw, "2026-12-15", "8", measurement_file(8, "2026-12-15T12:00:00+00:00", full)
    )
    summary = staging.stage_measurements(connect(), raw, tmp_path / "m.parquet")
    assert summary["rows"] == 1 and summary["silent_sensors"] == [7]


def test_a_missing_value_is_kept_for_the_quality_gate_to_judge(tmp_path):
    raw = tmp_path / "raw"
    page = [reading("2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z", None)]
    write_raw(
        raw, "2026-12-15", "7", measurement_file(7, "2026-12-15T12:00:00+00:00", page)
    )
    out = tmp_path / "m.parquet"
    assert staging.stage_measurements(connect(), raw, out)["rows"] == 1
    assert rows(connect(), out, "value")[0] == (None,)


def test_a_measurement_file_without_responses_is_named_and_stops_the_run(tmp_path):
    raw = tmp_path / "raw"
    write_raw(
        raw,
        "2026-12-15",
        "bad",
        {"sensor_id": 7, "city_id": "x", "fetched_at": "2026-12-15T12:00:00Z"},
    )
    with pytest.raises(ValueError, match="bad.json"):
        staging.stage_measurements(connect(), raw, tmp_path / "m.parquet")


# ---------- pairs ----------

MONITOR = {"sensor_id": 7, "lat": 0.0, "lon": 1.0}


def make_pairs(tmp_path, forecasts, readings_, monitors=(MONITOR,), city="delhi"):
    """Stage the given forecast files and readings, then pair them. Return the pair rows as dicts."""
    raw = tmp_path / "raw"
    for number, data in enumerate(forecasts):
        write_raw(raw / "forecast", f"2026-12-{10 + number}", city, data)
    write_raw(
        raw / "measurements",
        "2026-12-15",
        "7",
        measurement_file(7, "2026-12-15T23:00:00+00:00", readings_, city=city),
    )
    con = connect()
    staging.stage_forecast(con, raw / "forecast", tmp_path / "f.parquet")
    staging.stage_measurements(con, raw / "measurements", tmp_path / "m.parquet")
    out = tmp_path / "pairs.parquet"
    pairs.build_pairs(
        con, tmp_path / "f.parquet", tmp_path / "m.parquet", list(monitors), out
    )
    cursor = con.execute(
        f"SELECT * FROM read_parquet('{out}') ORDER BY observed_at, fetched_at"
    )
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


EARLY = "2026-12-15T06:00:00+00:00"


def test_a_whole_hour_is_compared_with_the_average_of_its_two_forecast_hours(tmp_path):
    forecast = forecast_file("delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0, 9.0])
    result = make_pairs(
        tmp_path,
        [forecast],
        [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0)],
    )
    assert len(result) == 1
    assert result[0]["forecast_value"] == pytest.approx(5.0)
    assert result[0]["observed_value"] == 8.0
    assert result[0]["error"] == pytest.approx(-3.0)


def test_a_half_past_hour_is_compared_with_the_forecast_at_its_middle(tmp_path):
    # 10:30 to 11:30 has its middle at exactly 11:00, so the forecast for 11:00 is used as it is.
    forecast = forecast_file("delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0, 9.0])
    result = make_pairs(
        tmp_path,
        [forecast],
        [reading("2026-12-15T10:30:00Z", "2026-12-15T11:30:00Z", 8.0)],
    )
    assert result[0]["forecast_value"] == pytest.approx(6.0)


def test_the_forecast_is_read_off_the_line_between_its_two_hours(tmp_path):
    # 10:15 to 11:15 has its middle at 10:45, three quarters of the way from 4.0 to 6.0.
    forecast = forecast_file("delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0, 9.0])
    result = make_pairs(
        tmp_path,
        [forecast],
        [reading("2026-12-15T10:15:00Z", "2026-12-15T11:15:00Z", 8.0)],
    )
    assert result[0]["forecast_value"] == pytest.approx(5.5)


def test_forecast_hours_already_past_when_fetched_do_not_count(tmp_path):
    forecast = forecast_file(
        "delhi", "2026-12-15T10:20:00+00:00", "2026-12-15T10:00", [4.0, 6.0, 9.0]
    )
    result = make_pairs(
        tmp_path,
        [forecast],
        [
            reading(
                "2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0
            ),  # needs the 10:00 hour: too late
            reading(
                "2026-12-15T11:00:00Z", "2026-12-15T12:00:00Z", 8.0
            ),  # needs 11:00 and 12:00: fine
        ],
    )
    assert [row["observed_at"] for row in result] == [datetime(2026, 12, 15, 11)]
    assert result[0]["lead_hours"] == pytest.approx(
        1.1667, abs=1e-3
    )  # fetched 10:20, middle 11:30


def test_every_snapshot_that_predicted_an_hour_gets_its_own_row_and_lead_time(tmp_path):
    early = forecast_file(
        "delhi", "2026-12-15T06:00:00+00:00", "2026-12-15T10:00", [4.0, 6.0]
    )
    late = forecast_file(
        "delhi", "2026-12-15T09:00:00+00:00", "2026-12-15T10:00", [5.0, 7.0]
    )
    result = make_pairs(
        tmp_path,
        [early, late],
        [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0)],
    )
    assert [row["lead_hours"] for row in result] == [
        pytest.approx(4.5),
        pytest.approx(1.5),
    ]
    assert [row["forecast_value"] for row in result] == [
        pytest.approx(5.0),
        pytest.approx(6.0),
    ]


def test_a_reading_with_no_value_is_not_paired(tmp_path):
    forecast = forecast_file("delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0])
    assert (
        make_pairs(
            tmp_path,
            [forecast],
            [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", None)],
        )
        == []
    )


def test_only_the_forecast_for_the_readings_own_city_is_used(tmp_path):
    forecast = forecast_file("elsewhere", EARLY, "2026-12-15T10:00", [4.0, 6.0])
    raw = tmp_path / "raw"
    write_raw(raw / "forecast", "2026-12-10", "elsewhere", forecast)
    page = [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0)]
    write_raw(
        raw / "measurements",
        "2026-12-15",
        "7",
        measurement_file(7, "2026-12-15T23:00:00+00:00", page, city="delhi"),
    )
    con = connect()
    staging.stage_forecast(con, raw / "forecast", tmp_path / "f.parquet")
    staging.stage_measurements(con, raw / "measurements", tmp_path / "m.parquet")
    count = pairs.build_pairs(
        con,
        tmp_path / "f.parquet",
        tmp_path / "m.parquet",
        [MONITOR],
        tmp_path / "p.parquet",
    )
    assert count == 0


def test_distance_to_the_forecast_grid_cell_is_measured_in_km(tmp_path):
    # the grid cell centre is at (0, 0) and the monitor at (0, 1): one degree of longitude on the equator
    forecast = forecast_file(
        "delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0], cell=(0.0, 0.0)
    )
    result = make_pairs(
        tmp_path,
        [forecast],
        [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0)],
    )
    assert result[0]["distance_km"] == pytest.approx(111.19, abs=0.2)


# ---------- the whole run ----------


def test_running_the_whole_transform_twice_gives_the_same_tables(tmp_path):
    raw, staged = tmp_path / "raw", tmp_path / "staging"
    forecast = forecast_file("delhi", EARLY, "2026-12-15T10:00", [4.0, 6.0, 9.0])
    write_raw(raw / "forecast", "2026-12-15", "delhi", forecast)
    page = [reading("2026-12-15T10:00:00Z", "2026-12-15T11:00:00Z", 8.0)]
    write_raw(
        raw / "measurements",
        "2026-12-15",
        "7",
        measurement_file(7, "2026-12-15T23:00:00+00:00", page),
    )

    first = run.run(raw, staged, [MONITOR])
    before = {
        name: rows(connect(), staged / name, order="ORDER BY ALL")
        for name in ("forecast.parquet", "measurements.parquet", "pairs.parquet")
    }
    second = run.run(raw, staged, [MONITOR])
    after = {
        name: rows(connect(), staged / name, order="ORDER BY ALL") for name in before
    }

    assert first == second
    assert before == after
    assert first["pairs"] == 1
    assert not list(staged.glob("*.tmp"))
