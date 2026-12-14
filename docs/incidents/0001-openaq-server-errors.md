# 0001: OpenAQ server errors stopped the city search

**What happened.** The sensor search crashed midway with HTTP 500 from OpenAQ on one sensor's hourly readings.

**Impact.** The run stopped and the remaining cities were never searched.

**Cause.** The script raised on any HTTP error, so one failing sensor ended the whole run.

**Fix.** I ensured a retry 429, any 5xx or network errors with waits of 5, 10 & 20 seconds, then skip that item and carry on. A bad key or bad request still stops at once. The result file is saved after each city.

**Result.** On the next run, 9 station requests failed all retries (while searching for stations in Bangkok). They were skipped, the run finished with 20 of 20 cities, and Bangkok still had three usable sensors.

**Still weak.** Skipped items are only printed but a real pipeline should record them.
