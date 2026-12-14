from datetime import UTC, datetime

import pytest

from aqcourt.selection import pick_best, rejection_reason

NOW = datetime(2026, 12, 13, tzinfo=UTC)
RULES = {
    "min_hours": 540,
    "min_age_days": 365,
    "min_distinct_values": 3,
    "allowed_licences": ["US Public Domain", "UK OGL"],
}


def candidate(**changes):
    good = {
        "first": "2020-01-01T00:00:00Z",
        "hours": 700,
        "distinct": 40,
        "is_mobile": False,
        "licences": ["US Public Domain"],
        "is_monitor": True,
        "distance_m": 1000,
    }
    return good | changes


def test_good_sensor_passes():
    assert rejection_reason(candidate(), RULES, NOW) is None


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"is_mobile": True}, "mobile"),
        ({"first": "2026-06-01T00:00:00Z"}, "too_new"),
        ({"first": None}, "too_new"),
        ({"hours": 539}, "incomplete"),
        ({"distinct": 1}, "stuck"),
        ({"licences": []}, "licence"),
        ({"licences": ["CC BY-NC 4.0"]}, "licence"),
    ],
)
def test_each_rule_gives_its_reason(changes, reason):
    assert rejection_reason(candidate(**changes), RULES, NOW) == reason


def test_licence_matches_part_of_a_longer_name():
    named = candidate(licences=['UK OGL "Open Government License"'])
    assert rejection_reason(named, RULES, NOW) is None


def test_pick_best_prefers_reference_then_hours_then_distance():
    low_cost = candidate(is_monitor=False, hours=720, distance_m=1)
    far = candidate(distance_m=9000)
    near = candidate(distance_m=10)
    fuller = candidate(hours=710, distance_m=20000)
    assert pick_best([low_cost, far, near, fuller], 3) == [fuller, near, far]


def test_one_bad_licence_is_enough_to_reject():
    mixed = candidate(licences=["US Public Domain", "CC BY-NC 4.0"])
    assert rejection_reason(mixed, RULES, NOW) == "licence"
