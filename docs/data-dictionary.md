# Data dictionary

The **grain** is what one row means. All times are UTC (stored without a time zone). All PM2.5 is in µg/m³.
CI fails if a table or column here stops matching the real one.

```
data branch (raw JSON) -> staging -> clean / quarantine -> pairs -> scored -> cities.json -> website
                                                             \-> dbt models (checks)
```

## Raw files (the `data` branch)

Never edited. A contract in `contracts/` checks each one.

| File | One file is | Holds |
|---|---|---|
| `forecast/date=D/<city>.json` | one city, first successful fetch on day D | five days of hourly forecast; the last hours may be null |
| `measurements/date=D/<sensor>.json` | one sensor, first successful fetch on day D | the last few days of hourly readings |

## Staging

### `data/staging/forecast.parquet`

One row per city, forecast snapshot and forecast hour.

| Column | Meaning |
|---|---|
| `city_id` | City |
| `fetched_at` | When we fetched the snapshot |
| `valid_at` | The hour being forecast |
| `cell_lat` | Latitude of the model's grid cell |
| `cell_lon` | Longitude of the model's grid cell |
| `pm2_5` | Forecast value; can be empty at the far end |

### `data/staging/measurements.parquet`

Normally one row per sensor and hour, newest fetch winning. Conflicting copies from the same fetch are both kept, then rejected as duplicates.

| Column | Meaning |
|---|---|
| `sensor_id` | OpenAQ sensor |
| `city_id` | City |
| `location_id` | OpenAQ station holding the sensor |
| `kind` | `reference` or `low-cost` |
| `provider` | Who runs the sensor |
| `licence` | Licence of its data |
| `fetched_at` | When we fetched this copy |
| `observed_at` | Start of the measured hour |
| `observed_to` | End of the measured hour |
| `value` | PM2.5 in µg/m³; empty if missing or not a number |
| `value_text` | The value exactly as received |
| `n_versions` | Raw rows seen for this sensor and hour; the newest is kept |
| `value_changed` | True if those rows disagreed |

## Judged readings

### `data/clean/measurements.parquet`

One row per sensor and hour that was not rejected. Read by pairing and the site.

| Column | Meaning |
|---|---|
| `sensor_id` | OpenAQ sensor |
| `city_id` | City |
| `location_id` | OpenAQ station holding the sensor |
| `kind` | `reference` or `low-cost` |
| `provider` | Who runs the sensor |
| `licence` | Licence of its data |
| `fetched_at` | When we fetched this copy |
| `observed_at` | Start of the measured hour |
| `observed_to` | End of the measured hour |
| `value` | PM2.5 in µg/m³; empty if missing or not a number |
| `value_text` | The value exactly as received |
| `n_versions` | Raw rows seen for this sensor and hour; the newest is kept |
| `value_changed` | True if those rows disagreed |
| `status` | `trusted` or `suspect` |
| `flags` | Rules that fired; empty list if none |

### `data/quarantine/measurements.parquet`

One row per rejected reading. Kept, never deleted.

| Column | Meaning |
|---|---|
| `sensor_id` | OpenAQ sensor |
| `city_id` | City |
| `location_id` | OpenAQ station holding the sensor |
| `kind` | `reference` or `low-cost` |
| `provider` | Who runs the sensor |
| `licence` | Licence of its data |
| `fetched_at` | When we fetched this copy |
| `observed_at` | Start of the measured hour |
| `observed_to` | End of the measured hour |
| `value` | PM2.5 in µg/m³; empty if missing or not a number |
| `value_text` | The value exactly as received |
| `n_versions` | Raw rows seen for this sensor and hour; the newest is kept |
| `value_changed` | True if those rows disagreed |
| `status` | Always `rejected` |
| `reasons` | Rules that fired |

### `data/clean/qc_result.parquet`

One row per rule that fired on a reading, so one reading can appear twice.

| Column | Meaning |
|---|---|
| `sensor_id` | OpenAQ sensor |
| `observed_at` | Start of the measured hour |
| `rule_id` | Rule in `config/quality_rules.yml` |
| `severity` | `suspect` or `reject` |
| `detail` | Why, in words |

## Pairs and scores

### `data/clean/pairs.parquet`

One row per reading and per forecast snapshot that predicted it. Every number on the site comes from here.

| Column | Meaning |
|---|---|
| `city_id` | City, as in `config/cities.yml` |
| `sensor_id` | OpenAQ sensor |
| `kind` | `reference` or `low-cost` |
| `observed_at` | Start of the measured hour |
| `observed_to` | End of the measured hour |
| `fetched_at` | When the forecast was fetched |
| `lead_hours` | Notice: middle of the measured hour minus `fetched_at` |
| `observed_value` | What the sensor read |
| `forecast_value` | Forecast, interpolated to the middle of the measured hour |
| `error` | `forecast_value` minus `observed_value` |
| `distance_km` | Sensor to the forecast cell's centre |
| `reading_status` | `trusted` or `suspect` |

