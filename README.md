# Air Quality Court

Air Quality Court checks which PM2.5 forecasts were closest to what ground monitors actually measured in 20 cities, and flags monitor readings that look broken.

## Status

In progress: project setup and configuration are done. No data is collected or scored yet.

## How to run

You need [uv](https://docs.astral.sh/uv/) and `make`.

Set up the project:

```sh
make setup
```

Run the tests:

```sh
make test
```

## Data sources and credits

- **Forecasts:** [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api), based on data from the Copernicus Atmosphere Monitoring Service (CAMS). Free for non-commercial use, with attribution (CC BY 4.0).
- **Measurements:** [OpenAQ](https://openaq.org/). Licences differ by station (for example US Public Domain or ODC-BY), so each station's licence and provider will be recorded and credited.
