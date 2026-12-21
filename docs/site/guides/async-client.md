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

## Staying under Alma's limits

The async client does not pace itself. Alma allows 50 requests per second in production
and 10 in Sandbox, per institution. Cap how many calls are in flight (the `Semaphore`
above), and keep Sandbox runs small.

Not included yet: async versions of the domain classes (`Users`, `Acquisitions`, …),
`iter_paged`, `raw_request` and the `rate_limit` pace limit.
