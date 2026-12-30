# The Air Quality Court

Every day a model forecasts the fine dust (PM2.5) that 20 cities will breathe. This project puts those
forecasts on trial against what ground monitors measured, and checks whether the monitors can be believed.

**Live site:** <https://husainridwan.github.io/air-quality-court/>

## What it has found so far

**Repeating an earlier reading was closer than the forecast, at one, two and three days' notice.** For 22 to 29
December 2026, across 19 cities (Beijing is held out while its sensor is in doubt):

| Forecast made | Compared with | Forecast miss | Guess miss | Skill |
|---|---|---|---|---|
| under 24 h ahead | same hour 1 day earlier | 15.0 | 11.1 | -0.36 |
| 24 to 48 h ahead | 2 days earlier | 14.7 | 13.3 | -0.10 |
| 48 to 72 h ahead | 3 days earlier | 15.2 | 14.0 | -0.09 |

Misses are mean absolute errors in µg/m³. Skill is 1 minus forecast miss over guess miss.

- The forecast does not improve with less notice here; the guess does, so the gap is widest under a day ahead.
- It is one week of one season, and hourly readings are far from independent.
- The guess has an advantage: it uses the same sensor it is judged by. A forecast describes a grid area,
  a sensor one spot.

The website recomputes this every day for the latest seven days, so its figures move.

## The pipeline

![Pipeline diagram](web/a/pipeline.svg)

| Stage | What happens |
|---|---|
| Collect | GitHub Actions saves Open-Meteo forecasts and OpenAQ readings as raw JSON on the `data` branch |
| Check | JSON Schema contracts stop the run if a source changes shape |
| Judge the readings | 8 rules mark each one trusted, suspect or rejected |
| Model | DuckDB tables; dbt rebuilds the scores in SQL and tests that they equal the Python ones |
| Publish | only if the dbt tests pass: one contract-checked JSON file, deployed to GitHub Pages |
| Orchestrate | GitHub Actions runs the public site. An Airflow DAG runs the same chain locally |

BigQuery holds a copy of the clean tables, loaded by hand into a free sandbox with
`scripts/export_bigquery.py`; it matched the source on counts and errors. The site does not read it.

Planned, not built: object storage, automatic warehouse loads, a year of history, PySpark.

## Judgement calls

- **A run of zeros is not a broken sensor by itself.** A repeated value for 6 hours is suspect, except
  zeros shorter than 72 hours while the city's other sensors average 10 µg/m³ or less.
- **Beijing has no verdict.** Its only sensor reads far below the forecast, and nothing independent shows
  which is wrong.
- **Claim, truth and bias use the same readings**, so claim minus truth equals the bias.
- **One low-cost sensor gives only a provisional verdict.** A single reference monitor, or two sensors, gives a full one.

## Limits

- Several cities rest on a single sensor, and most sensors are low-cost ones.
- GitHub's own schedule started hours late here
  ([GitHub says it can be delayed](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)),
  so an outside scheduler starts the collection and GitHub's schedule is the backup. Each forecast records when it was really fetched, so notice times stay correct.
- This is a study of forecast accuracy, not health advice.

## Operating it

Each run is logged, row counts are kept on the `data` branch, and a GitHub issue is opened when a run fails or
a collection is incomplete or unusually small. See [docs/runbook.md](docs/runbook.md).

- [Data dictionary](docs/data-dictionary.md): what one row means in every table.
- [Lineage and matching rules](docs/lineage.md): how a number on the site is worked out.

## Run it

You need [uv](https://docs.astral.sh/uv/), `make` and git. No API key is needed to rebuild from the
collected data.

```sh
make setup
git fetch origin data
mkdir -p data/raw
git archive origin/data | tar x -C data/raw
make transform      # contracts, quality gate, pairs, scores
make dbt            # SQL models and their tests
make publish        # web/data/cities.json
make site           # http://localhost:8000
make test
```

Airflow (needs Docker):

```sh
export AIRFLOW_UID=$(id -u)
docker compose -f airflow/compose.yaml up -d --build
```

Collecting new readings needs your own OpenAQ key in `.env`; see `.env.example`.

## Data sources and credits

- **Forecasts:** [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api), from
  Copernicus Atmosphere Monitoring Service (CAMS) models. CC BY 4.0, free for non-commercial use.
- **Readings:** [OpenAQ](https://openaq.org/), from AirGradient and IQAir (CC BY 4.0) and AirNow (US
  public domain).
- **Site:** 3D assets from Poly Haven (CC0); coastlines from Natural Earth; three.js (MIT); structure from
  the "Ghost Gallery" walk-in reference by Motionsites-AI; fonts by Indian Type Foundry via Fontshare;
  logos in the diagram are trademarks of their owners.
