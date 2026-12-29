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

## dbt failed (CI or Airflow)

- **Confirm:** the log names the model or test and the number of failing rows.
- **Fix:** run `make transform && make dbt` locally and correct the model or the data rule.

## The published site is wrong (rollback)

- A failed build or publish leaves the previous site in place, so nothing is needed for those.
- For a wrong but successful build: `git revert <commit>` and `git push`. The site rebuilds from the same raw data.
- Raw data is never edited, so there is nothing to restore there.

## Scheduled workflows stopped

GitHub disables schedules in a public repository after 60 days without activity. Re-enable them on the Actions tab.
