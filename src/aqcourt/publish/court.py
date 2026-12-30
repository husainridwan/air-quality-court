"""Write web/data/cities.json, the only data the website reads.

uv run python -m aqcourt.publish.court

Nothing is made up here: a number that cannot be computed is written as null.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator

from aqcourt.config import load_yaml
from aqcourt.transform.common import connect, quote

DATA = Path("data")
CITIES = Path("config/cities.yml")
SCORING = Path("config/scoring.yml")
OUT = Path("web/data/cities.json")
RULES = Path("config/quality_rules.yml")
CONTRACT = Path(__file__).parents[3] / "contracts" / "court_site.schema.json"
LEAD_BUCKETS = 3  # the page shows 0-24, 24-48 and 48-72 hours ahead


def verdict(bias: float | None, mae: float | None, site: dict) -> str | None:
    """'u' understated, 'o' overstated, 'm' misses both ways, 'h' holds up, None if unknown."""
    if bias is None or mae is None:
        return None
    if bias < -site["cutoff_ug_m3"]:
        return "u"
    if bias > site["cutoff_ug_m3"]:
        return "o"
    return "m" if mae > site["mixed_mae_ug_m3"] else "h"


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _iso(moment) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:00Z")


def _headline(con, city_id: str, lead_hours: float) -> dict:
    """Claim, truth, bias and typical miss from the SAME readings, so claim - truth = bias."""
    n, sensors, reference, claim, truth, mae = con.execute(
        """
        SELECT count(*), count(DISTINCT sensor_id), bool_or(kind = 'reference'),
               avg(claim), avg(truth), avg(miss)
        FROM (
            SELECT sensor_id, observed_at, any_value(kind) AS kind,
                   avg(forecast_value) AS claim, any_value(observed_value) AS truth,
                   avg(abs(error)) AS miss
            FROM recent
            WHERE city_id = ? AND reading_status = 'trusted' AND lead_hours < ?
            GROUP BY sensor_id, observed_at
        )
        """,
        [city_id, lead_hours],
    ).fetchone()
    claim, truth = _round(claim), _round(truth)
    return {
        "n": n,
        "sensors": sensors,
        "reference": bool(reference),
        "claim": claim,
        "truth": truth,
        # from the rounded pair, so the three numbers on the page always add up
        "bias": None if claim is None else round(claim - truth, 1),
        "mae_day": _round(mae),
    }


def _by_notice(con, city_id: str, minimum: int) -> list:
    """Typical miss for each 24 h notice bucket; null where there are too few readings."""
    found = {
        bucket: (count, miss)
        for bucket, count, miss in con.execute(
            """
            SELECT bucket, count(*), avg(miss)
            FROM (
                SELECT CAST(floor(lead_hours / 24) AS INTEGER) AS bucket,
                       avg(abs(error)) AS miss
                FROM recent
                WHERE city_id = ? AND reading_status = 'trusted'
                GROUP BY sensor_id, observed_at, bucket
            )
            GROUP BY bucket
            """,
            [city_id],
        ).fetchall()
    }
    return [
        _round(found[b][1]) if b in found and found[b][0] >= minimum else None
        for b in range(LEAD_BUCKETS)
    ]


def _series(con, city_id: str, start, hours: int, lead_hours: float) -> tuple:
    """Two lists of hourly values: forecast and measured, null where there is no trusted reading."""
    rows = con.execute(
        """
        SELECT hour, avg(claim), avg(truth)
        FROM (
            SELECT sensor_id, date_trunc('hour', observed_at) AS hour,
                   avg(forecast_value) AS claim, any_value(observed_value) AS truth
            FROM recent
            WHERE city_id = ? AND reading_status = 'trusted' AND lead_hours < ?
            GROUP BY sensor_id, observed_at
        )
        GROUP BY hour
        """,
        [city_id, lead_hours],
    ).fetchall()
    by_hour = {hour: (claim, truth) for hour, claim, truth in rows}
    slots = [start + timedelta(hours=i) for i in range(hours)]
    forecast = [_round(by_hour[s][0]) if s in by_hour else None for s in slots]
    measured = [_round(by_hour[s][1]) if s in by_hour else None for s in slots]
    return forecast, measured


def _evidence(con, city_id: str, first) -> list[int]:
    """[trusted, suspect, rejected] readings inside the sitting."""
    counts = dict(
        con.execute(
            "SELECT status, count(*) FROM readings WHERE city_id = ? AND observed_at > ? GROUP BY status",
            [city_id, first],
        ).fetchall()
    )
    return [counts.get(key, 0) for key in ("trusted", "suspect", "rejected")]


def _sources(cities: list[dict]) -> list[dict]:
    """Each monitor provider and its licence, once, for the credits on the page."""
    pairs = {
        (m["provider"], m["licence"]) for c in cities for m in c.get("monitors", [])
    }
    return [{"provider": p, "licence": lic} for p, lic in sorted(pairs)]


def _run(con, data: Path) -> dict:
    """What this build of the pipeline handled, counted from its own files."""

    def count(*parts: str) -> int:
        path = quote(data.joinpath(*parts))
        return con.execute(f"SELECT count(*) FROM read_parquet({path})").fetchone()[0]

    statuses = dict(
        con.execute("SELECT status, count(*) FROM readings GROUP BY status").fetchall()
    )
    sensors = con.execute(
        f"SELECT count(DISTINCT sensor_id) FROM read_parquet({quote(data / 'clean' / 'pairs.parquet')})"
    ).fetchone()[0]
    return {
        # the _runs folders hold the collectors' own logs, not data
        "raw_files": sum(
            1 for f in (data / "raw").rglob("*.json") if "_runs" not in f.parts
        ),
        "forecast_rows": count("staging", "forecast.parquet"),
        "readings": sum(statuses.values()),
        "trusted": statuses.get("trusted", 0),
        "suspect": statuses.get("suspect", 0),
        "rejected": statuses.get("rejected", 0),
        "pairs": count("clean", "pairs.parquet"),
        "sensors": sensors,
    }


def _contest(con, city_id: str, bucket: int, below: float) -> dict | None:
    """Forecast against "same hour, some days earlier", on the same trusted readings.

    Bucket 0 is under 24 h notice and is set against the value 1 day before the reading, bucket 1
    against 2 days before, and so on: the newest same-hour value that existed when the forecast
    was made. Values stay unrounded here, so cities can be pooled exactly.
    """
    days_back = bucket + 1
    n, forecast_miss, guess_miss, forecast_sq, guess_sq = con.execute(
        f"""
        SELECT count(*), avg(f.miss), avg(abs(y.value - f.truth)),
               avg(f.square), avg((y.value - f.truth) * (y.value - f.truth))
        FROM (
            SELECT sensor_id, observed_at, any_value(observed_value) AS truth,
                   avg(abs(error)) AS miss, avg(error * error) AS square
            FROM recent
            WHERE city_id = ? AND reading_status = 'trusted'
              AND lead_hours >= ? AND lead_hours < ?
            GROUP BY sensor_id, observed_at
        ) AS f
        JOIN history AS y
          ON y.sensor_id = f.sensor_id
         AND y.observed_at = f.observed_at - INTERVAL {24 * days_back} HOUR
        """,
        [city_id, 24 * bucket, below],
    ).fetchone()
    if not n:
        return None
    return {
        "n": n,
        "forecast_miss": forecast_miss,
        "guess_miss": guess_miss,
        "forecast_sq": forecast_sq,
        "guess_sq": guess_sq,
    }


def _pool(raw: list[dict]) -> dict | None:
    """Join several contests, each weighted by its readings."""
    total = sum(c["n"] for c in raw)
    if not total:
        return None
    keys = ("forecast_miss", "guess_miss", "forecast_sq", "guess_sq")
    return {"n": total, **{k: sum(c["n"] * c[k] for c in raw) / total for k in keys}}


def _scored(raw: dict | None) -> dict | None:
    """The figures the page shows. Skill is the share of the guess's miss that the forecast removes."""
    if raw is None:
        return None
    guess = raw["guess_miss"]
    return {
        "n": raw["n"],
        "forecast_miss": _round(raw["forecast_miss"]),
        "guess_miss": _round(guess),
        "forecast_rmse": _round(raw["forecast_sq"] ** 0.5),
        "guess_rmse": _round(raw["guess_sq"] ** 0.5),
        "skill": None if not guess else round(1 - raw["forecast_miss"] / guess, 2),
    }


