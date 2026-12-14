# 0002: Feasibility findings and city choice

## Context

Before building ingest, I needed to know what Open-Meteo returns for past days and whether 20 cities have PM2.5 sensors we can use. Tested 12-14 Dec 2026.

## What I found

- **`past_days` is revised.** Between two fetches about 45 hours apart, 19 of 26 comparable hours changed (mean 0.32 µg/m³, largest 1.1). One city and one window, so it shows revision happens, not how large it can get.
- **Sensors:** 20 cities, 43 PM2.5 sensors (µg/m³). Hourly readings in the last 30 days: 549 to 720 out of 720.
- **Type:** 5 reference monitors and 38 low-cost sensors. 37 of the 43 are from AirGradient.
- **Licences of chosen sensors:** CC BY 4.0 (38) and US Public Domain (5).
- **Cities that failed:** London (all 15 sensors under a year old), Accra, Johannesburg, Cairo and Santiago (no sensor passed or none live), Tokyo (licence not on our list), Bogota (no licence listed), Mexico City (incomplete).
- **Some are far from the centre:** Lima 24 km, Jakarta 22 km, Nairobi 15 km.

## Decision

- Save my own forecast snapshot every day. `past_days` is not used as the forecast.
- Use the 20 cities and 43 sensors in `config/cities.yml`.
- Keep low-cost sensors, label every one with its kind, and mention it on the public page.

## Why

Every day without snapshots is history I can't recover. Low-cost sensors are what passed the rules, and checking whether a reading can be trusted is the point of the project.

## What would change my mind

- Low-cost and reference readings disagree badly where I have both.
- Reference monitors I rejected turn out to be usable: stations with no licence listed, Tokyo's government terms (not yet read), or sensors that will soon be a year old.
