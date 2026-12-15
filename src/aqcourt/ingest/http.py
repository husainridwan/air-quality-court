"""One polite way to GET JSON, shared by every ingest job."""

import time
from collections.abc import Callable

import httpx


def get_json(
    client: httpx.Client,
    url: str,
    params: dict,
    *,
    max_retries: int,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """GET url and return the decoded JSON.

    Retry 429, 5xx and network errors, waiting 5, 10, 20... seconds.
    Raise at once for any other error status, and after the last retry.
    """

    if max_retries < 0:
        raise ValueError("max_retries must be non-negative")

    for attempt in range(max_retries + 1):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            retryable = isinstance(exc, httpx.RequestError) or (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code in {429} | set(range(500, 600))
            )
            if attempt == max_retries or not retryable:
                raise
            sleep(5 * 2**attempt)

    raise RuntimeError("request retry loop exited without a response")
