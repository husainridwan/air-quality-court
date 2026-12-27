import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from aqcourt.quality.gate import apply_gate, load_rules
from aqcourt.transform.common import connect
from aqcourt.transform.staging import stage_measurements

RULES = load_rules(Path(__file__).parents[2] / "config" / "quality_rules.yml")
START = datetime(2026, 12, 15, 0, 0)
FETCHED = datetime(2026, 12, 16, 12, 0)


def hour(n):
    return START + timedelta(hours=n)


def row(sensor, n, value, text="auto", fetched=FETCHED, observed=None):
    """One staged reading at hour n. `text` is the raw text of the value (auto = the number as text)."""
    if text == "auto":
        text = None if value is None else str(value)
    at = observed or hour(n)
    return (
        sensor,
        "delhi",
        1,
        "low-cost",
        "P",
        "L",
        fetched,
        at,
        at + timedelta(hours=1),
        value,
        text,
        1,
        False,
    )


COLUMNS = (
    "sensor_id BIGINT, city_id VARCHAR, location_id BIGINT, kind VARCHAR, provider VARCHAR, licence VARCHAR, "
    "fetched_at TIMESTAMP, observed_at TIMESTAMP, observed_to TIMESTAMP, value DOUBLE, value_text VARCHAR, "
    "n_versions BIGINT, value_changed BOOLEAN"
)


def judge(tmp_path, readings, rules=RULES):
    """Save the readings as a staged table, run the gate, and return everything it wrote."""
    con = connect()
    con.execute(f"CREATE TABLE staged_rows ({COLUMNS})")
    con.executemany(
        "INSERT INTO staged_rows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", readings
    )
    staged = tmp_path / "staged.parquet"
    con.execute(f"COPY staged_rows TO '{staged}' (FORMAT PARQUET)")
    out = {
        name: tmp_path / f"{name}.parquet"
        for name in ("clean", "quarantine", "results")
    }
    summary = apply_gate(
        con, rules, staged, out["clean"], out["quarantine"], out["results"]
    )

    def table(name, columns):
        return con.execute(
            f"SELECT {columns} FROM read_parquet('{out[name]}') ORDER BY ALL"
        ).fetchall()

    return summary, table


