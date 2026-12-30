import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from aqcourt.config import load_yaml
from aqcourt.publish.court import _sources, check, publish, verdict
from aqcourt.transform.common import connect

ROOT = Path(__file__).parents[2]
SCHEMA = json.loads((ROOT / "contracts" / "court_site.schema.json").read_text())
SITE = {
    "window_days": 7,
    "headline_lead_hours": 24,
    "chart_hours": 4,
    "cutoff_ug_m3": 10,
    "mixed_mae_ug_m3": 20,
}
SETTINGS = {"min_readings": 2, "site": SITE}
CITIES = [
    {"city_id": "delhi", "name": "Delhi", "lat": 28.6, "lon": 77.2},
    {"city_id": "oslo", "name": "Oslo", "lat": 59.9, "lon": 10.7},
]
END = datetime(2026, 12, 20, 12, 0)


def pair(
    hours_before_end,
    lead,
    observed,
    forecast,
    sensor=1,
    status="trusted",
    city="delhi",
    kind="low-cost",
):
    at = END - timedelta(hours=hours_before_end)
    error = forecast - observed
    return (city, sensor, at, lead, observed, forecast, error, status, kind)


def run(tmp_path, pairs, readings=(), rejected=()):
    """Write the clean tables the publisher reads, publish, and return the document."""
    con = connect()
    con.execute(
        "CREATE TABLE p (city_id VARCHAR, sensor_id BIGINT, observed_at TIMESTAMP, lead_hours DOUBLE, "
        "observed_value DOUBLE, forecast_value DOUBLE, error DOUBLE, reading_status VARCHAR, kind VARCHAR)"
    )
    if pairs:
        con.executemany("INSERT INTO p VALUES (?,?,?,?,?,?,?,?,?)", pairs)
    data = tmp_path / "data"
    for name in ("clean", "quarantine"):
        (data / name).mkdir(parents=True)
    con.execute(f"COPY p TO '{data}/clean/pairs.parquet' (FORMAT PARQUET)")
    for target, rows in (("clean", readings), ("quarantine", rejected)):
        con.execute(
            "CREATE OR REPLACE TABLE r (city_id VARCHAR, observed_at TIMESTAMP, status VARCHAR, sensor_id BIGINT, value DOUBLE)"
        )
        if rows:
            con.executemany(
                "INSERT INTO r VALUES (?,?,?,?,?)", [(*r, 1, 0.0)[:5] for r in rows]
            )
        con.execute(
            f"COPY r TO '{data}/{target}/measurements.parquet' (FORMAT PARQUET)"
        )
    (data / "staging").mkdir()
    (data / "raw").mkdir()
    (data / "raw" / "one.json").write_text("{}")
    (data / "raw" / "_runs").mkdir()
    (data / "raw" / "_runs" / "log.json").write_text("{}")
    con.execute(
        f"COPY (SELECT 1 AS x) TO '{data}/staging/forecast.parquet' (FORMAT PARQUET)"
    )
    out = tmp_path / "web" / "data" / "cities.json"
    publish(data, CITIES, SETTINGS, out)
    return json.loads(out.read_text())


def city(document, name="delhi"):
    return next(c for c in document["cities"] if c["id"] == name)


def test_the_file_meets_the_site_contract_even_for_a_city_with_no_data(tmp_path):
    document = run(tmp_path, [pair(0, 5, 100, 80), pair(1, 5, 100, 80)])
    Draft202012Validator(SCHEMA).validate(document)
    empty = city(document, "oslo")
    assert (empty["verdict"], empty["bias"], empty["claim"], empty["truth"]) == (
        None,
    ) * 4
    assert empty["n"] == 0 and empty["mae"] == [None, None, None]


def test_claim_minus_truth_is_the_bias(tmp_path):
    pairs = [
        pair(0, 5, 100, 80),
        pair(1, 5, 50, 20),
        pair(1, 15, 50, 40),
        pair(2, 30, 10, 999),
    ]
    delhi = city(run(tmp_path, pairs))
    assert delhi["claim"] - delhi["truth"] == pytest.approx(delhi["bias"])
    assert (delhi["claim"], delhi["truth"], delhi["bias"]) == (55.0, 75.0, -20.0)
    assert delhi["n"] == 2  # the reading predicted twice counts once


def test_old_forecasts_stay_out_of_the_headline_but_appear_by_notice(tmp_path):
    pairs = [
        pair(0, 5, 100, 90),
        pair(1, 5, 100, 90),
        pair(0, 30, 100, 40),
        pair(1, 30, 100, 40),
    ]
    delhi = city(run(tmp_path, pairs))
    assert delhi["bias"] == -10.0
    assert delhi["mae"] == [10.0, 60.0, None]


def test_suspect_readings_are_never_scored(tmp_path):
    pairs = [pair(0, 5, 100, 90), pair(1, 5, 0, 90, status="suspect")]
    assert city(run(tmp_path, pairs))["truth"] == 100.0


