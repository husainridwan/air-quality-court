"""Propose cities and PM2.5 sensors. Writes a file for you to review."""

import os
import sys
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml

from aqcourt.config import load_yaml
from aqcourt.feasibility import is_recent_pm25
from aqcourt.selection import pick_best, rejection_reason

SOURCES = load_yaml(Path("config/sources.yml"))["openaq"]
RULES = load_yaml(Path("config/selection.yml"))
OUTPUT = Path("data/raw/feasibility/proposed_cities.yml")
GEOCODER = "https://geocoding-api.open-meteo.com/v1/search"


def get(client: httpx.Client, path: str, params: dict | None = None) -> list[dict]:
    """Call OpenAQ and return "results", retrying temporary failures with growing waits."""
    last_attempt = SOURCES["max_retries"]
    for attempt in range(last_attempt + 1):
        time.sleep(1.1)  # stay under 60 requests a minute
        try:
            response = client.get(path, params=params)
            response.raise_for_status()
            return response.json().get("results", [])
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            # 429 (too many requests) and 5xx (server trouble) may pass; others will not.
            if attempt == last_attempt or (status != 429 and status < 500):
                raise
        except httpx.TransportError:
            if attempt == last_attempt:
                raise
        wait = 5 * 2**attempt
        print(f"  temporary failure on {path}, retrying in {wait}s")
        time.sleep(wait)
    raise RuntimeError("max_retries must be 0 or more")


def is_temporary(error: httpx.HTTPError) -> bool:
    """Server or network trouble we can skip. A bad key or bad request is not."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code >= 500
    return isinstance(error, httpx.TransportError)


def geocode(name: str, country_code: str) -> tuple[float, float] | None:
    """Coordinates of the first match in that country, or None. No key needed."""
    time.sleep(1.1)
    response = httpx.get(
        GEOCODER,
        params={"name": name, "count": 10, "country": country_code},
        timeout=30,
    )
    response.raise_for_status()
    for result in response.json().get("results", []):
        if result.get("country_code") == country_code:
            return result["latitude"], result["longitude"]
    return None


def utc_time(block: dict | None) -> str | None:
    """OpenAQ times look like {"utc": ..., "local": ...}, or are missing."""
    return (block or {}).get("utc")


def stations_near(
    client: httpx.Client, lat: float, lon: float, now: datetime
) -> list[dict]:
    """All stations within 25 km that reported in the last 48 hours, nearest first."""
    stations = []
    for page in range(1, 11):  # results come oldest ID first, so read every page
        batch = get(
            client,
            "locations",
            {
                "coordinates": f"{lat},{lon}",
                "radius": 25000,
                "parameters_id": 2,
                "limit": 100,
                "page": page,
            },
        )
        stations.extend(batch)
        if len(batch) < 100:
            break
    cutoff = now - timedelta(hours=48)
    fresh = [
        station
        for station in stations
        if (last := utc_time(station.get("datetimeLast")))
        and datetime.fromisoformat(last) >= cutoff
    ]
    fresh.sort(key=lambda station: station.get("distance", float("inf")))
    return fresh[: RULES["max_stations_per_city"]]


def candidates_near(
    client: httpx.Client, lat: float, lon: float, now: datetime
) -> list[dict]:
    """One flat dict per live PM2.5 sensor near the point."""
    since = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    candidates = []
    for station in stations_near(client, lat, lon, now):
        try:
            sensors = get(client, f"locations/{station['id']}/sensors")
        except httpx.HTTPError as error:
            if not is_temporary(error):
                raise
            print(f"  skipped station {station['id']}: still failing after retries")
            continue
        for sensor in sensors:
            if not is_recent_pm25(sensor, now):
                continue
            try:
                hourly = get(
                    client,
                    f"sensors/{sensor['id']}/hours",
                    {"datetime_from": since, "limit": 1000},
                )
            except httpx.HTTPError as error:
                if not is_temporary(error):
                    raise
                print(f"  skipped sensor {sensor['id']}: still failing after retries")
                continue
            hours = {
                utc_time((row.get("period") or {}).get("datetimeFrom"))
                for row in hourly
            }
            values = {row.get("value") for row in hourly} - {None}
            coordinates = station.get("coordinates") or {}
            licences = station.get("licenses") or []
            candidates.append(
                {
                    "location_id": station["id"],
                    "sensor_id": sensor["id"],
                    "name": station.get("name") or "",
                    "lat": coordinates.get("latitude"),
                    "lon": coordinates.get("longitude"),
                    "distance_m": station.get("distance", float("inf")),
                    "is_monitor": bool(station.get("isMonitor")),
                    "is_mobile": bool(station.get("isMobile")),
                    "provider": (station.get("provider") or {}).get("name", ""),
                    "licences": [item["name"] for item in licences if item.get("name")],
                    "first": utc_time(sensor.get("datetimeFirst")),
                    "hours": len(hours - {None}),
                    "distinct": len(values),
                }
            )
    return candidates


def save(cities: list[dict], now: datetime) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(
            {"generated_at": now.isoformat(), "cities": cities}, handle, sort_keys=False
        )


def main(resume: bool) -> None:
    now = datetime.now(UTC)
    found = load_yaml(OUTPUT)["cities"] if resume and OUTPUT.exists() else []
    done = {(city["name"], city["country_code"]) for city in found}
    headers = {"X-API-Key": os.environ["OPENAQ_API_KEY"]}
    with httpx.Client(
        base_url=SOURCES["base_url"],
        headers=headers,
        timeout=SOURCES["timeout_seconds"],
    ) as client:
        for city in RULES["cities"]:
            name, country = city["name"], city["country_code"]
            if len(found) >= RULES["target_cities"]:
                break
            if (name, country) in done:
                continue
            try:
                point = geocode(name, country)
                if point is None:
                    print(f"{name}: not found by the geocoder")
                    continue
                candidates = candidates_near(client, *point, now)
            except httpx.HTTPError as error:
                if not is_temporary(error):
                    raise
                print(f"{name}: skipped, still failing after retries")
                continue

            passed, reasons, bad_licences = [], Counter(), Counter()
            for candidate in candidates:
                reason = rejection_reason(candidate, RULES, now)
                if reason is None:
                    passed.append(candidate)
                    continue
                reasons[reason] += 1
                if reason == "licence":
                    bad_licences.update(candidate["licences"] or ["(none)"])
            summary = " ".join(
                f"{key}={value}" for key, value in sorted(reasons.items())
            )
            print(f"{name}: live={len(candidates)} passed={len(passed)} {summary}")
            if bad_licences:
                print(f"  rejected licences: {dict(bad_licences)}")

            if passed:
                best = pick_best(passed, RULES["max_sensors_per_city"])
                found.append(
                    {
                        "name": name,
                        "country_code": country,
                        "lat": point[0],
                        "lon": point[1],
                        "sensors": best,
                    }
                )
                save(found, now)
    print(f"\n{len(found)} of {RULES['target_cities']} cities found -> {OUTPUT}")


if __name__ == "__main__":
    main(resume="--resume" in sys.argv[1:])
