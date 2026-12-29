"""Fail if docs/data-dictionary.md and the real tables disagree about columns.

uv run python -m aqcourt.monitoring.dictionary      (after transform and dbt)
"""

import re
from pathlib import Path

import duckdb

DOC = Path("docs/data-dictionary.md")
WAREHOUSE = Path("data/warehouse/court.duckdb")


def documented(text: str) -> dict[str, list[str]]:
    """Read every "### `name`" section and the first column of its table."""
    tables: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("#"):
            heading = re.match(r"### `([^`]+)`", line)
            current = heading.group(1) if heading else None
            if current:
                tables[current] = []
        elif current and (row := re.match(r"\| `([^`]+)` \|", line)):
            tables[current].append(row.group(1))
    return tables


def actual(warehouse: Path) -> dict[str, list[str]]:
    """Columns of every Parquet file under data/ and every dbt model."""
    tables = {}
    with duckdb.connect() as con:
        for path in sorted(Path("data").glob("*/*.parquet")):
            rows = con.execute(f"DESCRIBE SELECT * FROM '{path}'").fetchall()
            tables[path.as_posix()] = [row[0] for row in rows]
    with duckdb.connect(str(warehouse), read_only=True) as con:
        for (name,) in con.execute("SHOW TABLES").fetchall():
            rows = con.execute(f"DESCRIBE {name}").fetchall()
            tables[name] = [row[0] for row in rows]
    return tables


def differences(doc: dict, real: dict) -> list[str]:
    problems = [f"{name}: not documented" for name in real if name not in doc]
    problems += [
        f"{name}: documented but not built" for name in doc if name not in real
    ]
    for name in sorted(doc.keys() & real.keys()):
        for column in sorted(set(real[name]) - set(doc[name])):
            problems.append(f"{name}: column {column} is not documented")
        for column in sorted(set(doc[name]) - set(real[name])):
            problems.append(f"{name}: column {column} does not exist")
    return problems


def main() -> int:
    real = actual(WAREHOUSE)
    problems = differences(documented(DOC.read_text(encoding="utf-8")), real)
    for problem in problems:
        print(problem)
    print(f"data dictionary: {len(real)} tables, {len(problems)} difference(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
