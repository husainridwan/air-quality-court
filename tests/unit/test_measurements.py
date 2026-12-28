import json
from datetime import UTC, datetime

import httpx
import pytest

from aqcourt.ingest import measurements
from aqcourt.ingest.measurements import check_measurements

NOW = datetime(2026, 12, 15, 6, 30, 12, tzinfo=UTC)
SETTINGS = {"max_retries": 0, "requests_per_minute": 60}
MONITOR = {
    "city_id": "nairobi",
    "location_id": 5199863,
    "sensor_id": 13691749,
    "name": "Kihumo Village",
    "kind": "low-cost",
    "provider": "AirGradient",
    "licence": "CC BY 4.0",
}
OTHER = MONITOR | {"city_id": "delhi", "sensor_id": 23534, "kind": "reference"}


def hours(count):
    """A page of OpenAQ hourly rows, in the shape the API documents."""
    rows = [
        {
            "value": 4.0 + i,
            "period": {"datetimeFrom": {"utc": f"2026-12-15T{i:02d}:00:00Z"}},
        }
        for i in range(count)
    ]
    return {"meta": {"page": 1, "limit": 2, "found": count}, "results": rows}


def fake_client(*replies):
    """A client that answers with each reply in turn and records the requests it gets."""
    queue, seen = list(replies), []

    def handler(request):
        seen.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.test/v3",
        headers={"X-API-Key": "secret-key-123"},
    )
    return client, seen


def no_wait(seconds):
    pass


def test_monitors_are_flattened_with_their_city():
    cities = [
        {"city_id": "nairobi", "monitors": [{"sensor_id": 1}, {"sensor_id": 2}]},
        {"city_id": "delhi", "monitors": [{"sensor_id": 3}]},
    ]
    flat = measurements.monitors_from(cities)
    assert [(m["city_id"], m["sensor_id"]) for m in flat] == [
        ("nairobi", 1),
        ("nairobi", 2),
        ("delhi", 3),
    ]


def test_window_is_whole_hours_ending_now():
    assert measurements.time_window(NOW, 3) == (
        "2026-12-12T06:00:00Z",
        "2026-12-15T06:00:00Z",
    )


def test_path_is_partitioned_by_fetch_date(tmp_path):
    path = measurements.snapshot_path(tmp_path, 13691749, NOW)
    assert path == tmp_path / "date=2026-12-15" / "13691749.json"


def test_no_readings_is_a_valid_answer_but_no_results_list_is_not():
    check_measurements({"meta": {}, "results": []})
    for broken in ({}, {"results": None}, {"results": {}}, []):
        with pytest.raises(ValueError):
            check_measurements(broken)


def test_reads_every_page_and_sends_the_key_in_a_header():
    client, seen = fake_client((200, hours(2)), (200, hours(2)), (200, hours(1)))
    pages = measurements.fetch_pages(client, 7, {}, SETTINGS, no_wait, page_size=2)
    assert [len(p["results"]) for p in pages] == [2, 2, 1]
    assert [r.url.params["page"] for r in seen] == ["1", "2", "3"]
    assert all(r.url.params["limit"] == "2" for r in seen)
    assert seen[0].url.path == "/v3/sensors/7/hours"
    assert seen[0].headers["x-api-key"] == "secret-key-123"


def test_a_short_first_page_means_one_request():
    client, seen = fake_client((200, hours(1)))
    measurements.fetch_pages(client, 7, {}, SETTINGS, no_wait, page_size=2)
    assert len(seen) == 1


def test_runaway_paging_is_stopped():
    client, seen = fake_client(*[(200, hours(2))] * 5)
    with pytest.raises(ValueError, match="more than 3 pages"):
        measurements.fetch_pages(
            client, 7, {}, SETTINGS, no_wait, page_size=2, max_pages=3
        )
    assert len(seen) == 3


def test_waits_before_every_request():
    client, _ = fake_client((200, hours(2)), (200, hours(1)))
    waits = []
    measurements.fetch_pages(client, 7, {}, SETTINGS, waits.append, page_size=2)
    assert waits == [pytest.approx(1.1), pytest.approx(1.1)]


def test_second_run_on_the_same_day_changes_nothing(tmp_path):
    client, seen = fake_client((200, hours(1)))
    first = measurements.take_measurements(
        client, MONITOR, SETTINGS, tmp_path, NOW, 3, no_wait
    )
    path = measurements.snapshot_path(tmp_path, MONITOR["sensor_id"], NOW)
    before = path.read_bytes()
    second = measurements.take_measurements(
        client, MONITOR, SETTINGS, tmp_path, NOW, 3, no_wait
    )
    assert (first, second) == ("written", "skipped")
    assert path.read_bytes() == before
    assert len(seen) == 1


