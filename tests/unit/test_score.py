from datetime import datetime, timedelta
from pathlib import Path

import pytest

from aqcourt.score.scores import build_scores, load_scoring
from aqcourt.transform.common import connect

SETTINGS = {"lead_bucket_hours": 24, "min_readings": 2}
START = datetime(2026, 12, 15, 12, 0)

COLUMNS = (
    "city_id VARCHAR, sensor_id BIGINT, kind VARCHAR, observed_at TIMESTAMP, "
    "fetched_at TIMESTAMP, lead_hours DOUBLE, observed_value DOUBLE, forecast_value DOUBLE, "
    "error DOUBLE, reading_status VARCHAR"
)


def pair(
    sensor,
    hour,
    lead,
    observed,
    forecast,
    status="trusted",
    city="delhi",
    kind="reference",
):
    """One pair: a forecast_value predicted for a reading of observed_value, `lead` hours ahead."""
    at = START + timedelta(hours=hour)
    fetched = at - timedelta(hours=lead)
    return (
        city,
        sensor,
        kind,
        at,
        fetched,
        lead,
        observed,
        forecast,
        forecast - observed,
        status,
    )


def score(tmp_path, pairs, settings=SETTINGS):
    """Save the pairs, score them, and return the two tables as lists of dicts."""
    con = connect()
    con.execute(f"CREATE TABLE p ({COLUMNS})")
    if pairs:
        con.executemany("INSERT INTO p VALUES (?,?,?,?,?,?,?,?,?,?)", pairs)
    source = tmp_path / "pairs.parquet"
    con.execute(f"COPY p TO '{source}' (FORMAT PARQUET)")
    city, kind = tmp_path / "city.parquet", tmp_path / "kind.parquet"
    build_scores(con, source, settings, city, kind)

    def read(path):
        cursor = con.execute(f"SELECT * FROM read_parquet('{path}') ORDER BY ALL")
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    return read(city), read(kind)


def one(rows, **where):
    found = [
        row for row in rows if all(row[key] == value for key, value in where.items())
    ]
    assert len(found) == 1, found
    return found[0]


def test_errors_are_hand_computed_and_the_sign_means_forecast_minus_reading(tmp_path):
    pairs = [
        pair(1, 0, 10, observed=20, forecast=26),
        pair(1, 1, 10, observed=20, forecast=14),
    ]
    city, _ = score(tmp_path, pairs)
    row = one(city, basis="trusted", lead_bucket=0)
    assert row["n_readings"] == 2
    assert row["mae"] == pytest.approx(6.0)  # |+6| and |-6|
    assert row["bias"] == pytest.approx(0.0)  # they cancel
    assert row["rmse"] == pytest.approx(6.0)


def test_a_forecast_that_is_too_low_gives_a_negative_bias(tmp_path):
    city, _ = score(tmp_path, [pair(1, 0, 5, observed=100, forecast=40)])
    assert one(city, basis="trusted")["bias"] == pytest.approx(-60.0)


def test_rmse_punishes_one_big_miss_more_than_mae_does(tmp_path):
    pairs = [
        pair(1, 0, 5, 10, 10),
        pair(1, 1, 5, 10, 10),
        pair(1, 2, 5, 10, 10),
        pair(1, 3, 5, 10, 22),
    ]
    row = one(score(tmp_path, pairs)[0], basis="trusted")
    assert row["mae"] == pytest.approx(3.0)
    assert row["rmse"] == pytest.approx(6.0)  # sqrt(144 / 4)


def test_lead_buckets_split_at_the_edges(tmp_path):
    pairs = [
        pair(1, 0, 23.99, 10, 11),
        pair(1, 1, 24.0, 10, 12),
        pair(1, 2, 47.5, 10, 13),
    ]
    city, _ = score(tmp_path, pairs)
    assert one(city, basis="trusted", lead_bucket=0)["n_readings"] == 1
    assert one(city, basis="trusted", lead_bucket=1)["n_readings"] == 2
    assert one(city, basis="trusted", lead_bucket=1)["lead_label"] == "24 to 48 h"