def _headline_contest(cities: list[dict]) -> dict:
    """Pool the city comparisons, weighted by readings. Held cities stay out, and are named."""

    def pool(chosen: list[dict]) -> dict:
        total = sum(c["base"]["n"] for c in chosen)
        if not total:
            return {
                "n": 0,
                "cities": 0,
                "wins": 0,
                "forecast_miss": None,
                "guess_miss": None,
            }
        return {
            "n": total,
            "cities": len(chosen),
            "wins": sum(
                c["base"]["forecast_miss"] < c["base"]["guess_miss"] for c in chosen
            ),
            "forecast_miss": _round(
                sum(c["base"]["n"] * c["base"]["forecast_miss"] for c in chosen) / total
            ),
            "guess_miss": _round(
                sum(c["base"]["n"] * c["base"]["guess_miss"] for c in chosen) / total
            ),
        }

    scored = [c for c in cities if c["base"]]
    return {
        **pool([c for c in scored if not c["held"]]),
        "left_out": [c["name"] for c in scored if c["held"]],
        "with_held": pool(scored),
    }


def build_court(con, data: Path, cities: list[dict], settings: dict) -> dict:
    """Read the clean tables and return the whole document for the website."""
    site = settings["site"]
    pairs = quote(data / "clean" / "pairs.parquet")
    end = con.execute(f"SELECT max(observed_at) FROM read_parquet({pairs})").fetchone()[
        0
    ]
    if end is None:
        raise ValueError("no pairs to publish: run the transform first")
    first = end - timedelta(days=site["window_days"])
    # the parameters cannot go inside CREATE VIEW, and `first` is our own timestamp
    con.execute(
        f"CREATE OR REPLACE TEMPORARY VIEW recent AS SELECT * FROM read_parquet({pairs}) "
        f"WHERE observed_at > TIMESTAMP '{first}'"
    )
    clean = quote(data / "clean" / "measurements.parquet")
    rejected = quote(data / "quarantine" / "measurements.parquet")
    con.execute(
        f"CREATE OR REPLACE TEMPORARY VIEW readings AS "
        f"SELECT city_id, observed_at, status FROM read_parquet({clean}) "
        f"UNION ALL SELECT city_id, observed_at, status FROM read_parquet({rejected})"
    )
    # yesterday's values come from all the data, so the sitting's first day is not lost
    con.execute(
        f"CREATE OR REPLACE TEMPORARY VIEW history AS "
        f"SELECT sensor_id, observed_at, value FROM read_parquet({clean}) WHERE status = 'trusted'"
    )
    started = con.execute("SELECT min(observed_at) FROM recent").fetchone()[0]
    chart_start = end.replace(minute=0, second=0, microsecond=0) - timedelta(
        hours=site["chart_hours"] - 1
    )

    out = []
    pooled = [
        [] for _ in range(LEAD_BUCKETS)
    ]  # cities with a verdict allowed, per notice
    for city in cities:
        cid = city["city_id"]
        head = _headline(con, cid, site["headline_lead_hours"])
        forecast, measured = _series(
            con, cid, chart_start, site["chart_hours"], site["headline_lead_hours"]
        )
        enough = head["n"] >= settings["min_readings"]
        held = site.get("held", {}).get(cid)
        code = (
            verdict(head["bias"], head["mae_day"], site)
            if enough and not held
            else None
        )
        contests = []
        for bucket in range(LEAD_BUCKETS):
            below = 24 * (bucket + 1)
            if bucket == 0:
                below = min(below, site["headline_lead_hours"])
            raw = _contest(con, cid, bucket, below)
            if raw and raw["n"] < settings["min_readings"]:
                raw = None
            contests.append(_scored(raw))
            if raw and not held:
                pooled[bucket].append(raw)
        first_day = contests[0]
        out.append(
            {
                "id": cid,
                "name": city["name"],
                "lat": city["lat"],
                "lon": city["lon"],
                "verdict": code,
                "provisional": code is not None
                and head["sensors"] == 1
                and not head["reference"],
                "bias": head["bias"],
                "claim": head["claim"],
                "truth": head["truth"],
                "one": int(head["sensors"] == 1),
                "mixed": int(code == "m"),
                "sensors": head["sensors"],
                "n": head["n"],
                "enough": enough,
                "held": held.strip() if held else None,
                "base": first_day
                and {k: first_day[k] for k in ("n", "forecast_miss", "guess_miss")},
                "notice": contests,
                "f": forecast,
                "t": measured,
                "mae": _by_notice(con, cid, settings["min_readings"]),
                "ev": _evidence(con, cid, first),
            }
        )
    return {
        "sitting": {"start": _iso(started), "end": _iso(end)},
        "chart": {"start": _iso(chart_start), "hours": site["chart_hours"]},
        "rules": {
            "cutoff_ug_m3": site["cutoff_ug_m3"],
            "mixed_mae_ug_m3": site["mixed_mae_ug_m3"],
            "headline_lead_hours": site["headline_lead_hours"],
            "min_readings": settings["min_readings"],
        },
        "sources": _sources(cities),
        "run": _run(con, data),
        "baseline": {
            **_headline_contest(out),
            "notice": [_scored(_pool(raw)) for raw in pooled],
        },
        "cities": out,
    }


