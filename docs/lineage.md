# Lineage and matching rules

## From source to screen

```mermaid
flowchart LR
  OM[Open-Meteo forecasts] --> RF[raw forecast JSON]
  OA[OpenAQ readings] --> RM[raw measurement JSON]
  RF --> SF[staging forecast]
  RM --> SM[staging measurements]
  SM --> G{8 quality rules}
  G --> C[clean]
  G --> Q[quarantine]
  SF --> P[pairs]
  C --> P
  P --> S[scored]
  P --> D{dbt tests}
  S --> D
  D -- pass --> J[cities.json]
  C --> J
  Q --> J
  P --> J
  J --> W[website]
```

The site's numbers come from `pairs` (and reading counts from clean and quarantine), worked out in
`src/aqcourt/publish/court.py`. The `scored` and dbt tables cover **all history**, so they differ from the site.

## Matching rules

1. **Times** are UTC.
2. **The moment judged** is the middle of the measured hour.
3. **The forecast** at that moment is interpolated between the two hourly values around it, from one snapshot.
4. **No hindsight:** only forecast hours after the snapshot was fetched are used.
5. **Notice** is the middle of the measured hour minus our fetch time. The source gives no issue time.
6. **One reading counts once** per notice bucket: several snapshots are averaged first.
7. **The site** uses the newest 7 days, trusted readings only, and under 24 h notice for claim and truth.
8. **Bias** is the rounded claim minus the rounded truth, so the three numbers on screen add up.
9. **A verdict** needs 30 readings and no hold. Bias below -10 is understated, above 10 overstated; otherwise a
   typical miss above 20 misses both ways, else it holds up.
10. **Provisional:** the only sensor is a low-cost one.
11. **The guess** for comparison repeats the same sensor's trusted reading from the same hour, 1 day earlier for
    forecasts under 24 h ahead, 2 days for 24 to 48 h and 3 days for 48 to 72 h. Both are scored on the same readings.
12. **Skill** is 1 minus forecast miss over guess miss. Errors are pooled across cities first (held cities out),
    then divided. Below 30 readings, or with a guess miss of zero, there is no figure.

The numbers in rules 7 to 9 live in `config/scoring.yml`.

## Trace one number

Lagos's claim, truth and reading count, worked out by hand. Run `make transform publish` first, then
`uv run python` and pass this to `duckdb.sql(...)`:

```sql
WITH recent AS (
    SELECT * FROM 'data/clean/pairs.parquet'
    WHERE observed_at > (SELECT max(observed_at) - INTERVAL 7 DAY FROM 'data/clean/pairs.parquet')
),
per_reading AS (
    SELECT sensor_id, observed_at, avg(forecast_value) AS claim, any_value(observed_value) AS truth
    FROM recent
    WHERE city_id = 'lagos' AND reading_status = 'trusted' AND lead_hours < 24
    GROUP BY sensor_id, observed_at
)
SELECT count(*) AS n, round(avg(claim), 1) AS claim, round(avg(truth), 1) AS truth FROM per_reading
```

Compare with the `lagos` entry in `web/data/cities.json`. To go further back, a row in `pairs` names its
`sensor_id`, `observed_at` and `fetched_at`, which lead to the raw files.
