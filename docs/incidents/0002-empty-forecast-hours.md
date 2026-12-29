# 0002: every forecast rejected (29 Dec 2026)

- **Symptom:** "Daily collection" failed twice; 0 of 20 forecasts saved; readings saved normally.
- **Noticed by:** the failed run and the pipeline alert.
- **Cause:** Open-Meteo returned `null` for the last 11 of 120 hours. The collector accepted numbers only.
  It first ran before 11:00 UTC that day, after the trigger moved to the early morning.
- **Fix:** accept empty hours if at least half are filled; the contract allows `null`.
- **Lesson:** a new run time is a change. Check what "valid" means against the source's real answers.