def verdicts(tmp_path, readings):
    """{(sensor, hour_number): (status, reasons-or-flags)} for every reading."""
    _, table = judge(tmp_path, readings)
    found = {}
    for sensor, at, status, flags in table(
        "clean", "sensor_id, observed_at, status, flags"
    ):
        found[(sensor, int((at - START).total_seconds() // 3600))] = (status, flags)
    for sensor, at, status, reasons in table(
        "quarantine", "sensor_id, observed_at, status, reasons"
    ):
        found[(sensor, int((at - START).total_seconds() // 3600))] = (status, reasons)
    return found


def test_an_ordinary_reading_is_trusted_and_has_no_flags(tmp_path):
    assert verdicts(tmp_path, [row(1, 0, 12.5)]) == {(1, 0): ("trusted", [])}


@pytest.mark.parametrize(
    ("value", "text", "status", "reasons"),
    [
        (600.0, "auto", "suspect", ["very_high_value"]),
        (20000.0, "auto", "rejected", ["impossible_high_value", "very_high_value"]),
        (-3.0, "auto", "suspect", ["negative_value"]),
        (-999.0, "auto", "rejected", ["missing_value", "negative_value"]),
        (None, "auto", "rejected", ["missing_value"]),
        (None, "n/a", "rejected", ["unreadable_value"]),
        (500.0, "auto", "trusted", []),
        (0.0, "auto", "trusted", []),
    ],
)
def test_each_value_rule_gives_the_agreed_verdict(
    tmp_path, value, text, status, reasons
):
    got = verdicts(tmp_path, [row(1, 0, value, text)])[(1, 0)]
    assert got == (status, reasons)


def test_a_reading_that_starts_after_it_was_fetched_is_rejected(tmp_path):
    future = row(1, 0, 5.0, fetched=FETCHED, observed=FETCHED + timedelta(hours=3))
    _, table = judge(tmp_path, [future])
    assert table("quarantine", "reasons") == [(["future_time"],)]


def test_the_worst_result_wins_when_several_rules_fire(tmp_path):
    summary, table = judge(tmp_path, [row(1, 0, 20000.0)])
    assert summary["rejected"] == 1 and summary["suspect"] == 0
    assert table("results", "rule_id, severity") == [
        ("impossible_high_value", "reject"),
        ("very_high_value", "suspect"),
    ]


def test_six_equal_hours_in_a_row_are_all_suspect(tmp_path):
    readings = [row(1, n, 7.5) for n in range(6)]
    got = verdicts(tmp_path, readings)
    assert {key: value for key, value in got.items()} == {
        (1, n): ("suspect", ["stuck_value"]) for n in range(6)
    }


def test_five_equal_hours_are_still_trusted(tmp_path):
    got = verdicts(tmp_path, [row(1, n, 7.5) for n in range(5)])
    assert {status for status, _ in got.values()} == {"trusted"}


def test_a_missing_hour_breaks_the_run(tmp_path):
    readings = [row(1, n, 7.5) for n in (0, 1, 2, 4, 5, 6)]  # hour 3 is absent
    assert {status for status, _ in verdicts(tmp_path, readings).values()} == {
        "trusted"
    }


def test_a_change_of_value_breaks_the_run(tmp_path):
    readings = (
        [row(1, n, 7.5) for n in range(3)]
        + [row(1, 3, 8.0)]
        + [row(1, n, 7.5) for n in range(4, 7)]
    )
    assert {status for status, _ in verdicts(tmp_path, readings).values()} == {
        "trusted"
    }


def test_each_sensor_is_judged_on_its_own_history(tmp_path):
    steady = [row(1, n, 7.5) for n in range(6)]
    varied = [row(2, n, 7.5 + n) for n in range(6)]
    got = verdicts(tmp_path, steady + varied)
    assert {key[0] for key, (status, _) in got.items() if status == "suspect"} == {1}


def test_two_different_readings_for_one_hour_are_both_rejected(tmp_path):
    clash = [row(1, 0, 5.0), row(1, 0, 9.0)]
    summary, table = judge(tmp_path, clash)
    assert summary["rejected"] == 2
    assert table("quarantine", "reasons") == [(["duplicate_reading"],)] * 2


def test_nothing_is_lost_or_invented(tmp_path):
    readings = [
        row(1, 0, 5.0),
        row(1, 1, 600.0),
        row(1, 2, None),
        row(1, 3, 20000.0),
        row(1, 4, 6.0),
    ]
    summary, table = judge(tmp_path, readings)
    clean = table("clean", "count(*)")[0][0]
    quarantined = table("quarantine", "count(*)")[0][0]
    assert clean + quarantined == len(readings)
    assert (summary["trusted"], summary["suspect"], summary["rejected"]) == (2, 1, 2)
    assert (
        summary["by_rule"]["very_high_value"] == 2
        and summary["by_rule"]["missing_value"] == 1
    )


def test_a_rejected_reading_never_reaches_the_clean_table(tmp_path):
    _, table = judge(tmp_path, [row(1, 0, 5.0), row(1, 1, None)])
    assert table("clean", "status") == [("trusted",)]
    assert table("quarantine", "status") == [("rejected",)]


def test_staged_text_value_reaches_the_unreadable_rule(tmp_path):
    raw = tmp_path / "raw"
    folder = raw / "date=2026-12-15"
    folder.mkdir(parents=True)
    reading = {
        "value": "n/a",
        "period": {
            "datetimeFrom": {"utc": "2026-12-15T00:00:00Z"},
            "datetimeTo": {"utc": "2026-12-15T01:00:00Z"},
        },
    }
    payload = {
        "sensor_id": 1,
        "location_id": 1,
        "city_id": "delhi",
        "fetched_at": "2026-12-16T12:00:00Z",
        "monitor": {"kind": "low-cost", "provider": "P", "licence": "L"},
        "responses": [{"results": [reading]}],
    }
    (folder / "1.json").write_text(json.dumps(payload), encoding="utf-8")

    con = connect()
    staged = tmp_path / "staged.parquet"
    stage_measurements(con, raw, staged)
    outputs = {
        name: tmp_path / f"{name}.parquet"
        for name in ("clean", "quarantine", "results")
    }
    summary = apply_gate(
        con, RULES, staged, outputs["clean"], outputs["quarantine"], outputs["results"]
    )
    reasons = con.execute(
        f"SELECT reasons FROM read_parquet('{outputs['quarantine']}')"
    ).fetchall()

    assert reasons == [(["unreadable_value"],)]
    assert summary["by_rule"]["unreadable_value"] == 1
    assert summary["by_rule"]["missing_value"] == 0


def test_unknown_rule_ids_and_severities_are_refused(tmp_path):
    bad_id = tmp_path / "a.yml"
    bad_id.write_text("rules:\n  - id: nonsense\n    severity: reject\n")
    with pytest.raises(ValueError, match="unknown rule id: nonsense"):
        load_rules(bad_id)
    bad_severity = tmp_path / "b.yml"
    bad_severity.write_text("rules:\n  - id: missing_value\n    severity: maybe\n")
    with pytest.raises(ValueError, match="severity"):
        load_rules(bad_severity)


def test_changing_a_threshold_in_the_rules_changes_the_verdict(tmp_path):
    stricter = [dict(rule) for rule in RULES]
    for rule in stricter:
        if rule["id"] == "very_high_value":
            rule["params"] = {"above_ug_m3": 100}
    summary, _ = judge(tmp_path, [row(1, 0, 150.0)], rules=stricter)
    assert summary["suspect"] == 1


def zeros_beside(tmp_path, neighbour, hours=8):
    """Sensor 1 reads 0 for `hours`; sensor 2, in the same city, reads `neighbour` plus a wobble."""
    later = hour(200)
    readings = [row(1, n, 0.0, fetched=later) for n in range(hours)]
    if neighbour is not None:
        readings += [row(2, n, neighbour + n % 2, fetched=later) for n in range(hours)]
    got = verdicts(tmp_path, readings)
    return {status for (sensor, _), (status, _) in got.items() if sensor == 1}


def test_zeros_are_clean_air_when_the_neighbours_read_low(tmp_path):
    assert zeros_beside(tmp_path, 2.0) == {"trusted"}


def test_zeros_stay_suspect_when_the_neighbours_read_high(tmp_path):
    assert zeros_beside(tmp_path, 40.0) == {"suspect"}


def test_zeros_stay_suspect_when_nothing_can_vouch(tmp_path):
    assert zeros_beside(tmp_path, None) == {"suspect"}


def test_very_long_zeros_stay_suspect_even_in_clean_air(tmp_path):
    assert zeros_beside(tmp_path, 2.0, hours=72) == {"suspect"}


def test_a_repeated_value_above_zero_is_still_stuck(tmp_path):
    readings = [row(1, n, 3.0) for n in range(8)] + [
        row(2, n, 2.0 + n % 2) for n in range(8)
    ]
    got = verdicts(tmp_path, readings)
    assert {status for (sensor, _), (status, _) in got.items() if sensor == 1} == {
        "suspect"
    }