def test_saved_file_says_when_what_and_whose_but_never_the_key(tmp_path):
    client, _ = fake_client((200, hours(2)))
    measurements.take_measurements(client, MONITOR, SETTINGS, tmp_path, NOW, 3, no_wait)
    path = measurements.snapshot_path(tmp_path, MONITOR["sensor_id"], NOW)
    saved = json.loads(path.read_text())
    assert saved["fetched_at"] == NOW.isoformat()
    assert saved["params"]["datetime_from"] == "2026-12-12T06:00:00Z"
    assert saved["monitor"] == {
        "name": "Kihumo Village",
        "kind": "low-cost",
        "provider": "AirGradient",
        "licence": "CC BY 4.0",
    }
    assert saved["responses"][0]["results"][0]["value"] == 4.0
    assert "secret-key-123" not in path.read_text()


def test_a_sensor_with_no_readings_is_still_saved(tmp_path):
    client, _ = fake_client((200, hours(0)))
    outcome = measurements.take_measurements(
        client, MONITOR, SETTINGS, tmp_path, NOW, 3, no_wait
    )
    assert outcome == "written"
    assert measurements.snapshot_path(tmp_path, MONITOR["sensor_id"], NOW).exists()


def test_one_failing_sensor_does_not_stop_the_others(tmp_path):
    client, _ = fake_client((500, {}), (200, hours(1)))
    record = measurements.run(
        client, [MONITOR, OTHER], SETTINGS, tmp_path, NOW, 3, no_wait
    )
    assert record["written"] == [OTHER["sensor_id"]]
    assert list(record["failed"]) == [MONITOR["sensor_id"]]
    assert record["aborted"] is None
    assert len(list((tmp_path / "_runs").glob("*.json"))) == 1


def test_a_bad_key_stops_the_whole_run(tmp_path):
    client, seen = fake_client((401, {}), (200, hours(1)))
    record = measurements.run(
        client, [MONITOR, OTHER], SETTINGS, tmp_path, NOW, 3, no_wait
    )
    assert record["aborted"] == "HTTP 401 on sensor 13691749"
    assert len(seen) == 1
    assert record["written"] == []
    assert (tmp_path / "_runs").exists()


def test_a_rate_limit_that_will_not_clear_stops_the_whole_run(tmp_path):
    settings = SETTINGS | {"max_retries": 1}
    client, seen = fake_client((429, {}), (429, {}), (200, hours(1)))
    record = measurements.run(
        client, [MONITOR, OTHER], settings, tmp_path, NOW, 3, no_wait
    )
    assert record["aborted"] == "HTTP 429 on sensor 13691749"
    assert len(seen) == 2


def test_main_refuses_to_run_without_a_key(monkeypatch, capsys):
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
    assert measurements.main([]) == 2
    assert "OPENAQ_API_KEY" in capsys.readouterr().out


def test_a_timeout_on_one_sensor_is_recorded_and_the_rest_continue(tmp_path):
    client, _ = fake_client(httpx.ReadTimeout("too slow"), (200, hours(1)))
    record = measurements.run(
        client, [MONITOR, OTHER], SETTINGS, tmp_path, NOW, 3, lambda _: None
    )
    assert list(record["failed"]) == [MONITOR["sensor_id"]]
    assert record["written"] == [OTHER["sensor_id"]]
    assert (record["status"], record["rows"]) == ("partial", 1)


def test_a_rerun_fills_only_what_a_partial_run_missed(tmp_path):
    client, _ = fake_client(httpx.ReadTimeout("too slow"), (200, hours(1)))
    measurements.run(
        client, [MONITOR, OTHER], SETTINGS, tmp_path, NOW, 3, lambda _: None
    )
    client, seen = fake_client((200, hours(1)))
    record = measurements.run(
        client, [MONITOR, OTHER], SETTINGS, tmp_path, NOW, 3, lambda _: None
    )
    assert record["written"] == [MONITOR["sensor_id"]]
    assert record["skipped"] == [OTHER["sensor_id"]]
    assert len(seen) == 1


def test_an_answer_that_is_not_json_is_recorded_not_fatal(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="<html>")),
        base_url="https://api.test/v3",
    )
    record = measurements.run(
        client, [MONITOR], SETTINGS, tmp_path, NOW, 3, lambda _: None
    )
    assert list(record["failed"]) == [MONITOR["sensor_id"]]
    assert record["status"] == "failed"
    assert not list(tmp_path.glob("date=*/*.json"))