def test_readings_older_than_the_window_are_left_out(tmp_path):
    pairs = [pair(0, 5, 10, 10), pair(1, 5, 10, 10), pair(8 * 24, 5, 500, 10)]
    delhi = city(run(tmp_path, pairs))
    assert delhi["truth"] == 10.0 and delhi["n"] == 2


def test_the_series_has_one_slot_per_hour_and_gaps_are_null(tmp_path):
    document = run(
        tmp_path, [pair(0, 5, 10, 12), pair(2, 5, 30, 33), pair(2, 5, 50, 55, sensor=2)]
    )
    delhi = city(document)
    assert document["chart"] == {"start": "2026-12-20T09:00:00Z", "hours": 4}
    assert delhi["t"] == [None, 40.0, None, 10.0]  # two sensors are averaged
    assert delhi["f"] == [None, 44.0, None, 12.0]


def test_evidence_counts_the_readings_in_the_window(tmp_path):
    readings = [
        ("delhi", END, "trusted"),
        ("delhi", END, "suspect"),
        ("delhi", END - timedelta(days=9), "trusted"),
    ]
    document = run(
        tmp_path, [pair(0, 5, 10, 12)], readings, [("delhi", END, "rejected")]
    )
    assert city(document)["ev"] == [1, 1, 1]


@pytest.mark.parametrize(
    ("bias", "mae", "expected"),
    [
        (-10.1, 30, "u"),
        (10.1, 30, "o"),
        (10, 20, "h"),
        (-10, 20.1, "m"),
        (None, None, None),
    ],
)
def test_the_verdict_uses_the_configured_cut_offs(bias, mae, expected):
    assert verdict(bias, mae, SITE) == expected


def test_publishing_with_no_pairs_is_an_error_not_an_empty_site(tmp_path):
    with pytest.raises(ValueError, match="no pairs"):
        run(tmp_path, [])


def test_the_real_settings_have_every_site_value():
    settings = load_yaml(ROOT / "config" / "scoring.yml")
    assert set(SITE) <= set(settings["site"])


def test_a_notice_bucket_with_too_few_readings_is_left_blank(tmp_path):
    pairs = [pair(0, 5, 100, 90), pair(1, 5, 100, 90), pair(0, 30, 100, 40)]
    assert city(run(tmp_path, pairs))["mae"] == [10.0, None, None]


def test_the_three_headline_numbers_add_up_after_rounding(tmp_path):
    pairs = [pair(0, 5, 10.44, 8.05), pair(1, 5, 10.34, 8.14)]
    delhi = city(run(tmp_path, pairs))
    assert delhi["bias"] == round(delhi["claim"] - delhi["truth"], 1)


def test_too_little_evidence_gets_numbers_but_no_verdict(tmp_path):
    delhi = city(run(tmp_path, [pair(0, 5, 100, 10)]))
    assert delhi["enough"] is False and delhi["verdict"] is None
    assert delhi["bias"] == -90.0


def test_a_series_of_the_wrong_length_is_never_published(tmp_path):
    document = run(tmp_path, [pair(0, 5, 10, 12), pair(1, 5, 10, 12)])
    city(document)["t"].pop()
    with pytest.raises(ValueError, match="chart series"):
        check(document)


def test_each_provider_is_credited_once():
    monitor = {"provider": "AirNow", "licence": "US Public Domain"}
    assert _sources([{"monitors": [monitor, monitor]}, {"monitors": [monitor]}]) == [
        monitor
    ]


def test_the_page_reads_the_published_file_and_carries_no_data_of_its_own():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "fetch('data/cities.json'" in page and 'id="data"' not in page


def test_the_run_counts_come_from_the_files(tmp_path):
    readings = [
        ("delhi", END, "trusted"),
        ("delhi", END - timedelta(days=9), "suspect"),
    ]
    counts = run(
        tmp_path, [pair(0, 5, 10, 12)], readings, [("delhi", END, "rejected")]
    )["run"]
    assert (
        counts["readings"],
        counts["trusted"],
        counts["suspect"],
        counts["rejected"],
    ) == (3, 1, 1, 1)
    assert (counts["raw_files"], counts["forecast_rows"], counts["pairs"]) == (1, 1, 1)


def test_the_drawing_is_offered_only_when_the_file_exists(tmp_path):
    settings = {**SETTINGS, "site": {**SITE, "diagram": "a/pipeline.svg"}}
    run(tmp_path, [pair(0, 5, 10, 12)])
    out = tmp_path / "web" / "data" / "cities.json"
    assert publish(tmp_path / "data", CITIES, settings, out)["diagram"] is None
    (tmp_path / "web" / "a").mkdir()
    (tmp_path / "web" / "a" / "pipeline.svg").write_text("<svg/>")
    assert (
        publish(tmp_path / "data", CITIES, settings, out)["diagram"] == "a/pipeline.svg"
    )


def yesterday(hours_before_end, value, city="delhi"):
    return (city, END - timedelta(hours=hours_before_end + 24), "trusted", 1, value)


