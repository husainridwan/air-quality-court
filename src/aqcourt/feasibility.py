"""Small helpers used while choosing data sources and cities."""

from datetime import datetime, timedelta


def changed_hours(
    old: dict, new: dict, after: str, before: str
) -> list[tuple[str, float, float]]:
    """Return (hour, old_value, new_value) where pm2_5 differs between two Open-Meteo responses.

    Only hours strictly between `after` and `before` count: forecasts at the first
    fetch that had become the past by the second. Hours missing from `new` are skipped.

    """
    old_lookup = dict(zip(old["hourly"]["time"], old["hourly"]["pm2_5"]))
    new_lookup = dict(zip(new["hourly"]["time"], new["hourly"]["pm2_5"]))
    result = []
    for hour, new_value in new_lookup.items():
        if after < hour < before:
            old_value = old_lookup.get(hour)
            if old_value is not None and old_value != new_value:
                result.append((hour, old_value, new_value))
    return result


def is_recent_pm25(sensor: dict, now: datetime, max_age_hours: int = 48) -> bool:
    """True if this is a PM2.5 sensor in µg/m³ that reported within max_age_hours."""
    parameter = sensor.get("parameter")
    if not isinstance(parameter, dict):
        return False
    if parameter.get("name") != "pm25" or parameter.get("units") != "µg/m³":
        return False
    datetime_last = sensor.get("datetimeLast")
    if not isinstance(datetime_last, dict):
        return False
    last_updated_str = datetime_last.get("utc")
    if not isinstance(last_updated_str, str) or not last_updated_str:
        return False

    last_updated = datetime.fromisoformat(last_updated_str)
    age = now - last_updated
    return age <= timedelta(hours=max_age_hours)
