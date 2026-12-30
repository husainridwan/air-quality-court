"""Copy two tables to data/export/bigquery/, with every time marked as UTC.

uv run python scripts/export_bigquery.py
"""

from pathlib import Path

import duckdb

OUT = Path("data/export/bigquery")
TABLES = {
    "pairs": (
        "data/clean/pairs.parquet",
        ["observed_at", "observed_to", "fetched_at"],
    ),
    "measurements": (
        "data/clean/measurements.parquet",
        ["observed_at", "observed_to", "fetched_at"],
    ),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    for name, (source, times) in TABLES.items():
        # the stored times are UTC without saying so; this says so
        marked = ", ".join(f"{c} AT TIME ZONE 'UTC' AS {c}" for c in times)
        target = OUT / f"{name}.parquet"
        con.execute(
            f"COPY (SELECT * REPLACE ({marked}) FROM '{source}') "
            f"TO '{target}' (FORMAT PARQUET)"
        )
        result = con.execute(f"SELECT count(*) FROM '{target}'").fetchone()
        if result is None:
            raise RuntimeError(f"Failed to count rows in {target}")
        rows = result[0]
        print(f"{target}: {rows} rows")


if __name__ == "__main__":
    main()
