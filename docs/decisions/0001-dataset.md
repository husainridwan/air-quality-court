# 0001: Dataset, city count and negative readings

## Context

The project compares a claim with a measured truth and checks whether the truth can be trusted. It needed a first dataset. The options considered were air quality and UK carbon intensity.

## Decision

- Use air quality (PM2.5): Open-Meteo forecasts against OpenAQ monitor readings.
- Cover 20 cities across the world.
- Mark readings below zero as `suspect`, not rejected.

## Why

- **Air quality over UK carbon:** air quality matters worldwide, while the UK carbon data covers one country. It also brings real data problems to solve: stale sensors, negative values and licences that differ by station.
- **20 cities:** enough for worldwide coverage, and still small enough to check each sensor by hand.
- **Negative readings:** small negatives can be instrument noise in clean air. Keeping them flagged means they stay visible but do not count in the headline score.

## What would change my mind

- I cannot find 20 cities with PM2.5 sensors that are still reporting: reduce the number.
- OpenAQ's or a provider's terms do not allow a public page: change the source.
- The saved forecast snapshots cannot give a fair comparison: rethink the claim side.
