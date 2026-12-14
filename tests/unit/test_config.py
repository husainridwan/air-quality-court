from pathlib import Path

import pytest

from aqcourt.config import load_yaml

CONFIG = Path(__file__).resolve().parents[2] / "config"


def test_load_yaml_reads_a_mapping(tmp_path):
    file = tmp_path / "x.yml"
    file.write_text("a: 1\n")
    assert load_yaml(file) == {"a": 1}


def test_load_yaml_rejects_a_list(tmp_path):
    file = tmp_path / "x.yml"
    file.write_text("- 1\n- 2\n")
    with pytest.raises(TypeError):
        load_yaml(file)


def test_load_yaml_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_yaml(tmp_path / "nope.yml")


def test_cities_are_complete():
    for city in load_yaml(CONFIG / "cities.yml")["cities"]:
        assert {
            "city_id",
            "name",
            "country_code",
            "lat",
            "lon",
            "monitors",
        } <= city.keys()
        assert isinstance(city["country_code"], str), city
        assert -90 <= city["lat"] <= 90
        assert -180 <= city["lon"] <= 180


def test_rules_have_unique_ids_and_known_severity():
    rules = load_yaml(CONFIG / "quality_rules.yml")["rules"]
    ids = [rule["id"] for rule in rules]
    assert len(ids) == len(set(ids))
    assert {rule["severity"] for rule in rules} <= {"suspect", "reject"}


def test_openaq_limit_is_respected():
    assert load_yaml(CONFIG / "sources.yml")["openaq"]["requests_per_minute"] <= 60


def test_twenty_cities_each_with_a_usable_monitor():
    cities = load_yaml(CONFIG / "cities.yml")["cities"]
    assert len(cities) == 20
    assert len({city["city_id"] for city in cities}) == 20
    for city in cities:
        assert city["monitors"], city["name"]
        for monitor in city["monitors"]:
            assert {"location_id", "sensor_id", "kind", "licence"} <= monitor.keys()
            assert monitor["licence"], city["name"]
