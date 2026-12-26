import copy
import json
from pathlib import Path

import pytest

from aqcourt.quality.contracts import ContractError, check_contract, load_schema

CONTRACTS = Path(__file__).parents[2] / "contracts"
FORECAST_SCHEMA = CONTRACTS / "forecast_snapshot.schema.json"
MEASUREMENT_SCHEMA = CONTRACTS / "measurement_file.schema.json"

GOOD_FORECAST = {
    "city_id": "delhi",
    "fetched_at": "2026-12-19T11:02:18.629158+00:00",
    "response": {
        "latitude": 28.7,
        "longitude": 77.2,
        "hourly_units": {"time": "iso8601", "pm2_5": "\u03bcg/m\u00b3"},
        "hourly": {
            "time": ["2026-12-19T00:00", "2026-12-19T01:00"],
            "pm2_5": [90.6, 95.0],
        },
    },
}

GOOD_MEASUREMENT = {
    "sensor_id": 23534,
    "location_id": 8118,
    "city_id": "delhi",
    "fetched_at": "2026-12-19T11:02:43.176594+00:00",
    "monitor": {
        "kind": "reference",
        "provider": "AirNow",
        "licence": "US Public Domain",
    },
    "responses": [
        {
            "meta": {"found": ">3", "page": 1},
            "results": [
                {
                    "value": 101.0,
                    "coordinates": None,
                    "summary": {"sd": None},
                    "parameter": {
                        "name": "pm25",
                        "units": "\u00b5g/m\u00b3",
                        "displayName": None,
                    },
                    "period": {
                        "datetimeFrom": {"utc": "2026-12-16T10:30:00Z", "local": "x"},
                        "datetimeTo": {"utc": "2026-12-16T11:30:00Z", "local": "x"},
                    },
                }
            ],
        }
    ],
}


def save(root, name, data):
    folder = root / "date=2026-12-19"
    folder.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    (folder / f"{name}.json").write_text(text)


def broken(good, change):
    """A deep copy of a good file with `change(copy)` applied."""
    data = copy.deepcopy(good)
    change(data)
    return data


def test_good_files_pass_even_with_extra_and_null_fields(tmp_path):
    save(tmp_path / "f", "delhi", GOOD_FORECAST)
    save(tmp_path / "m", "23534", GOOD_MEASUREMENT)
    assert check_contract(tmp_path / "f", FORECAST_SCHEMA) == 1
    assert check_contract(tmp_path / "m", MEASUREMENT_SCHEMA) == 1


def test_no_files_is_an_error_not_a_pass(tmp_path):
    with pytest.raises(FileNotFoundError):
        check_contract(tmp_path, FORECAST_SCHEMA)


@pytest.mark.parametrize(
    ("good", "schema", "change", "where"),
    [
        (
            GOOD_FORECAST,
            FORECAST_SCHEMA,
            lambda d: d["response"].pop("hourly"),
            "hourly",
        ),
        (GOOD_FORECAST, FORECAST_SCHEMA, lambda d: d.pop("fetched_at"), "fetched_at"),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d.pop("responses"),
            "responses",
        ),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["monitor"].pop("kind"),
            "kind",
        ),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["responses"][0]["results"][0].pop("value"),
            "value",
        ),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["responses"][0]["results"][0]["period"].pop("datetimeTo"),
            "datetimeTo",
        ),
    ],
)
def test_a_missing_required_field_stops_the_run_and_names_the_file_and_field(
    tmp_path, good, schema, change, where
):
    save(tmp_path, "bad", broken(good, change))
    with pytest.raises(ContractError, match="bad.json") as caught:
        check_contract(tmp_path, schema)
    assert where in str(caught.value)


def test_the_error_says_where_inside_the_file_the_problem_is(tmp_path):
    save(
        tmp_path,
        "bad",
        broken(
            GOOD_MEASUREMENT, lambda d: d["responses"][0]["results"][0].pop("value")
        ),
    )
    with pytest.raises(ContractError, match=r"responses/0/results/0"):
        check_contract(tmp_path, MEASUREMENT_SCHEMA)


