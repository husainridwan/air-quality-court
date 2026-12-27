# The Air Quality Court: the website

Run it over http (double-clicking `index.html` will not load the 3D room):

    make publish    # write web/data/cities.json from the scored data
    make site       # then open http://localhost:8000

The page reads everything from `data/cities.json`; if that file is missing, it says so.

**Publishing:** `.github/workflows/pages.yml` rebuilds the data and deploys this folder to GitHub Pages
after each successful daily collection, and on pushes that change the site or the pipeline.
Switch it on once: repository Settings, Pages, Source: GitHub Actions.

## What is where

| Path | What it is |
|---|---|
| `index.html` | the page, its styles, chart, globe and docket |
| `court.js` | the 3D room: air colours, haze, scale, gavel, camera |
| `a/` | models, textures, lighting and fonts. The large `.json` files are 3D models: do not reformat them |
| `data/cities.json` | written by `aqcourt.publish.court`, not committed |

The Blender scripts that built the room are in `../design/` (only needed to change the room).

## data/cities.json

Its shape is fixed by `contracts/court_site.schema.json`. The settings are under `site:` in `config/scoring.yml`.

- `sitting.start`, `sitting.end`: first and last reading used
- `chart.start`, `chart.hours`: what the hourly series cover
- `rules`: the cut-offs the verdicts used
- `sources`: monitor providers and licences, shown in the footer
- `run`: counts for the Pipeline section (all data collected, not only the sitting)
- `diagram`: your own pipeline drawing. `web/a/pipeline.svg` is drawn by `python3 design/pipeline_diagram.py`; edit that script, or replace the file with your own export. Wide screens show it instead of the stage boxes
- per city:
  - `verdict`: `u` understated, `o` overstated, `m` misses both ways, `h` holds up, `null` not enough evidence
  - `claim`, `truth`, `bias`: forecasts made under 24 h ahead against the same readings, so `claim - truth = bias`
  - `f`, `t`: hourly forecast and measured values, `null` where there is no trusted reading
  - `mae`: typical miss for forecasts made 0-24, 24-48 and 48-72 h ahead
  - `ev`: readings `[trusted, suspect, rejected]`

  - `held`: why a verdict is being withheld (from `site.held` in `config/scoring.yml`), else `null`
  - `base`: forecast and "same hour yesterday" misses on the same readings
- `baseline`: those comparisons pooled over the cities that are not held

A value that cannot be computed is `null`. Nothing is filled in.

## Credits and licences

Bust, chandeliers, chair, books and surfaces: Poly Haven (CC0). Coastlines: Natural Earth. three.js 0.160 (MIT).
Structure from the "Ghost Gallery" walk-in reference by Motionsites-AI.
Melodrama, Stardom and Synonym are Indian Type Foundry fonts under the ITF Free Font License
(https://www.fontshare.com/licenses/itf-ffl). The page loads them from Fontshare's service; any local copies in `a/` are ignored by git.
