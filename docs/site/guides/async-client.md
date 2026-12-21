---
description: "Run many Alma API calls at once from Python with AsyncAlmaAPIClient and bulk_call, paced to stay within Alma's limits."
---

# Async client

`AsyncAlmaAPIClient` sends many Alma calls at once from one `asyncio` event loop. Use it
when a job touches thousands of records and waiting for each call in turn takes hours.
For everyday scripts, the ordinary `AlmaAPIClient` is simpler.

```bash
pip install "almaapitk[async]"   # adds aiohttp
```

Without the extra, `import almaapitk` still works; only constructing the async client
fails, with an `ImportError` that names the extra.

```python
import asyncio
from almaapitk import AsyncAlmaAPIClient, AlmaAPIError

async def main(mms_ids):
    limit = asyncio.Semaphore(5)          # at most 5 calls in flight

    async def fetch(client, mms_id):
        async with limit:
            return await client.get(f"almaws/v1/bibs/{mms_id}")

    async with AsyncAlmaAPIClient("SANDBOX") as client:
        results = await asyncio.gather(
            *(fetch(client, m) for m in mms_ids), return_exceptions=True
        )
    for mms_id, result in zip(mms_ids, results):
        if isinstance(result, AlmaAPIError):
            print(mms_id, "failed:", result.status_code, result.tracking_id)

asyncio.run(main(["<mms_id_1>", "<mms_id_2>"]))
```

## Same as the sync client

- Settings: `environment`, `api_key` (else `ALMA_SB_API_KEY` / `ALMA_PROD_API_KEY`),
  `region`, `host`, `timeout`, `max_retries`, `backoff_factor`.
- Methods: `get`, `post`, `put`, `delete`, with the same arguments.
- Results: `AlmaResponse`; failures raise the same typed errors (`AlmaRateLimitError`,
  `AlmaServerError`, `AlmaResourceNotFoundError`, …) with `alma_code` and `tracking_id`.
  A timeout raises `AlmaTimeoutError` with `request_sent=True`: the outcome of a write is
  unknown.

## Retries, and why writes are different

- A **GET** that gets 429 (too many requests) or a server error is retried up to
  `max_retries` times (default 3). The wait follows Alma's `Retry-After` hint when it sends
  one (capped at 120 seconds), otherwise 1, 2, 4 seconds (`backoff_factor * 2**attempt`).
  On analytics paths a 500 is not retried, because it means the report does not exist.
- **POST, PUT and DELETE are never retried on their own.** A write retried after a server
  error that had in fact gone through can create a record twice. This is stricter than the
  sync client, which retries PUT and DELETE. Turn it on only for writes that are safe to
  repeat: `retry_writes=True` on the client or on one call.
- If the connection drops before Alma answers a write, the call raises `AlmaAPIError` saying
  the outcome is unknown; it is not resent (aiohttp's own silent resend is switched off).
- A call waiting to retry stops with `AlmaAPIError` if the client is closed meanwhile.
- Redirects are not followed: following one would send the request again, unpaced. Alma's
  API does not redirect, so a 3xx answer raises `AlmaAPIError` naming the status.

## Staying under Alma's limits

The async client on its own does not pace itself. Alma allows 50 requests per second in
production and 10 in Sandbox, per institution (and 1500 / 300 per minute). Either cap how
many calls are in flight yourself (the `Semaphore` above), or use `bulk_call` below.

## One operation over many items: `bulk_call`

`bulk_call` runs the same operation over a list of items, several at once, paced, from
ordinary (non-async) code, and hands back what worked and what failed, row by row. Only
the operation itself is written with `async def`.

```python
from almaapitk import AsyncAlmaAPIClient, bulk_call

async def fetch_user(client, user_id):
    response = await client.get(f"almaws/v1/users/{user_id}")
    return response.data

result = bulk_call(AsyncAlmaAPIClient("SANDBOX"), user_ids, fetch_user)

for ok in result.successes:          # in input order
    print(ok.index, ok.item, ok.result["primary_id"])
for err in result.errors:            # in input order
    print(err.index, err.item, type(err.exception).__name__, err.tracking_id)
```

`successes, errors = bulk_call(...)` also works.

- **One failure never stops the batch.** `on_error="collect"` (the default) keeps each
  failure with its position, item, exception and Alma tracking ID. `"skip"` logs and drops
  failures (counted in `result.skipped`). `"raise"` starts no new item after the first
  failure, lets the ones already running finish (stopping a write half way would leave its
  outcome unknown), then raises `BulkCallError`, whose `.result` holds what ran.
- **Pace.** Every request the operations send, retries included, is spaced to
  `throttle_rps` per second: by default 25 in production and 8 in Sandbox, and never above
  Alma's 50 / 10 (a higher value is refused). The per-minute limit (1500 / 300) is kept too,
  so a long Sandbox run settles at 5 per second. The client remembers its last minute of
  requests, so several runs one after another on the same client share that limit. Alma counts all of an institution's jobs
  together, so leave room when other jobs run at the same time.
- **Concurrency.** At most `max_concurrency` operations run at once (default 10).
- **Retries.** As in the client: GETs are retried on 429 and server errors; writes are not.
  `bulk_call` has no switch of its own: for writes that are safe to repeat, build the client
  with `retry_writes=True` or pass `retry_writes=True` on the call inside the operation. Only a
  real `True` or `False` is accepted; a string such as `"false"` is refused.
- **The client.** `bulk_call` opens and closes its connection pool itself; the client stays
  usable for another run. A client whose pool is still open from another event loop is refused
  with `RuntimeError` (close it there, or use a fresh client). Inside async code (a running event loop, e.g. Jupyter), use
  `await bulk_call_async(...)`, which takes the same arguments.

Not included yet: async versions of the domain classes (`Users`, `Acquisitions`, …),
`iter_paged`, `raw_request` and the `rate_limit` pace limit.
