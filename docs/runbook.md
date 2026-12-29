# Runbook

What to do when the pipeline misbehaves. Start from the open **Pipeline alert** issue, then find the symptom.
Commands run from the repository folder. Close the issue once the check passes.

## Useful commands

```sh
gh run list --limit 10
gh run view <run-id> --log-failed
git fetch origin data && git archive origin/data | tar x -C data/raw
uv run python -m aqcourt.monitoring.health check data/raw
uv run python -m aqcourt.monitoring.health history data/raw/_runs/history.jsonl
```

## Files are missing for a day

- **Confirm:** `health check`; then `gh run list --workflow snapshot.yml`.
- **Fix:** `gh workflow run snapshot.yml`. It collects only what is missing for today.
- **Check:** `health check` reports 0 problems.
- **Note:** a forecast from a past day cannot be collected again. Record the gap in `docs/incidents/`.

## Collection did not start on time

- **Confirm:** no `workflow_dispatch` run at the expected time.
- **Cause, usually:** the access token used by the outside scheduler expired. GitHub's own schedule is a slow backup.
- **Fix:** create a new token (this repository only, Actions read and write) and put it in the scheduler.
- **Check:** the scheduler's test button returns success and a new run appears.

## HTTP 401 or 429 from OpenAQ

- **Confirm:** the run log says `stopped early`.
- **401:** the key in the repository's Actions secrets is wrong or revoked. Replace it.
- **429:** too many requests. Wait an hour, then run the workflow once.

## Some sensors failed

- **Effect:** "Daily collection" is marked failed and an alert opens. The site is still rebuilt from what arrived.
- **Fix:** rerun `gh workflow run snapshot.yml` later; only the missing sensors are fetched.
- **If it persists:** check the sensor on OpenAQ and consider removing it from `config/cities.yml`.

## Row volume is far below usual

- **Confirm:** `health history`, and open a few of the day's files.
- **Likely causes:** sensors offline, or the source returning shorter answers.
- **Fix:** usually none. If it lasts, review the sensors.

## Every forecast failed: "must be numbers" or "mostly empty"

- **Confirm:** the run log in `forecast/_runs` shows the same message for all cities.
- **Cause seen on 29 Dec 2026:** the source returned `null` for the last hours of its 5-day forecast.
- **Fix:** open one response in a browser and see where the nulls are. A short empty tail is accepted by the code.
- **Check:** rerun the collection; `health check` reports 0 problems.

## A contract failed

- **Confirm:** the log names the file and the field.
- **Fix:** the source changed shape. Decide how to read the new shape, then change the contract and code together.
  Never loosen a contract only to make the run pass.

## dbt failed (publishing, CI or Airflow)

While publishing, a failed dbt test stops the update: the previous site stays up and an alert opens.

- **Confirm:** the log names the model or test and the number of failing rows.
- **Fix:** run `make transform && make dbt` locally and correct the model or the data rule.

## The published site is wrong (rollback)

- A failed build or publish leaves the previous site in place, so nothing is needed for those.
- For a wrong but successful build: `git revert <commit>` and `git push`. The site rebuilds from the same raw data.
- Raw data is normally never edited. The one exception is below.

## One bad raw file blocks every publish

Every build reads all raw files, so one broken file keeps failing until it is removed.

- **Confirm:** the log of "Publish the court" names the file.
- **Path:** drop the `data/raw/` at the start of the path in the log. The `data` branch begins at `forecast/` or
  `measurements/`.
- **Fix:** remove only that file, in a new commit. Git history keeps the old copy.

```sh
git fetch origin data
git worktree add ../data-fix origin/data
git -C ../data-fix rm <measurements/date=.../file.json>
git -C ../data-fix commit -m "Remove unreadable file"
git -C ../data-fix push origin HEAD:data
git worktree remove ../data-fix
gh workflow run pages.yml      # a push to the data branch does not publish by itself
```

- **Do not** revert the whole day's commit: its other forecasts cannot be collected again.
- **Then:** if the file is from today, rerun the collection. Write a note in `docs/incidents/`.

## Rebuild everything from scratch

Every table and the site can be rebuilt from the `data` branch, with no API key. The second command deletes your
local raw files, so run it only if everything in them is also on the `data` branch:

```sh
git fetch origin data
rm -rf data/raw/forecast data/raw/measurements && mkdir -p data/raw
git archive origin/data | tar x -C data/raw
make transform && make dbt && make publish
```

The bucket width and the minimum count are set twice, in `config/scoring.yml` and `dbt/dbt_project.yml`.
Change both, or the "SQL equals Python" test blocks publishing.

## Scheduled workflows stopped

GitHub disables schedules in a public repository after 60 days without activity. Re-enable them on the Actions tab.