def test_a_reading_predicted_twice_in_one_bucket_counts_once(tmp_path):
    # the same reading (sensor 1, hour 0), forecast at lead 5 h and 20 h: errors +10 and +2
    pairs = [pair(1, 0, 5, 10, 20), pair(1, 0, 20, 10, 12), pair(1, 1, 5, 10, 11)]
    row = one(score(tmp_path, pairs)[0], basis="trusted", lead_bucket=0)
    assert row["n_readings"] == 2  # not 3
    assert row["mae"] == pytest.approx(
        (6.0 + 1.0) / 2
    )  # that reading averages to 6, the other is 1


def test_the_trusted_basis_ignores_suspect_readings_and_the_all_basis_keeps_them(
    tmp_path,
):
    pairs = [
        pair(1, 0, 5, 10, 12),
        pair(1, 1, 5, 10, 14),
        pair(1, 2, 5, 0, 30, status="suspect"),
    ]
    city, _ = score(tmp_path, pairs)
    assert one(city, basis="trusted")["n_readings"] == 2
    assert one(city, basis="all")["n_readings"] == 3
    assert one(city, basis="all")["mae"] > one(city, basis="trusted")["mae"]


def test_a_group_with_too_few_readings_is_kept_but_marked_not_enough(tmp_path):
    city, _ = score(tmp_path, [pair(1, 0, 5, 10, 11)])
    row = one(city, basis="trusted")
    assert row["n_readings"] == 1 and row["enough"] is False


def test_exactly_the_minimum_number_of_readings_is_enough(tmp_path):
    city, _ = score(
        tmp_path, [pair(1, 0, 5, 10, 11), pair(1, 1, 5, 10, 11)]
    )  # min_readings is 2
    assert one(city, basis="trusted")["enough"] is True


def test_opposite_errors_on_one_reading_do_not_hide_its_absolute_error(tmp_path):
    # one reading, forecast too high at lead 5 h and too low at lead 20 h
    pairs = [pair(1, 0, 5, 10, 20), pair(1, 0, 20, 10, 0)]
    row = one(score(tmp_path, pairs)[0], basis="trusted", lead_bucket=0)
    assert row["mae"] == pytest.approx(10.0)
    assert row["bias"] == pytest.approx(0.0)


def test_cities_and_kinds_are_scored_separately(tmp_path):
    pairs = [
        pair(1, 0, 5, 10, 12, city="delhi", kind="reference"),
        pair(2, 0, 5, 10, 30, city="oslo", kind="low-cost"),
    ]
    city, kind = score(tmp_path, pairs)
    assert one(city, city_id="delhi", basis="trusted")["mae"] == pytest.approx(2.0)
    assert one(city, city_id="oslo", basis="trusted")["mae"] == pytest.approx(20.0)
    assert one(kind, kind="low-cost", basis="trusted")["n_sensors"] == 1


def test_no_pairs_gives_empty_tables_not_a_crash(tmp_path):
    city, kind = score(tmp_path, [])
    assert city == [] and kind == []


def test_a_pair_with_no_error_is_left_out(tmp_path):
    broken = ("delhi", 1, "reference", START, START, 5.0, None, 10.0, None, "trusted")
    city, _ = score(tmp_path, [broken, pair(1, 1, 5, 10, 12)])
    assert one(city, basis="trusted")["n_readings"] == 1


def test_bad_settings_are_refused(tmp_path):
    bad = tmp_path / "s.yml"
    bad.write_text("lead_bucket_hours: 0\nmin_readings: 5\n")
    with pytest.raises(ValueError, match="lead_bucket_hours"):
        load_scoring(bad)
    bad.write_text("lead_bucket_hours: 24\nmin_readings: 0\n")
    with pytest.raises(ValueError, match="min_readings"):
        load_scoring(bad)


def test_the_real_settings_file_loads():
    settings = load_scoring(Path(__file__).parents[2] / "config" / "scoring.yml")
    assert settings["lead_bucket_hours"] == 24 and settings["min_readings"] >= 1
