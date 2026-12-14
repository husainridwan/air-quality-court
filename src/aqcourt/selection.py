"""Decide which sensors are good enough, and which to keep."""

from datetime import datetime


def rejection_reason(candidate: dict, rules: dict, now: datetime) -> str | None:
    """Return why this sensor fails, or None if it passes.

    candidate keys: first (ISO text or None), hours, distinct, is_mobile,
    licences (list of names). Check in this order and return the first failure:
    "mobile", "too_new", "incomplete", "stuck", "licence".
    "licence" means: no licence, or any name that matches nothing in allowed_licences.
    """

    if candidate["is_mobile"]:
        return "mobile"

    first = candidate["first"]
    if first is None:
        return "too_new"
    first_dt = datetime.fromisoformat(first)
    if (now - first_dt).days < rules["min_age_days"]:
        return "too_new"

    if candidate["hours"] < rules["min_hours"]:
        return "incomplete"
    if candidate["distinct"] < rules["min_distinct_values"]:
        return "stuck"

    licences = candidate.get("licences") or []
    # Every licence must be allowed: one restrictive licence is enough to reject.
    if not licences or not all(
        any(allowed in licence for allowed in rules["allowed_licences"])
        for licence in licences
    ):
        return "licence"
    return None


def pick_best(candidates: list[dict], limit: int) -> list[dict]:
    """Return up to `limit` sensors: reference first, then most hours, then nearest.

    candidate keys used: is_monitor, hours, distance_m.
    """
    # Sort by reference first, then hours descending, then distance ascending.
    sorted_candidates = sorted(
        candidates,
        key=lambda c: (
            not c.get("is_monitor", False),
            -c.get("hours", 0),
            c.get("distance_m", float("inf")),
        ),
    )
    return sorted_candidates[:limit]