def test_the_simple_guess_is_scored_on_the_same_readings(tmp_path):
    pairs = [pair(0, 5, 100, 70), pair(1, 5, 100, 130), pair(2, 5, 100, 500)]
    history = [yesterday(0, 90.0), yesterday(1, 96.0)]  # no value for the third reading
    delhi = city(run(tmp_path, pairs, history))
    assert delhi["base"] == {"n": 2, "forecast_miss": 30.0, "guess_miss": 7.0}


def test_too_few_shared_readings_means_no_comparison(tmp_path):
    document = run(
        tmp_path, [pair(0, 5, 100, 70), pair(1, 5, 100, 70)], [yesterday(0, 90.0)]
    )
    assert city(document)["base"] is None and document["baseline"]["n"] == 0


def test_a_held_city_has_numbers_and_a_reason_but_no_verdict(tmp_path):
    settings = {
        **SETTINGS,
        "site": {**SITE, "held": {"delhi": "Sensor under review. "}},
    }
    pairs = [pair(0, 5, 100, 10), pair(1, 5, 100, 10)]
    run(tmp_path, pairs, [yesterday(0, 90.0), yesterday(1, 90.0)])
    out = tmp_path / "web" / "data" / "cities.json"
    document = publish(tmp_path / "data", CITIES, settings, out)
    delhi = city(document)
    assert delhi["verdict"] is None and delhi["held"] == "Sensor under review."
    assert delhi["bias"] == -90.0
    assert (
        document["baseline"]["left_out"] == ["Delhi"] and document["baseline"]["n"] == 0
    )
    assert document["baseline"]["with_held"]["n"] == 2


def verdict_is_provisional(tmp_path, *sensors):
    """Publish Delhi with the given (sensor_id, kind) pairs and return (has a verdict, provisional)."""
    pairs = [
        pair(hour, 5, 100, 50, sensor=sensor, kind=kind)
        for sensor, kind in sensors
        for hour in (0, 1)
    ]
    delhi = city(run(tmp_path, pairs))
    return delhi["verdict"] is not None, delhi["provisional"]


def test_one_low_cost_sensor_gives_a_provisional_verdict(tmp_path):
    assert verdict_is_provisional(tmp_path, (1, "low-cost")) == (True, True)


def test_one_reference_monitor_is_enough(tmp_path):
    assert verdict_is_provisional(tmp_path, (1, "reference")) == (True, False)


def test_two_low_cost_sensors_are_enough(tmp_path):
    got = verdict_is_provisional(tmp_path, (1, "low-cost"), (2, "low-cost"))
    assert got == (True, False)


def test_a_publish_that_fails_leaves_the_old_file_untouched(tmp_path):
    run(tmp_path, [pair(0, 5, 100, 80), pair(1, 5, 100, 80)])
    out = tmp_path / "web" / "data" / "cities.json"
    before = out.read_bytes()
    broken = [{**CITIES[0], "lat": "not a number"}, CITIES[1]]
    with pytest.raises(ValidationError):
        publish(tmp_path / "data", broken, SETTINGS, out)
    assert out.read_bytes() == before


def test_longer_notice_is_set_against_an_older_reading(tmp_path):
    # 30 h notice: the value 2 days before counts, the better one from 1 day before must not
    history = [yesterday(0, 100.0), yesterday(1, 100.0)]
    history += [
        ("delhi", END - timedelta(hours=h + 48), "trusted", 1, 60.0) for h in (0, 1)
    ]
    document = run(tmp_path, [pair(0, 30, 100, 70), pair(1, 30, 100, 130)], history)
    under_a_day, one_day, two_days = city(document)["notice"]
    assert under_a_day is None and two_days is None
    assert one_day == {
        "n": 2,
        "forecast_miss": 30.0,
        "guess_miss": 40.0,
        "forecast_rmse": 30.0,
        "guess_rmse": 40.0,
        "skill": 0.25,
    }


def test_a_perfect_guess_gives_no_skill_score(tmp_path):
    pairs = [pair(0, 5, 100, 70), pair(1, 5, 100, 110)]
    document = run(tmp_path, pairs, [yesterday(0, 100.0), yesterday(1, 100.0)])
    first = city(document)["notice"][0]
    assert first["skill"] is None
    assert first["forecast_rmse"] > first["forecast_miss"] == 20.0


def test_a_held_city_is_left_out_of_the_pooled_notice_figures(tmp_path):
    settings = {**SETTINGS, "site": {**SITE, "held": {"delhi": "Under review."}}}
    pairs = [pair(0, 5, 100, 70), pair(1, 5, 100, 70)]
    run(tmp_path, pairs, [yesterday(0, 90.0), yesterday(1, 90.0)])
    out = tmp_path / "web" / "data" / "cities.json"
    publish(tmp_path / "data", CITIES, settings, out)
    document = json.loads(out.read_text())
    assert city(document)["notice"][0]["n"] == 2
    assert document["baseline"]["notice"] == [None, None, None]