### `data/scored/score_by_city.parquet`

One row per city, basis and notice bucket, over all history.

| Column | Meaning |
|---|---|
| `city_id` | City |
| `basis` | `trusted`, or `all` (trusted and suspect) |
| `lead_bucket` | 0 = under 24 h notice, 1 = 24 to 48 h, and so on |
| `n_readings` | Readings scored |
| `n_sensors` | Sensors behind them |
| `mae` | Mean absolute error, µg/m³ |
| `bias` | Mean of forecast minus observed; negative means understated |
| `rmse` | Root mean squared error |
| `lead_label` | The bucket in words |
| `enough` | At least `min_readings` readings |

### `data/scored/score_by_kind.parquet`

One row per sensor kind, basis and notice bucket, over all history.

| Column | Meaning |
|---|---|
| `kind` | `reference` or `low-cost` |
| `basis` | `trusted`, or `all` (trusted and suspect) |
| `lead_bucket` | 0 = under 24 h notice, 1 = 24 to 48 h, and so on |
| `n_readings` | Readings scored |
| `n_sensors` | Sensors behind them |
| `mae` | Mean absolute error, µg/m³ |
| `bias` | Mean of forecast minus observed; negative means understated |
| `rmse` | Root mean squared error |
| `lead_label` | The bucket in words |
| `enough` | At least `min_readings` readings |

## dbt models (`data/warehouse/court.duckdb`)

They rebuild the scores in SQL and test the data. The website does not read them.

### `stg_readings`

View: clean and rejected readings together. Only the rows not rejected are guaranteed unique per sensor and hour.

| Column | Meaning |
|---|---|
| `city_id` | City, as in `config/cities.yml` |
| `sensor_id` | OpenAQ sensor |
| `kind` | Sensor kind |
| `observed_at` | Start of the measured hour |
| `value` | The reading |
| `status` | `trusted`, `suspect` or `rejected` |

### `stg_pairs`

View: `pairs`, with the notice bucket added.

| Column | Meaning |
|---|---|
| `city_id` | City, as in `config/cities.yml` |
| `sensor_id` | OpenAQ sensor |
| `kind` | Sensor kind |
| `observed_at` | Start of the measured hour |
| `fetched_at` | Forecast fetch time |
| `lead_hours` | Notice in hours |
| `observed_value` | Reading |
| `forecast_value` | Forecast |
| `error` | Forecast minus reading |
| `distance_km` | Sensor to cell |
| `reading_status` | `trusted` or `suspect` |
| `lead_bucket` | Notice bucket |

### `dim_sensor`

One row per sensor that has a pair.

| Column | Meaning |
|---|---|
| `sensor_id` | Key |
| `city_id` | City |
| `kind` | Sensor kind |
| `distance_km` | One of its distances to a forecast cell |

### `fct_reading_lead`

One row per basis, sensor, hour and notice bucket: several snapshots become one.

| Column | Meaning |
|---|---|
| `city_id` | City, as in `config/cities.yml` |
| `sensor_id` | OpenAQ sensor |
| `observed_at` | Start of the measured hour |
| `lead_bucket` | Notice bucket |
| `basis` | `trusted` or `all` |
| `abs_error` | Mean absolute error of those snapshots |
| `error` | Mean error |
| `squared_error` | Mean squared error |

### `mart_city_score`

One row per city, basis and notice bucket. Must equal `score_by_city`.

| Column | Meaning |
|---|---|
| `city_id` | City |
| `basis` | `trusted`, or `all` (trusted and suspect) |
| `lead_bucket` | 0 = under 24 h notice, 1 = 24 to 48 h, and so on |
| `n_readings` | Readings scored |
| `n_sensors` | Sensors behind them |
| `mae` | Mean absolute error, µg/m³ |
| `bias` | Mean of forecast minus observed; negative means understated |
| `rmse` | Root mean squared error |
| `enough` | At least `min_readings` readings |

### `mart_sensor_trust`

One row per sensor, over all history.

| Column | Meaning |
|---|---|
| `city_id` | City, as in `config/cities.yml` |
| `sensor_id` | OpenAQ sensor |
| `kind` | Sensor kind |
| `n_readings` | Rows, rejected ones included |
| `completeness` | Share of hours with a row since its first |
| `trusted_share` | Share of rows trusted |
| `zero_share` | Share of rows reading exactly zero |
| `n_compared` | Hours compared with another sensor in the city |
| `peer_gap` | Mean distance from the other sensors' average |
| `grade` | `agrees`, `disagrees`, `patchy` or `unproven` |

## Outputs and records

| File | Grain | Described by |
|---|---|---|
| `web/data/cities.json` | one document per build; one entry per city | `contracts/court_site.schema.json` |
| `_runs/history.jsonl` on the `data` branch | one line per collection run | `src/aqcourt/monitoring/health.py` |
| `forecast/_runs/*.json`, `measurements/_runs/*.json` | one file per collector run | `src/aqcourt/ingest/record.py` |
