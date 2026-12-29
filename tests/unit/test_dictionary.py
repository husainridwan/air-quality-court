from aqcourt.monitoring.dictionary import differences, documented

DOC = """## Clean
### `data/clean/a.parquet`
One row per thing.

| Column | Meaning |
|---|---|
| `id` | the key |

## Other files
| `not_a_column` | outside any table section |
"""


def test_columns_are_read_from_their_own_section_only():
    assert documented(DOC) == {"data/clean/a.parquet": ["id"]}


def test_every_kind_of_drift_is_reported():
    real = {"data/clean/a.parquet": ["id", "new"], "extra": ["x"]}
    assert differences(documented(DOC), real) == [
        "extra: not documented",
        "data/clean/a.parquet: column new is not documented",
    ]