def check(document: dict) -> None:
    """Stop before writing anything the page could not rely on."""
    schema = json.loads(CONTRACT.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(document)
    hours = document["chart"]["hours"]
    for city in document["cities"]:
        if len(city["f"]) != hours or len(city["t"]) != hours:
            raise ValueError(f"{city['id']}: the chart series must have {hours} hours")


def publish(
    data: Path, cities: list[dict], settings: dict, out: Path, rules: int = 0
) -> dict:
    """Build the document and write it atomically, so the page never reads half a file."""
    con = connect()
    try:
        document = build_court(con, data, cities, settings)
    finally:
        con.close()
    document["run"]["rules"] = rules
    document["run"]["built_at"] = _iso(datetime.now(UTC))
    # a drawing is shown only when the file really is there
    drawing = settings["site"].get("diagram")
    document["diagram"] = (
        drawing if drawing and (out.parent.parent / drawing).is_file() else None
    )
    check(document)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_name(out.name + ".tmp")
    temporary.write_text(
        json.dumps(document, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, out)
    return document


def main() -> int:
    """Publish from the clean tables and print one line per headline fact."""
    rules = len(load_yaml(RULES)["rules"])
    document = publish(
        DATA, load_yaml(CITIES)["cities"], load_yaml(SCORING), OUT, rules
    )
    cities = document["cities"]
    print(f"sitting:  {document['sitting']['start']} to {document['sitting']['end']}")
    print(
        f"cities:   {len(cities)}, with a verdict: {sum(c['verdict'] is not None for c in cities)}"
    )
    print(f"written:  {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
