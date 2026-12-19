"""Small helpers shared by the transform steps."""

import os
from pathlib import Path

import duckdb


def connect() -> duckdb.DuckDBPyConnection:
    """An in-memory DuckDB whose session clock is UTC, so no cast silently shifts a time."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    return con


def quote(path: Path) -> str:
    """A path made safe to put inside a SQL string: single quotes doubled."""
    escaped_path = str(path).replace("'", "''")
    return f"'{escaped_path}'"


def raw_pattern(root: Path) -> str:
    """The glob for every saved file under root/date=*/, or an error if there are none."""
    if not any(root.glob("date=*/*.json")):
        raise FileNotFoundError(f"no raw files under {root}")
    return str(root / "date=*" / "*.json")


def write_parquet(con: duckdb.DuckDBPyConnection, query: str, out: Path) -> int:
    """Run the query and save the result as a Parquet file, all or nothing. Return the row count."""
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = out.with_name(f"{out.name}.tmp")
    try:
        con.execute(f"COPY ({query}) TO {quote(temporary_path)} (FORMAT PARQUET)")
        count_row = con.execute(
            f"SELECT count(*) FROM read_parquet({quote(temporary_path)})"
        ).fetchone()
        if count_row is None:
            raise RuntimeError("DuckDB did not return the Parquet row count")
        count = count_row[0]
        os.replace(temporary_path, out)
        return count
    finally:
        temporary_path.unlink(missing_ok=True)
