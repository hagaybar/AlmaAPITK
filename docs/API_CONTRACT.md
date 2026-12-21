# AlmaAPITK Public API Contract

**Version:** 0.2.0

## Overview

AlmaAPITK provides a Python toolkit for interacting with the Alma ILS (Integrated Library System) API. This document defines the stable public API surface that consumers should rely on.

## Supported Imports

**All consumer code should import from `almaapitk` only:**

```python
# Recommended: Import the package
import almaapitk
client = almaapitk.AlmaAPIClient('SANDBOX')

# Alternative: Import specific symbols
from almaapitk import AlmaAPIClient, AlmaAPIError, AlmaValidationError

# Domain classes for specific operations
from almaapitk import Acquisitions, Users, Admin, BibliographicRecords, ResourceSharing
```

## Public API Symbols

The following symbols are exported and part of the stable public API:

### Core Classes

| Symbol | Type | Description |
|--------|------|-------------|
| `__version__` | str | Package version string (currently "0.2.0") |
| `AlmaAPIClient` | class | Main API client providing HTTP methods (GET, POST, PUT, DELETE), `iter_paged`, `raw_request` (call any Alma path; lower guarantee tier, see `guides/raw-requests.md`), environment management, and authentication |
| `AlmaResponse` | class | Response wrapper with `.data`, `.json()`, `.text()`, `.success`, and `.status_code` properties |
| `AlmaAPIError` | exception | Base exception for Alma API errors with `status_code` and `response` attributes |
| `AlmaValidationError` | exception | Exception for input validation failures (inherits from `ValueError`) |
| `AsyncAlmaAPIClient` | class | Async client (`almaapitk.aio`, issue #282): `await` `get`/`post`/`put`/`delete`, same settings, `AlmaResponse` and error classes as `AlmaAPIClient`. Needs `pip install almaapitk[async]` (aiohttp); `import almaapitk` works without it and the constructor raises `ImportError` naming the extra. GET retried on 429/5xx (`Retry-After` honoured, capped at 120s; else `backoff_factor * 2**attempt`); POST/PUT/DELETE never retried unless `retry_writes=True` (only a real `True`/`False` is accepted; anything else raises `AlmaValidationError`). No pacing. Use as `async with` or `await client.close()`. |
| `bulk_call` | function | `bulk_call(client, items, operation, *, throttle_rps=None, max_concurrency=10, on_error="collect") -> BulkResult` (`almaapitk.aio`, issue #283). Runs `async def operation(client, item)` over `items` from sync code with an `AsyncAlmaAPIClient`. Paces every request (retries included) to `throttle_rps` (default 25 production / 8 Sandbox; above 50 / 10 raises `AlmaValidationError`) and Alma's per-minute limit (1500 / 300). `on_error`: `collect` \| `skip` \| `raise` (raises `BulkCallError` after in-flight items finish). No write-retry switch of its own: writes retry only per the client's or the call's `retry_writes`. Raises `RuntimeError` inside a running loop. |
| `bulk_call_async` | coroutine function | Awaitable form of `bulk_call` for code already in an event loop; same arguments and result; does not close the client's session. |
| `BulkResult` | dataclass | `successes: list[BulkSuccess]`, `errors: list[BulkError]` (input order), `skipped: int`, `not_started: int`; unpacks as `successes, errors`. |
| `BulkSuccess` | dataclass | `index`, `item`, `result`. |
| `BulkError` | dataclass | `index`, `item`, `exception`, `tracking_id` (`None` when the failure did not come from Alma). |
| `BulkCallError` | exception | Raised by `on_error="raise"`; `.error` (first `BulkError`), `.result` (partial `BulkResult`); original exception as `__cause__`. |

### Resource-sharing create outcomes (issue #198)

Raised by a failing `POST /almaws/v1/users/{user_id}/resource-sharing-requests`
(`Users.create_user_rs_request`). All subclass `AlmaRSRequestError`, itself an `AlmaAPIError`.
The codes are typed only on that endpoint; elsewhere they stay a plain `AlmaAPIError`.

| Symbol | Type | Description |
|--------|------|-------------|
| `AlmaRSRequestError` | exception | Parent of the five below; catch it for any of them |
| `AlmaRSDuplicateRequestError` | exception | `402362`: patron already has this request |
| `AlmaRSAvailabilityWarningError` | exception | `401604`: own inventory has services for the title; `override_blocks=True` sends anyway |
| `AlmaRSInvalidPickupLocationError` | exception | `401929`: pickup location not valid |
| `AlmaRSMissingArticleFieldsError` | exception | `401930`: missing `journal_title` / `year` / `author` on an article request |
| `AlmaRSPatronNotAffiliatedError` | exception | `401768`: patron not affiliated with a resource sharing library |

### Domain Classes

| Symbol | Type | Description |
|--------|------|-------------|
| `Admin` | class | Sets management (BIB_MMS, USER sets) |
| `Users` | class | User management, email updates |
| `BibliographicRecords` | class | Bib records, holdings, items, scan-in |
| `Acquisitions` | class | POL operations, invoicing, item receiving |
| `ResourceSharing` | class | Lending/borrowing via Partners API |

### Area accessors on the client (issue #15)

| Accessor | Same as |
|----------|---------|
| `client.acq` | `Acquisitions(client)` |
| `client.bibs` | `BibliographicRecords(client)` |
| `client.users` | `Users(client)` |
| `client.analytics` | `Analytics(client)` |
| `client.conf` | `Configuration(client)` |

Each accessor creates the object on first use and returns the same one afterwards, per client
instance. A successful `switch_environment()` drops them, so the next access gives a new object
for the new environment. `Admin` and `ResourceSharing` have no accessor. Creating the classes
directly stays fully supported.

### Utilities

| Symbol | Type | Description |
|--------|------|-------------|
| `TSVGenerator` | class | TSV file generation utilities |
| `CitationMetadataError` | exception | Exception for citation metadata enrichment errors |

### Personal-data mask (issue #256)

| Symbol | Type | Description |
|--------|------|-------------|
| `redact` | function | `redact(obj)`: masked **copy** of a record, list or string, by Alma field name. The argument is never changed. |
| `redact_text` | function | `redact_text(text)`: masked copy of a string (log line, message, serialised body). Non-strings are returned unchanged. |

Returned **data** stays raw in every public method (in-memory data is never masked).
One exception, by design: where a method puts an error's text into its returned dict
(`result['error']` in `Users` and `Admin`, built from `str(exc)`), that string is masked.
`str()` / `repr()` of `AlmaAPIError`, `AlmaValidationError` and their subclasses are masked
(`repr` shows only the masked message); `exc.args` keep the raw message. `requests`
errors chained as `__cause__` or re-raised by the client are masked copies of the same
type. `repr(AlmaResponse)` shows status only. Field list and
rules: `docs/site/guides/personal-data-mask.md`.

### Pace limit (`rate_limit`)

`AlmaAPIClient(..., rate_limit=N)` is a keyword-only setting, in **requests per minute**.

- **Default `None`: pacing off.** Requests go out as fast as the caller sends them.
- **Accepted values:** `None` or an `int >= 1`. Anything else (0, negatives, floats, strings,
  `bool`) raises `AlmaValidationError` at construction. The value is used as given, never
  capped to Alma's published thresholds (production 50/sec, 1500/min; Sandbox 10/sec, 300/min).
- **Behaviour:** the client keeps a rolling 60-second window of its own request times. Before
  a request that would exceed `N` in that window, it waits until the oldest request leaves
  the window and logs a WARNING with `sleep_seconds`, `window_requests` and
  `rate_limit_per_min`. Every call is paced, including `raw_request` and `iter_paged`.
- **Scope:** per client instance in one process. Separate clients or processes do not share
  a budget.

### Basic Usage

```python
from almaapitk import AlmaAPIClient, AlmaAPIError, Acquisitions

# Initialize client (requires ALMA_SB_API_KEY or ALMA_PROD_API_KEY env var)
client = AlmaAPIClient('SANDBOX')  # or 'PRODUCTION'

# Make direct API calls
try:
    response = client.get('almaws/v1/conf/libraries')
    if response.success:
        data = response.json()
except AlmaAPIError as e:
    print(f"API error: {e} (status: {e.status_code})")

# Use domain classes for specialized operations
acq = Acquisitions(client)
pol_data = acq.get_pol("POL-12345")
```

## Internal/Unsupported Modules

The following modules are **internal implementation details** and should NOT be imported directly. They may change without notice:

| Module | Status | Notes |
|--------|--------|-------|
| `almaapitk.client.*` | Internal | Use `almaapitk.AlmaAPIClient` instead |
| `almaapitk.domains.*` | Internal | Use domain classes from `almaapitk` directly |
| `almaapitk.utils.*` | Internal | Use `almaapitk.TSVGenerator` instead |
| `almaapitk.alma_logging.*` | Internal | Logging infrastructure |

## Migration Guide

If you currently import from internal modules, please migrate to the public API:

### Before (deprecated)

```python
# These imports may break in future versions
from almaapitk.client.AlmaAPIClient import AlmaAPIClient
from almaapitk.domains.acquisition import Acquisitions
```

### After (recommended)

```python
# Stable public API
from almaapitk import AlmaAPIClient, Acquisitions, AlmaAPIError, AlmaResponse
```

## Versioning Policy

- Public API symbols follow semantic versioning
- Breaking changes will increment the major version
- Internal modules may change at any time without version bumps

## Questions?

See the main [CLAUDE.md](../CLAUDE.md) for development guidelines and project documentation.