@pytest.mark.parametrize(
    ("good", "schema", "change"),
    [
        (
            GOOD_FORECAST,
            FORECAST_SCHEMA,
            lambda d: d["response"]["hourly_units"].update(pm2_5="ppb"),
        ),
        (
            GOOD_FORECAST,
            FORECAST_SCHEMA,
            lambda d: d["response"]["hourly_units"].update(pm2_5="ug/m3"),
        ),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["responses"][0]["results"][0]["parameter"].update(units="ppb"),
        ),
        # looks identical on screen, but it is the Greek mu that Open-Meteo uses, not OpenAQ's micro sign
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["responses"][0]["results"][0]["parameter"].update(
                units="\u03bcg/m\u00b3"
            ),
        ),
        (
            GOOD_MEASUREMENT,
            MEASUREMENT_SCHEMA,
            lambda d: d["responses"][0]["results"][0]["parameter"].update(name="pm10"),
        ),
    ],
)
def test_a_wrong_unit_or_pollutant_is_refused(tmp_path, good, schema, change):
    save(tmp_path, "bad", broken(good, change))
    with pytest.raises(ContractError):
        check_contract(tmp_path, schema)


def test_a_text_value_passes_the_contract_because_one_bad_value_is_a_row_problem(
    tmp_path,
):
    data = broken(
        GOOD_MEASUREMENT, lambda d: d["responses"][0]["results"][0].update(value="n/a")
    )
    save(tmp_path, "texty", data)
    assert check_contract(tmp_path, MEASUREMENT_SCHEMA) == 1


def test_a_null_value_passes_the_contract_because_one_bad_value_is_a_row_problem(
    tmp_path,
):
    data = broken(
        GOOD_MEASUREMENT, lambda d: d["responses"][0]["results"][0].update(value=None)
    )
    save(tmp_path, "null", data)
    assert check_contract(tmp_path, MEASUREMENT_SCHEMA) == 1


def test_a_value_that_is_a_list_is_refused(tmp_path):
    data = broken(
        GOOD_MEASUREMENT, lambda d: d["responses"][0]["results"][0].update(value=[1, 2])
    )
    save(tmp_path, "weird", data)
    with pytest.raises(ContractError):
        check_contract(tmp_path, MEASUREMENT_SCHEMA)


@pytest.mark.parametrize(
    ("field", "value"), [("latitude", 91), ("latitude", -91), ("longitude", 181)]
)
def test_coordinates_outside_the_earth_are_refused(tmp_path, field, value):
    save(
        tmp_path,
        "bad",
        broken(GOOD_FORECAST, lambda d: d["response"].update({field: value})),
    )
    with pytest.raises(ContractError, match=field):
        check_contract(tmp_path, FORECAST_SCHEMA)


def test_a_time_that_is_not_utc_is_refused(tmp_path):
    data = broken(
        GOOD_FORECAST, lambda d: d.update(fetched_at="2026-12-19T12:02:18+01:00")
    )
    save(tmp_path, "local", data)
    with pytest.raises(ContractError, match="fetched_at"):
        check_contract(tmp_path, FORECAST_SCHEMA)


def test_a_file_that_is_not_json_is_named(tmp_path):
    save(tmp_path, "garbled", '{"city_id": "delhi", ')
    with pytest.raises(ContractError, match=r"garbled.json.*not valid JSON"):
        check_contract(tmp_path, FORECAST_SCHEMA)


def test_every_problem_in_every_file_is_reported_together(tmp_path):
    save(tmp_path, "one", broken(GOOD_FORECAST, lambda d: d.pop("city_id")))
    save(tmp_path, "two", broken(GOOD_FORECAST, lambda d: d.pop("fetched_at")))
    with pytest.raises(ContractError, match="2 contract problems") as caught:
        check_contract(tmp_path, FORECAST_SCHEMA)
    assert "one.json" in str(caught.value) and "two.json" in str(caught.value)


def test_a_schema_that_is_itself_wrong_is_caught_before_any_file_is_read(tmp_path):
    bad = tmp_path / "bad.schema.json"
    bad.write_text(json.dumps({"type": "not-a-real-type"}))
    with pytest.raises(Exception, match="not-a-real-type"):
        load_schema(bad)
