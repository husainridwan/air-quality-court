import json
from datetime import UTC, datetime

import httpx
import pytest

from aqcourt.ingest import forecast
from aqcourt.ingest.http import get_json

NOW = datetime(2026, 12, 15, 6, 17, tzinfo=UTC)
SETTINGS = {"base_url": "https://example.test/aq", "max_retries": 2, "forecast_days": 5}
CITY = {"city_id": "nairobi", "lat": -1.28, "lon": 36.82}
GOOD = {"hourly": {"time": ["2026-12-15T00:00"], "pm2_5": [4.2]}}


def fake_client(*replies):
    """A client that answers with each reply in turn, and records the requests."""
    queue, seen = list(replies), []

    def handler(request):
        seen.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def no_wait(seconds):
    pass


@pytest.mark.parametrize("first", [(500, {}), (429, {}), httpx.ConnectError("down")])
def test_temporary_failures_are_retried(first):
    client, seen = fake_client(first, (200, {"ok": True}))
    waits = []
    assert get_json(
        client, "https://x.test", {}, max_retries=2, sleep=waits.append
    ) == {"ok": True}
    assert len(seen) == 2
    assert waits == [5]


def test_gives_up_after_the_last_retry():
    client, seen = fake_client((500, {}), (500, {}), (500, {}))
    waits = []
    with pytest.raises(httpx.HTTPStatusError):
        get_json(client, "https://x.test", {}, max_retries=2, sleep=waits.append)
    assert len(seen) == 3
    assert waits == [5, 10]


def test_bad_request_is_not_retried():
    client, seen = fake_client((400, {}))
    with pytest.raises(httpx.HTTPStatusError):
        get_json(client, "https://x.test", {}, max_retries=2, sleep=no_wait)
    assert len(seen) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"hourly": {"time": ["a"]}},
        {"hourly": {"time": ["a", "b"], "pm2_5": [1.0]}},
        {"hourly": {"time": ["a"], "pm2_5": [None]}},
    ],
)
def test_broken_responses_are_rejected(payload):
    with pytest.raises(ValueError):
        forecast.check_forecast(payload)


def answer(*values):
    return {"hourly": {"time": ["t"] * len(values), "pm2_5": list(values)}}


def test_an_unfilled_end_of_the_forecast_is_accepted():
    forecast.check_forecast(answer(1.0, 2.0, 3.0, None))


@pytest.mark.parametrize("values", [(1.0, None, None), (1.0, "2", 3.0)])
def test_a_mostly_empty_or_non_numeric_forecast_is_rejected(values):
    with pytest.raises(ValueError):
        forecast.check_forecast(answer(*values))


def test_path_is_partitioned_by_utc_date(tmp_path):
    path = forecast.snapshot_path(tmp_path, "nairobi", NOW)
    assert path == tmp_path / "date=2026-12-15" / "nairobi.json"


def test_failed_write_keeps_the_old_file_and_leaves_no_debris(tmp_path):
    path = tmp_path / "x.json"
    forecast.write_json_atomic(path, {"version": 1})
    with pytest.raises(TypeError):
        forecast.write_json_atomic(
            path, {"version": object()}
        )  # cannot be written as JSON
    assert json.loads(path.read_text()) == {"version": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_second_run_on_the_same_day_changes_nothing(tmp_path):
    client, seen = fake_client((200, GOOD))
    assert (
        forecast.take_snapshot(client, CITY, SETTINGS, tmp_path, NOW, no_wait)
        == "written"
    )
    path = forecast.snapshot_path(tmp_path, "nairobi", NOW)
    before = path.read_bytes()
    assert (
        forecast.take_snapshot(client, CITY, SETTINGS, tmp_path, NOW, no_wait)
        == "skipped"
    )
    assert path.read_bytes() == before
    assert len(seen) == 1


def test_saved_file_records_when_and_what_was_asked(tmp_path):
    client, _ = fake_client((200, GOOD))
    forecast.take_snapshot(client, CITY, SETTINGS, tmp_path, NOW, no_wait)
    saved = json.loads(forecast.snapshot_path(tmp_path, "nairobi", NOW).read_text())
    assert saved["fetched_at"] == NOW.isoformat()
    assert saved["params"]["forecast_days"] == 5
    assert saved["response"] == GOOD


def test_one_failing_city_does_not_stop_the_others(tmp_path):
    client, _ = fake_client((200, {}), (200, GOOD))
    cities = [CITY | {"city_id": "broken"}, CITY]
    record = forecast.run(client, cities, SETTINGS, tmp_path, NOW, no_wait)
    assert record["written"] == ["nairobi"]
    assert list(record["failed"]) == ["broken"]
    assert not forecast.snapshot_path(tmp_path, "broken", NOW).exists()
    assert len(list((tmp_path / "_runs").glob("*.json"))) == 1
