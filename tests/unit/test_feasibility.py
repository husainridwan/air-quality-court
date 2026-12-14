from datetime import UTC, datetime

from aqcourt.feasibility import changed_hours, is_recent_pm25

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
START, END = "2026-12-12T00:00", "2026-12-13T09:00"


def response(*pairs):
    return {"hourly": {"time": [t for t, _ in pairs], "pm2_5": [v for _, v in pairs]}}


def sensor(name="pm25", units="µg/m³", last: str | None = "2026-12-13T09:00:00Z"):
    return {
        "parameter": {"name": name, "units": units},
        "datetimeLast": {"utc": last} if last else None,
    }


def test_changed_hours_only_reports_differences():
    old = response(("2026-12-12T10:00", 5.0), ("2026-12-12T11:00", 6.0))
    new = response(("2026-12-12T10:00", 5.0), ("2026-12-12T11:00", 9.0))
    assert changed_hours(old, new, START, END) == [("2026-12-12T11:00", 6.0, 9.0)]


def test_changed_hours_ignores_hours_outside_the_window():
    old = response(("2026-12-11T08:00", 5.0), ("2026-12-13T10:00", 5.0))
    new = response(("2026-12-11T08:00", 7.0), ("2026-12-13T10:00", 7.0))
    assert changed_hours(old, new, START, END) == []


def test_changed_hours_skips_hours_missing_from_the_new_response():
    old = response(("2026-12-12T10:00", 5.0))
    assert changed_hours(old, response(), START, END) == []


def test_recent_pm25_sensor_is_accepted():
    assert is_recent_pm25(sensor(), NOW)


def test_stale_sensor_is_rejected():
    assert not is_recent_pm25(sensor(last="2024-09-24T14:00:00Z"), NOW)


def test_wrong_pollutant_or_unit_is_rejected():
    assert not is_recent_pm25(sensor(name="o3", units="ppm"), NOW)
    assert not is_recent_pm25(sensor(units="ppm"), NOW)


def test_sensor_that_never_reported_is_rejected():
    assert not is_recent_pm25(sensor(last=None), NOW)
