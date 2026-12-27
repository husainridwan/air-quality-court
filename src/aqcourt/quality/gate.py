"""Apply configured quality rules to staged sensor readings."""

from pathlib import Path

import duckdb

from aqcourt.config import load_yaml
from aqcourt.transform.common import quote, write_parquet

SEVERITIES = {"suspect", "reject"}


def _above(params: dict) -> str:
    threshold = float(params["above_ug_m3"])
    return f"""
        SELECT sensor_id, observed_at,
               'value exceeds {threshold} ug/m3' AS detail
        FROM staged
        WHERE value > {threshold}
    """


def _below(params: dict) -> str:
    threshold = float(params["below_ug_m3"])
    return f"""
        SELECT sensor_id, observed_at,
               'value is below {threshold} ug/m3' AS detail
        FROM staged
        WHERE value < {threshold}
    """


def _missing(params: dict) -> str:
    codes = ", ".join(str(int(code)) for code in params["codes"])
    if not codes:
        raise ValueError("missing_value codes must not be empty")
    return f"""
        SELECT sensor_id, observed_at, 'value is missing' AS detail
        FROM staged
        WHERE value_text IS NULL OR value IN ({codes})
    """


def _require_empty_params(params: dict, rule_id: str) -> None:
    if params:
        raise ValueError(f"{rule_id} does not accept parameters")


def _unreadable(params: dict) -> str:
    _require_empty_params(params, "unreadable_value")
    return """
        SELECT sensor_id, observed_at, 'value is not numeric' AS detail
        FROM staged
        WHERE value_text IS NOT NULL AND value IS NULL
    """


def _future(params: dict) -> str:
    _require_empty_params(params, "future_time")
    return """
        SELECT sensor_id, observed_at,
               'observed_at is after fetched_at' AS detail
        FROM staged
        WHERE observed_at > fetched_at
    """


def _duplicate(params: dict) -> str:
    _require_empty_params(params, "duplicate_reading")
    return """
        SELECT sensor_id, observed_at,
               'multiple readings for this sensor and hour' AS detail
        FROM staged
        GROUP BY sensor_id, observed_at
        HAVING count(*) > 1
    """


def _stuck(params: dict) -> str:
    hours = int(params["hours"])
    if hours < 1:
        raise ValueError("stuck_value hours must be positive")
    # A run of zeros can be real clean air. It is believed only when the city's other
    # sensors read low over the same hours, and only up to a limit: a dead sensor
    # that always says 0 must still be caught.
    clean_air = "FALSE"
    if "zero_clean_below_ug_m3" in params:
        limit = float(params["zero_clean_below_ug_m3"])
        longest = int(params["zero_hours"])
        if longest <= hours:
            raise ValueError("stuck_value zero_hours must be above hours")
        clean_air = f"""
            r.value = 0 AND r.run_hours < {longest} AND coalesce((
                SELECT avg(o.value) FROM staged AS o
                WHERE o.city_id = r.city_id AND o.sensor_id <> r.sensor_id
                  AND o.observed_at BETWEEN r.first_at AND r.last_at
                  AND o.value >= 0
            ) <= {limit}, FALSE)
        """
    return f"""
        WITH adjacent AS (
            SELECT
                sensor_id,
                city_id,
                observed_at,
                value,
                lag(observed_at) OVER history AS previous_at,
                lag(value) OVER history AS previous_value
            FROM staged
            WHERE value IS NOT NULL
            WINDOW history AS (
                PARTITION BY sensor_id
                ORDER BY observed_at
            )
        ),
        marked AS (
            SELECT
                sensor_id,
                city_id,
                observed_at,
                value,
                CASE
                    WHEN previous_at = observed_at - INTERVAL '1 hour'
                        AND value IS NOT DISTINCT FROM previous_value
                    THEN 0
                    ELSE 1
                END AS starts_run
            FROM adjacent
        ),
        numbered AS (
            SELECT
                sensor_id,
                city_id,
                observed_at,
                value,
                sum(starts_run) OVER (
                    PARTITION BY sensor_id
                    ORDER BY observed_at
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS run_id
            FROM marked
        ),
        runs AS (
            SELECT
                sensor_id,
                run_id,
                count(*) AS run_hours,
                any_value(city_id) AS city_id,
                any_value(value) AS value,
                min(observed_at) AS first_at,
                max(observed_at) AS last_at
            FROM numbered
            GROUP BY sensor_id, run_id
            HAVING count(*) >= {hours}
        ),
        flagged AS (
            SELECT sensor_id, run_id, run_hours
            FROM runs AS r
            WHERE NOT ({clean_air})
        )
        SELECT
            numbered.sensor_id,
            numbered.observed_at,
            'same value for ' || flagged.run_hours || ' hours in a row' AS detail
        FROM numbered
        JOIN flagged USING (sensor_id, run_id)
    """


