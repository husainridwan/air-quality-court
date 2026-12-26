"""Show every raw copy of one reading, and what the quality gate decided.

uv run python scripts/show_reading.py 14152910 "2026-12-19 12:00"
"""

import json
import sys
from pathlib import Path

import duckdb

sensor_id, observed_at = int(sys.argv[1]), sys.argv[2]
wanted = observed_at.replace(" ", "T") + ":00Z"

print(f"raw copies of sensor {sensor_id} at {observed_at}:")
for path in sorted(Path("data/raw/measurements").glob(f"date=*/{sensor_id}.json")):
    saved = json.loads(path.read_text())
    for page in saved["responses"]:
        for reading in page["results"]:
            if reading["period"]["datetimeFrom"]["utc"] == wanted:
                print(
                    f"  {path.parent.name}  fetched {saved['fetched_at'][:19]}  value {reading['value']!r}"
                )

con = duckdb.connect()
con.execute("SET TimeZone = 'UTC'")
for table, columns in (
    ("clean/measurements", "value, status, flags"),
    ("quarantine/measurements", "value, value_text, status, reasons"),
    ("clean/qc_result", "rule_id, severity, detail"),
):
    found = con.execute(
        f"SELECT {columns} FROM 'data/{table}.parquet' WHERE sensor_id = ? AND observed_at = ?",
        [sensor_id, observed_at],
    ).fetchall()
    print(f"{table}: {found if found else '-'}")