RULE_SQL = {
    "very_high_value": _above,
    "impossible_high_value": _above,
    "negative_value": _below,
    "missing_value": _missing,
    "unreadable_value": _unreadable,
    "future_time": _future,
    "duplicate_reading": _duplicate,
    "stuck_value": _stuck,
}


def _validate_rule(rule: dict) -> tuple[str, str]:
    rule_id = rule.get("id")
    if not isinstance(rule_id, str) or rule_id not in RULE_SQL:
        raise ValueError(f"unknown rule id: {rule_id}")

    severity = rule.get("severity")
    if not isinstance(severity, str) or severity not in SEVERITIES:
        raise ValueError(f"invalid severity for rule {rule_id}: {severity}")

    params = rule.get("params", {})
    if not isinstance(params, dict):
        raise TypeError(f"params for rule {rule_id} must be a mapping")

    return rule_id, severity


def load_rules(path: Path) -> list[dict]:
    rules = load_yaml(path).get("rules")
    if not isinstance(rules, list):
        raise TypeError("quality rules must contain a rules list")

    for rule in rules:
        if not isinstance(rule, dict):
            raise TypeError("each quality rule must be a mapping")
        _validate_rule(rule)

    return rules


def _sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def apply_gate(
    con: duckdb.DuckDBPyConnection,
    rules: list[dict],
    staged: Path,
    clean: Path,
    quarantine: Path,
    results: Path,
) -> dict:
    con.execute(
        f"CREATE OR REPLACE TEMPORARY VIEW staged AS "
        f"SELECT * FROM read_parquet({quote(staged)})"
    )

    selects = []
    for rule in rules:
        rule_id, severity = _validate_rule(rule)
        params = rule.get("params", {})
        rule_query = RULE_SQL[rule_id](params)
        selects.append(
            f"""
                SELECT
                    sensor_id,
                    observed_at,
                    {_sql_string(rule_id)} AS rule_id,
                    {_sql_string(severity)} AS severity,
                    detail
                FROM ({rule_query}) AS rule_hits
            """
        )

    if selects:
        hits_query = "\nUNION ALL\n".join(selects)
    else:
        hits_query = """
            SELECT
                sensor_id,
                observed_at,
                CAST(NULL AS VARCHAR) AS rule_id,
                CAST(NULL AS VARCHAR) AS severity,
                CAST(NULL AS VARCHAR) AS detail
            FROM staged
            WHERE FALSE
        """
    con.execute(f"CREATE OR REPLACE TEMPORARY TABLE hits AS {hits_query}")

    con.execute(
        """
        CREATE OR REPLACE TEMPORARY TABLE verdict AS
        SELECT
            sensor_id,
            observed_at,
            CASE
                WHEN bool_or(severity = 'reject') THEN 'rejected'
                ELSE 'suspect'
            END AS status,
            list_sort(list(DISTINCT rule_id)) AS rule_ids
        FROM hits
        GROUP BY sensor_id, observed_at
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMPORARY TABLE judged AS
        SELECT
            staged.*,
            coalesce(verdict.status, 'trusted') AS status,
            coalesce(verdict.rule_ids, []::VARCHAR[]) AS rule_ids
        FROM staged
        LEFT JOIN verdict USING (sensor_id, observed_at)
        """
    )

    write_parquet(
        con,
        """
        SELECT * EXCLUDE (rule_ids), rule_ids AS flags
        FROM judged
        WHERE status <> 'rejected'
        """,
        clean,
    )
    write_parquet(
        con,
        """
        SELECT * EXCLUDE (rule_ids), rule_ids AS reasons
        FROM judged
        WHERE status = 'rejected'
        """,
        quarantine,
    )
    write_parquet(con, "SELECT * FROM hits", results)

    counts = con.execute(
        """
        SELECT
            count(*) FILTER (WHERE status = 'trusted'),
            count(*) FILTER (WHERE status = 'suspect'),
            count(*) FILTER (WHERE status = 'rejected')
        FROM judged
        """
    ).fetchone()
    if counts is None:
        raise RuntimeError("DuckDB did not return the gate summary")

    by_rule = {rule["id"]: 0 for rule in rules}
    for rule_id, count in con.execute(
        "SELECT rule_id, count(*) FROM hits GROUP BY rule_id"
    ).fetchall():
        by_rule[rule_id] = count

    return {
        "trusted": counts[0],
        "suspect": counts[1],
        "rejected": counts[2],
        "by_rule": by_rule,
    }
