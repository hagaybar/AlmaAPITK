# AlmaAPITK API Reference

**Version:** 0.9.0
**Package:** `almaapitk`

This document provides comprehensive API reference documentation for the AlmaAPITK Python library.

## Table of Contents

- [Installation](#installation)
- [Quick Start](#quick-start)
- [AlmaAPIClient](#almaapiclient)
  - [Area accessors](#area-accessors)
  - [Context-manager support](#context-manager-support)
  - [iter_paged()](#iter_paged)
  - [raw_request()](#raw_request)
- [AsyncAlmaAPIClient and bulk_call](#asyncalmaapiclient-and-bulk_call)
- [AlmaResponse](#almaresponse)
- [Exceptions](#exceptions)
  - [AlmaAPIError](#almaapierror)
  - [AlmaValidationError](#almavalidationerror)
  - [Typed AlmaAPIError subclasses](#typed-almaapierror-subclasses)
- [Domain Classes](#domain-classes)
  - [Acquisitions](#acquisitions)
  - [Users](#users)
  - [BibliographicRecords](#bibliographicrecords)
  - [Admin](#admin)
  - [ResourceSharing](#resourcesharing)
  - [Analytics](#analytics)
  - [Configuration](#configuration)
- [Utilities](#utilities)
  - [TSVGenerator](#tsvgenerator)
  - [Citation Metadata](#citation-metadata)
  - [Personal-data mask](#personal-data-mask)

---

## Installation

```bash
# Install with poetry
poetry install

# Or with pip
pip install almaapitk
```

### Environment Setup

Set the required environment variables:

```bash
export ALMA_SB_API_KEY='your_sandbox_api_key'
export ALMA_PROD_API_KEY='your_production_api_key'
```

---

## Quick Start

```python
from almaapitk import AlmaAPIClient, Acquisitions, Users, Admin

# Initialize client
client = AlmaAPIClient('SANDBOX')  # or 'PRODUCTION'

# Test connection
if client.test_connection():
    print("Connected successfully!")

# Use domain classes
acq = Acquisitions(client)
users = Users(client)
admin = Admin(client)
```

---

## AlmaAPIClient

The main HTTP client for all Alma API interactions.

### Class Definition

```python
class AlmaAPIClient:
    """
    General abstract gateway to the Alma API.

    This class provides:
    - Environment management (SANDBOX/PRODUCTION)
    - Core HTTP methods (GET, POST, PUT, DELETE)
    - Authentication handling
    - Connection testing
    - Foundation for pluggable domain-specific classes
    """
```

### Constructor

```python
AlmaAPIClient(
    environment: str = 'SANDBOX',
    *,
    max_retries: int = 3,
    backoff_factor: float = 1.0,
    retry: Optional[urllib3.util.Retry] = None,
    timeout: Optional[float] = None,
    region: str = 'EU',
    host: Optional[str] = None,
    rate_limit: Optional[int] = None,
)
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `environment` | `str` | `'SANDBOX'` | Environment to use. Must be `'SANDBOX'` or `'PRODUCTION'` |
| `max_retries` | `int` | `3` | Retry attempts on 429/5xx responses (issue #5). On `almaws/v1/analytics/` a 500 is not retried (issue #208). When retries run out, the last response is raised as the matching typed error (e.g. `AlmaServerError`). Each retry logs a WARNING ("Retrying request") and counts toward `rate_limit` (issue #318). Ignored when `retry` is provided. |
| `backoff_factor` | `float` | `1.0` | Exponential backoff multiplier (1s, 2s, 4s, ...). Ignored when `retry` is provided. |
| `retry` | `Optional[Retry]` | `None` | Fully-built `urllib3.util.Retry` for advanced tuning. Wins over `max_retries`/`backoff_factor`. |
| `timeout` | `Optional[float]` | `None` -> `60` | Default per-request timeout in seconds (issue #6). Lowered from the pre-0.3 default of `300` to `60`. Per-call overrides via `_request(..., timeout=...)`. |
| `region` | `str` | `'EU'` | Alma hosting region (issue #7). One of `'EU'`, `'NA'`, `'AP'`, `'APS'`, `'CA'`, `'CN'`. Ignored when `host` is set. |
| `host` | `Optional[str]` | `None` | Override the base URL with an arbitrary string. Useful for staging proxies, on-prem mirrors, and tests. Wins outright over `region`. |
| `rate_limit` | `Optional[int]` | `None` (off) | Client-side pace limit in requests per minute (issue #8), over a rolling 60-second window. When the window is full the client waits and logs a WARNING. Per client instance; not capped to Alma's published thresholds. |

**Region -> base URL mapping** (issue #7):

| Region key | Base URL |
|------------|----------|
| `EU`  | `https://api-eu.hosted.exlibrisgroup.com` |
| `NA`  | `https://api-na.hosted.exlibrisgroup.com` |
| `AP`  | `https://api-ap.hosted.exlibrisgroup.com` (Asia Pacific – Singapore) |
| `APS` | `https://api-aps.hosted.exlibrisgroup.com` (Asia Pacific – Australia) |
| `CA`  | `https://api-ca.hosted.exlibrisgroup.com` |
| `CN`  | `https://api-cn.hosted.exlibrisgroup.com.cn` (note the `.com.cn` TLD) |

**Raises:**
- `ValueError`: If `environment` is not `'SANDBOX'` or `'PRODUCTION'`, or if the corresponding environment variable is not set.
- `AlmaValidationError`: If `max_retries` is negative or non-int, `backoff_factor` is negative or non-numeric, `timeout` is non-positive or non-numeric, `region` is not a known key and no `host` override was given, or `rate_limit` is not `None` or an `int >= 1`.

**Example:**

```python
from almaapitk import AlmaAPIClient

# Sandbox environment (EU host, 60s timeout, 3 retries)
client = AlmaAPIClient('SANDBOX')

# Production environment
client = AlmaAPIClient('PRODUCTION')

# North America tenant with a longer timeout
client = AlmaAPIClient('PRODUCTION', region='NA', timeout=120)

# Pointed at a staging proxy
client = AlmaAPIClient('SANDBOX', host='https://alma-staging.example.org')

# Bulk job paced to at most 600 requests per minute
client = AlmaAPIClient('PRODUCTION', rate_limit=600)
```

### Area accessors

The client gives the main domain objects directly (issue #15), so a script needs no separate
import or construction step:

| Accessor | Same as |
|----------|---------|
| `client.acq` | `Acquisitions(client)` |
| `client.bibs` | `BibliographicRecords(client)` |
| `client.users` | `Users(client)` |
| `client.analytics` | `Analytics(client)` |
| `client.conf` | `Configuration(client)` |

Each accessor creates the object on first use and returns the same one afterwards. A successful
`switch_environment()` starts fresh ones. `Admin` and `ResourceSharing` have no accessor.
Creating the classes directly works as before.

```python
client = AlmaAPIClient('SANDBOX')
invoice = client.acq.get_invoice('<invoice_id>')
```

### Methods

#### get()

```python
def get(
    self,
    endpoint: str,
    params: Optional[Dict] = None,
    custom_headers: Optional[Dict] = None
) -> AlmaResponse
```

Make a GET request to the Alma API.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `endpoint` | `str` | API endpoint (e.g., `'almaws/v1/bibs/123456'`) |
| `params` | `Optional[Dict]` | Query parameters |
| `custom_headers` | `Optional[Dict]` | Additional headers to include |

**Returns:** `AlmaResponse` object

**Example:**

```python
# Get a bibliographic record
response = client.get('almaws/v1/bibs/991234567890123456')
data = response.json()

# With query parameters
response = client.get('almaws/v1/bibs', params={'limit': '10', 'offset': '0'})
```

#### post()

```python
def post(
    self,
    endpoint: str,
    data: Any = None,
    params: Optional[Dict] = None,
    content_type: Optional[str] = None,
    custom_headers: Optional[Dict] = None
) -> AlmaResponse
```

Make a POST request to the Alma API.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `endpoint` | `str` | API endpoint |
| `data` | `Any` | Request body (dict for JSON, str for XML) |
| `params` | `Optional[Dict]` | Query parameters |
| `content_type` | `Optional[str]` | Override content type (e.g., `'application/xml'`) |
| `custom_headers` | `Optional[Dict]` | Additional headers |

**Returns:** `AlmaResponse` object

**Example:**

```python
# Create a resource (JSON)
response = client.post('almaws/v1/acq/invoices', data={'number': 'INV-001', ...})

# Create a resource (XML)
response = client.post('almaws/v1/bibs', data=marc_xml, content_type='application/xml')
```

#### put()

```python
def put(
    self,
    endpoint: str,
    data: Any = None,
    params: Optional[Dict] = None,
    content_type: Optional[str] = None,
    custom_headers: Optional[Dict] = None
) -> AlmaResponse
```

Make a PUT request to the Alma API.

**Parameters:** Same as `post()`

**Returns:** `AlmaResponse` object

**Example:**

```python
# Update a user
response = client.put(f'almaws/v1/users/{user_id}', data=user_data)
```

#### delete()

```python
def delete(
    self,
    endpoint: str,
    params: Optional[Dict] = None,
    custom_headers: Optional[Dict] = None
) -> AlmaResponse
```

Make a DELETE request to the Alma API.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `endpoint` | `str` | API endpoint |
| `params` | `Optional[Dict]` | Query parameters |
| `custom_headers` | `Optional[Dict]` | Additional headers |

**Returns:** `AlmaResponse` object

#### raw_request()

```python
def raw_request(
    self,
    method: str,
    endpoint: str,
    *,
    data: Any = None,
    params: Optional[Dict] = None,
    content_type: Optional[str] = None,
    custom_headers: Optional[Dict] = None,
    timeout: Optional[float] = None,
) -> AlmaResponse
```

Call any Alma endpoint, including ones almaapitk does not wrap yet (Courses, TaskLists, new
fields). It runs through the same engine as `get()`/`post()`/`put()`/`delete()`: same auth,
region, session, redacted logging and typed errors. Lower guarantee tier: no body validation,
raw Alma payloads, no pagination (use `iter_paged()`).

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `method` | `str` | `GET`, `POST`, `PUT` or `DELETE` (case-insensitive); anything else raises `AlmaValidationError` |
| `endpoint` | `str` | Path such as `almaws/v1/courses`; absolute URLs are refused |
| `data` | `Any` | Body: a dict is sent as JSON, a string as-is |
| `params` | `Optional[Dict]` | Query parameters |
| `content_type` | `Optional[str]` | e.g. `application/xml` for an XML body |
| `custom_headers` | `Optional[Dict]` | Additional headers |
| `timeout` | `Optional[float]` | Per-call timeout in seconds |

**Returns:** `AlmaResponse` object

```python
courses = client.raw_request("GET", "almaws/v1/courses", params={"limit": 10})
```

Guide: `docs/site/guides/raw-requests.md`.

#### test_connection()

```python
def test_connection(self) -> bool
```

Test if the API connection works.

**Returns:** `True` if connection successful, `False` otherwise

**Example:**

```python
if client.test_connection():
    print("Connected to Alma API")
else:
    print("Connection failed")
```

#### switch_environment()

```python
def switch_environment(self, new_environment: str) -> None
```

Switch between SANDBOX and PRODUCTION environments.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `new_environment` | `str` | `'SANDBOX'` or `'PRODUCTION'` |

**Example:**

```python
client = AlmaAPIClient('SANDBOX')
client.switch_environment('PRODUCTION')
```

#### get_environment()

```python
def get_environment(self) -> str
```

Get current environment.

**Returns:** Current environment string (`'SANDBOX'` or `'PRODUCTION'`)

#### get_base_url()

```python
def get_base_url(self) -> str
```

Get base URL.

**Returns:** Base URL string (e.g., `'https://api-eu.hosted.exlibrisgroup.com'`)

#### iter_paged()

```python
def iter_paged(
    self,
    endpoint: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    page_size: int = 100,
    record_key: Optional[str] = None,
    max_records: Optional[int] = None,
) -> Iterator[Dict[str, Any]]
```

Walk any Alma list/search endpoint that uses the standard `limit` / `offset`
pagination contract and yield records one at a time, fetching pages on demand.
Centralises the offset bookkeeping that previously lived inline in every
domain method walking paged results (issue #11).

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `endpoint` | `str` | Required | API endpoint (e.g., `'almaws/v1/acq/invoices'`). |
| `params` | `Optional[Dict]` | `None` | Query parameters. Merged with the paginator's `limit`/`offset` on each request; paginator values win on key collision. |
| `page_size` | `int` | `100` | Records per page. Must be a positive int. Some endpoints cap lower — pass the documented limit if so. |
| `record_key` | `Optional[str]` | `None` | Top-level key in the response body where the record array lives (e.g., `'invoice'`, `'pol'`, `'user'`, `'bib'`). When `None`, no records are yielded. |
| `max_records` | `Optional[int]` | `None` | Hard cap on records yielded. `None` means "walk until exhausted". |

**Yields:** Each record `dict` in the order Alma returns them.

**Raises:**
- `AlmaValidationError`: If `endpoint` is empty, `page_size` is non-positive/non-int, or `max_records` is negative/non-int.
- `AlmaAPIError`: Surfaces verbatim from the underlying page fetch.

**Generator semantics are load-bearing.** Callers that break out early (e.g.,
"find the first match") skip the remaining page fetches. Reach for `list(...)`
only when you genuinely need the full materialised set.

**Example — stream and break early:**

```python
# Find the first ACME invoice over $1,000 without scanning the rest
target = None
for invoice in client.iter_paged(
    "almaws/v1/acq/invoices",
    params={"q": "vendor~ACME"},
    record_key="invoice",
):
    if invoice["total_amount"] > 1000:
        target = invoice
        break
```

**Example — materialize with `list()`:**

```python
# Fetch the first 10 invoices as a list
invoices = list(client.iter_paged(
    "almaws/v1/acq/invoices",
    record_key="invoice",
    max_records=10,
))
```

### Context-manager support

`AlmaAPIClient` is a context manager (issue #13). Using it inside a
`with` block guarantees the persistent `requests.Session` is closed
deterministically when the block exits, releasing pooled TCP+TLS
connections and file descriptors.

```python
from almaapitk import AlmaAPIClient

with AlmaAPIClient('SANDBOX') as client:
    response = client.get('almaws/v1/bibs/<mms_id>')
    # ... use the client ...
# Session has been closed here; further client.get(...) calls would raise
# AlmaAPIError("AlmaAPIClient has been closed; ...").
```

`close()` is also available explicitly for callers that cannot use a
`with` block (e.g., long-lived workers managing their own teardown):

```python
client = AlmaAPIClient('PRODUCTION')
try:
    client.get('almaws/v1/conf/libraries')
finally:
    client.close()
```

`close()` is idempotent — calling it more than once is safe. Any
exception during teardown is logged at WARNING level and swallowed, so
teardown failures never mask an in-flight exception from the `with`
body. Once closed, the client refuses further HTTP calls; construct a
new instance if you need to make additional calls.

---

## AsyncAlmaAPIClient and bulk_call

For jobs that touch thousands of records (issues #282, #283). Needs the optional extra:
`pip install "almaapitk[async]"` (adds aiohttp); `import almaapitk` works without it.

- **`AsyncAlmaAPIClient`**: the same settings as `AlmaAPIClient` (`environment`, `api_key`,
  `region`, `host`, `timeout`, `max_retries`, `backoff_factor`), awaitable `get`, `post`, `put`
  and `delete`, the same `AlmaResponse` and typed errors. GETs are retried on 429 and server
  errors; writes only with `retry_writes=True` (on the client or one call). It does not pace
  itself.
- **`bulk_call(client, items, operation, *, throttle_rps=None, max_concurrency=10,
  on_error="collect") -> BulkResult`**: runs `async def operation(client, item)` over every item
  from ordinary sync code, several at once, paced (default 25/sec production, 8/sec Sandbox,
  never above Alma's limits, per-minute limits kept). Returns successes and errors in input
  order; each `BulkError` has the position, item, exception and Alma tracking ID. `on_error` is
  `"collect"`, `"skip"` or `"raise"` (raises `BulkCallError` after the running items finish).
  `bulk_call_async` is the awaitable form.

```python
from almaapitk import AsyncAlmaAPIClient, bulk_call

async def fetch_user(client, user_id):
    return (await client.get(f"almaws/v1/users/{user_id}")).data

result = bulk_call(AsyncAlmaAPIClient("SANDBOX"), ["<user_primary_id>"], fetch_user)
for err in result.errors:
    print(err.index, err.item, err.tracking_id)
```

Guide: [Async client](site/guides/async-client.md).

---

## AlmaResponse

Response wrapper that provides consistent response handling.

### Class Definition

```python
class AlmaResponse:
    """Response wrapper to maintain compatibility with existing domain classes."""
```

### Properties

| Property | Type | Description |
|----------|------|-------------|
| `status_code` | `int` | HTTP status code |
| `success` | `bool` | `True` if status_code < 400 |
| `data` | `Dict[str, Any]` | Cached parsed JSON body — alias for `json()` (issue #16). |

**Body parsing is memoized.** The parsed JSON body is cached on first
access (issue #16): `.data`, `.json()`, and the client's internal
debug-body-logging path all share a single `response.json()` call.
Repeated access — common in idioms like `if r.data and r.data.get("foo"):`
— no longer re-parses the body on every read, which is measurable on
large analytics payloads. Exception behaviour is unchanged: a malformed
body still raises `ValueError` from `.json()` / `.data`.

### Methods

#### json()

```python
def json(self) -> Dict[str, Any]
```

Return JSON data from response. Cached on first successful parse (issue
#16); subsequent calls return the cached object.

**Returns:** Parsed JSON response as dictionary

**Example:**

```python
response = client.get('almaws/v1/bibs/991234567890123456')
data = response.json()
print(data['mms_id'])
```

#### text()

```python
def text(self) -> str
```

Return text data from response.

**Returns:** Raw response text

### Usage Example

```python
response = client.get('almaws/v1/bibs/991234567890123456')

# Check success
if response.success:
    # Access data via property
    bib_data = response.data

    # Or via method
    bib_data = response.json()

    print(f"Title: {bib_data.get('title')}")
else:
    print(f"Request failed with status: {response.status_code}")
```

---

## Exceptions

### AlmaAPIError

Base exception for Alma API errors. Carries the HTTP status, the underlying
`requests.Response`, and — when the failing response body included an Alma
`errorList` payload — the per-error `trackingId` and `errorCode` that Ex
Libris support uses to investigate cases (issue #10).

```python
class AlmaAPIError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = None,
        response=None,
        tracking_id: Optional[str] = None,
        alma_code: str = "",
    ):
        ...
```

**Attributes:**

| Attribute | Type | Description |
|-----------|------|-------------|
| `status_code` | `int` | HTTP status code that caused the error. `None` for synthetic errors raised outside the response handler. |
| `response` | `Response` | The original `requests.Response`. |
| `tracking_id` | `Optional[str]` | `trackingId` field from `errorList.error[0]` (issue #10). `None` when the body had no `errorList` or no trackingId entry. Quote this back to Ex Libris support when filing a case. |
| `alma_code` | `str` | `errorCode` field from `errorList.error[0]`, normalised to `str` (issue #10). Empty string when no code was present — chosen so log formatters can interpolate without a falsy guard. |

**When Raised:**
- HTTP status code >= 400
- API returns an error in the response body
- Network or connection errors

> **Note:** As of 0.3, `_handle_response` raises the most specific
> [typed subclass](#typed-almaapierror-subclasses) it can determine
> from the error code / HTTP status. Catching the bare `AlmaAPIError`
> base class still works — every typed subclass inherits from it.

**Example:**

```python
from almaapitk import AlmaAPIClient, AlmaAPIError

client = AlmaAPIClient('SANDBOX')

try:
    response = client.get('almaws/v1/bibs/<invalid_mms_id>')
except AlmaAPIError as e:
    print(f"API Error: {e}")
    print(f"Status Code:  {e.status_code}")
    print(f"Alma code:    {e.alma_code}")
    print(f"Tracking ID:  {e.tracking_id}")  # quote this to Ex Libris support
```

### AlmaValidationError

Exception for validation failures.

```python
class AlmaValidationError(ValueError):
    """Validation error for Alma API requests."""
    pass
```

**When Raised:**
- Required parameters are missing
- Parameter values are invalid
- Data structure validation fails

**Example:**

```python
from almaapitk import AlmaAPIClient, AlmaValidationError, Users

client = AlmaAPIClient('SANDBOX')
users = Users(client)

try:
    users.get_user('')  # Empty user ID
except AlmaValidationError as e:
    print(f"Validation Error: {e}")
```

### Typed AlmaAPIError subclasses

The client raises the most specific subclass it can determine from the
combination of HTTP status and the Alma `errorList.error[0].errorCode`
field (issues #9, #10). Alma error codes are more specific than HTTP
status and always win when both are available; HTTP status is the
fallback for unmapped codes.

All subclasses inherit from `AlmaAPIError` and carry the same
`status_code`, `response`, `tracking_id`, and `alma_code` attributes —
so existing `except AlmaAPIError:` blocks keep catching them.

| Subclass | Triggered by | When to catch specifically |
|----------|--------------|----------------------------|
| `AlmaAuthenticationError` | HTTP **401** | The API key is missing, malformed, or revoked. No retry will help — surface to the operator with "check your `ALMA_*_API_KEY`". |
| `AlmaResourceNotFoundError` | HTTP **404**, or Alma codes `401861` ("User with identifier ... was not found") and `60224` ("Organization institution not found") | The lookup target does not exist. Often non-fatal — e.g., "does this user already exist?" probes can treat this as a `False` answer instead of an error. |
| `AlmaRateLimitError` | HTTP **429** | The retry-aware adapter has already exhausted retries (issue #5). Back off further, or reduce concurrency. |
| `AlmaServerError` | HTTP **5xx** | Alma-side failure. The retry adapter has already retried it, except a 500 from Analytics, which usually means a nonexistent report path and is raised at once (issue #208). Consider re-queueing the job and alerting an operator. |
| `AlmaDuplicateInvoiceError` | Alma error code **402459** | Invoice already exists for the given vendor. Branch on this in invoice-creation flows to skip / surface a "duplicate" outcome instead of bubbling a generic error. |
| `AlmaInvalidPolModeError` | Alma error code **40166411** | POL is not in the right mode for the requested operation. Re-check POL status before retrying (e.g., POL must be SENT before receiving). |
| `AlmaRSDuplicateRequestError` | Alma error code **402362**, on `POST /users/{user_id}/resource-sharing-requests` only | Patron already has this request. It may be your own earlier attempt that timed out: `create_user_rs_request(..., reconcile=True)` looks it up by marker. |
| `AlmaRSAvailabilityWarningError` | Alma error code **401604**, same endpoint | The institution's own inventory has services for the title. Decide deliberately whether to retry with `override_blocks=True`. |
| `AlmaRSInvalidPickupLocationError` | Alma error code **401929**, same endpoint | The pickup location is not valid for this request. Fix `pickup_location` / `pickup_location_type`. |
| `AlmaRSMissingArticleFieldsError` | Alma error code **401930**, same endpoint | An article request lacks `journal_title`, `year` or `author`. Enrich the citation and retry. |
| `AlmaRSPatronNotAffiliatedError` | Alma error code **401768**, same endpoint | The patron is not affiliated with a resource sharing library. Not retryable; surface to staff. |
| `AlmaTimeoutError` | A connect or read timeout (also a `requests.exceptions.Timeout`, so older handlers still catch it) | Check `request_sent`: `False` means Alma never got the request, so retrying is safe; `True` means a write may have succeeded. For resource-sharing creates, `create_user_rs_request(..., reconcile=True)` resolves this with a note marker (issue #196). Raise the limit per call with `timeout=`. |
| `AlmaAnalyticsStalledError` | `Analytics.fetch_report_rows()` gets no new rows for `max_empty_pages` pages (default 20) or `max_stall_seconds` (default 600), or exceeds `max_pages` | The report is stuck on Alma's side. Fail the job and let the next scheduled run try again (issue #229). |
| `AlmaOperationCancelled` | The `should_stop` callable passed to `Analytics.fetch_report_rows()` returned `True` | The caller asked to stop, e.g. a user cancelled the job. Usually record as "cancelled", not as a failure. |

**Example — branch on type instead of inspecting message strings:**

```python
from almaapitk import (
    AlmaAPIClient,
    Acquisitions,
    AlmaDuplicateInvoiceError,
    AlmaResourceNotFoundError,
    AlmaAPIError,
)

acq = Acquisitions(AlmaAPIClient('SANDBOX'))

try:
    invoice = acq.create_invoice_simple(
        invoice_number="<invoice_number>",
        invoice_date="2026-05-11",
        vendor_code="<vendor_code>",
        total_amount=100.00,
    )
except AlmaDuplicateInvoiceError as e:
    # 402459 — already invoiced. Skip.
    print(f"Already invoiced (tracking_id={e.tracking_id})")
except AlmaResourceNotFoundError as e:
    # 404 or 401861 / 60224 — vendor or user missing.
    print(f"Lookup target missing: {e}")
except AlmaAPIError as e:
    # Fallthrough — generic failure.
    print(f"Unhandled API error: {e} (code={e.alma_code})")
```

The five resource-sharing types above share the parent `AlmaRSRequestError`
(issue #198), so `except AlmaRSRequestError` catches any of them. Their codes
are typed only on the borrowing-request endpoint; elsewhere they stay a plain
`AlmaAPIError`.

When to catch the bare `AlmaAPIError` base class: any catch-all where
you just want to log/alert and move on. When to catch a specific
subclass: any flow where the response shape of "this happened" is
materially different from "any other error" (skip-and-continue,
operator-facing message, retry vs. abort decision).

---

## Domain Classes

### Acquisitions

Handles invoice management and POL operations.

#### Constructor

```python
Acquisitions(client: AlmaAPIClient)
```

**Example:**

```python
from almaapitk import AlmaAPIClient, Acquisitions

client = AlmaAPIClient('SANDBOX')
acq = Acquisitions(client)
```

#### Key Methods

##### create_invoice_simple()

```python
def create_invoice_simple(
    self,
    invoice_number: str,
    invoice_date: str,
    vendor_code: str,
    total_amount: float,
    currency: str = "ILS",
    **optional_fields
) -> Dict[str, Any]
```

Create an invoice with simplified parameters.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `invoice_number` | `str` | Required | Vendor invoice number |
| `invoice_date` | `str` | Required | Date in `'YYYY-MM-DD'` or `'YYYY-MM-DDZ'` format |
| `vendor_code` | `str` | Required | Vendor code from Alma |
| `total_amount` | `float` | Required | Total invoice amount |
| `currency` | `str` | `'ILS'` | Currency code |

**Optional Fields:**
- `invoice_due_date`: str or datetime
- `vendor_account`: str
- `reference_number`: str
- `payment_method`: str
- `notes`: List[str]
- `payment`: Dict (voucher info)
- `invoice_vat`: Dict (VAT details)
- `additional_charges`: Dict

**Returns:** Created invoice dictionary with `id` field

**Example:**

```python
invoice = acq.create_invoice_simple(
    invoice_number="INV-2025-001",
    invoice_date="2025-10-21",
    vendor_code="RIALTO",
    total_amount=100.00,
    currency="ILS"
)
print(f"Created invoice: {invoice['id']}")
```

##### create_invoice_line_simple()

```python
def create_invoice_line_simple(
    self,
    invoice_id: str,
    pol_id: str,
    amount: float,
    quantity: int = 1,
    fund_code: Optional[str] = None,
    currency: str = "ILS",
    **optional_fields
) -> Dict[str, Any]
```

Create an invoice line with simplified parameters.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `invoice_id` | `str` | Required | Invoice ID |
| `pol_id` | `str` | Required | POL number (e.g., `'POL-12349'`) |
| `amount` | `float` | Required | Line amount |
| `quantity` | `int` | `1` | Line quantity |
| `fund_code` | `Optional[str]` | `None` | Fund code (auto-extracted from POL if not provided) |
| `currency` | `str` | `'ILS'` | Currency code |

**Returns:** Created invoice line dictionary

##### create_invoice_with_lines()

```python
def create_invoice_with_lines(
    self,
    invoice_number: str,
    invoice_date: str,
    vendor_code: str,
    lines: List[Dict[str, Any]],
    currency: str = "ILS",
    auto_process: bool = True,
    auto_pay: bool = False,
    check_duplicates: bool = False,
    **invoice_kwargs
) -> Dict[str, Any]
```

Create a complete invoice with lines in a single workflow.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `invoice_number` | `str` | Required | Vendor invoice number |
| `invoice_date` | `str` | Required | Invoice date |
| `vendor_code` | `str` | Required | Vendor code |
| `lines` | `List[Dict]` | Required | List of line items |
| `currency` | `str` | `'ILS'` | Currency code |
| `auto_process` | `bool` | `True` | Automatically approve invoice |
| `auto_pay` | `bool` | `False` | Automatically mark as paid |
| `check_duplicates` | `bool` | `False` | Check for duplicate POL invoicing |

**Line Item Structure:**

```python
{
    'pol_id': 'POL-12349',  # Required
    'amount': 50.00,       # Required
    'quantity': 1,         # Optional, default 1
    'fund_code': 'FUND1',  # Optional, auto-extracted if missing
    'note': 'Optional note'
}
```

**Returns:** Dictionary containing:
- `invoice_id`: Created invoice ID
- `invoice_number`: Invoice number
- `line_ids`: List of created line IDs
- `total_amount`: Calculated total
- `status`: Final invoice status
- `processed`: Whether invoice was processed
- `paid`: Whether invoice was paid
- `errors`: List of any errors

**Example:**

```python
lines = [
    {"pol_id": "POL-12347", "amount": 50.00, "quantity": 1},
    {"pol_id": "POL-12348", "amount": 75.00, "quantity": 2}
]

result = acq.create_invoice_with_lines(
    invoice_number="INV-2025-001",
    invoice_date="2025-10-22",
    vendor_code="RIALTO",
    lines=lines,
    auto_process=True,
    auto_pay=True
)

print(f"Invoice ID: {result['invoice_id']}")
print(f"Lines created: {len(result['line_ids'])}")
```

##### Other Invoice Methods

| Method | Description |
|--------|-------------|
| `get_invoice(invoice_id, view='full')` | Retrieve invoice by ID |
| `list_invoices(limit, offset, status, vendor_code)` | List invoices with filters |
| `search_invoices(query, limit, offset)` | Search invoices with query |
| `get_invoice_lines(invoice_id, limit, offset)` | Get invoice lines |
| `approve_invoice(invoice_id)` | Process/approve an invoice |
| `mark_invoice_paid(invoice_id, force=False)` | Mark invoice as paid |
| `reject_invoice(invoice_id)` | Reject an invoice |
| `check_invoice_payment_status(invoice_id)` | Check payment status |
| `get_invoice_summary(invoice_id)` | Get invoice summary |

##### POL Methods

| Method | Description |
|--------|-------------|
| `get_pol(pol_id)` | Retrieve a Purchase Order Line |
| `extract_items_from_pol_data(pol_data)` | Extract items from POL data |
| `get_fund_from_pol(pol_id)` | Get fund code from POL |
| `check_pol_invoiced(pol_id)` | Check if POL is already invoiced |

---

### Users

Handles user management and email operations.

#### Constructor

```python
Users(client: AlmaAPIClient)
```

#### Key Methods

##### get_user()

```python
def get_user(self, user_id: str, expand: str = "none") -> AlmaResponse
```

Retrieve a user by their ID.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `user_id` | `str` | Required | User identifier (primary ID, barcode, etc.) |
| `expand` | `str` | `'none'` | Additional data to include (`loans`, `requests`, `fees`) |

**Returns:** `AlmaResponse` containing user data

**Example:**

```python
response = users.get_user('john.doe@example.com')
user_data = response.json()
print(f"User: {user_data['first_name']} {user_data['last_name']}")
```

##### update_user()

```python
def update_user(self, user_id: str, user_data: Dict[str, Any]) -> AlmaResponse
```

Update a user record.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `user_id` | `str` | User identifier |
| `user_data` | `Dict[str, Any]` | Complete user data to update |

**Returns:** `AlmaResponse` containing updated user data

##### update_user_email()

```python
def update_user_email(
    self,
    user_id: str,
    new_email: str,
    email_type: str = 'personal'
) -> AlmaResponse
```

Update a user's primary email address.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `user_id` | `str` | Required | User identifier |
| `new_email` | `str` | Required | New email address |
| `email_type` | `str` | `'personal'` | Type of email |

**Returns:** `AlmaResponse` containing updated user data

##### Expiry Analysis Methods

| Method | Description |
|--------|-------------|
| `get_user_expiry_date(user_data)` | Extract expiry date from user data |
| `parse_expiry_date(expiry_date_str)` | Parse Alma expiry date string to datetime |
| `is_user_expired_years(user_data, years_threshold=2)` | Check if user is expired for specified years |

##### Email Methods

| Method | Description |
|--------|-------------|
| `extract_user_emails(user_data)` | Extract all email addresses from user data |
| `validate_email(email)` | Validate email format |
| `generate_new_email(user_data, email_pattern)` | Generate new email using pattern |

##### Batch Processing Methods

| Method | Description |
|--------|-------------|
| `process_user_for_expiry(user_id, years_threshold=2)` | Process single user for expiry qualification |
| `process_users_batch(user_ids, years_threshold=2, max_workers=5)` | Process multiple users |
| `bulk_update_emails(email_updates, dry_run=True)` | Update multiple users' emails |

##### Resource-Sharing (Borrowing) Request Methods

| Method | Description |
|--------|-------------|
| `create_user_rs_request(user_id, request_data, user_id_type=None, override_blocks=None, *, validate=False, timeout=None, reconcile=False, reconcile_marker=None)` | `POST /users/{user_id}/resource-sharing-requests`. Forwards `request_data` verbatim. `timeout=` sets a per-call limit; `reconcile=True` puts a marker in `note` and, after a read timeout or a `402362` duplicate, returns the request found by that marker *(issue #196)*. See also `find_user_rs_request_by_marker(user_id, marker)`. With `validate=True` *(new in 0.5.0)*, wrong code-table values for `format` / `citation_type` / `pickup_location_type` raise `AlmaValidationError` naming the field **before** any HTTP call — instead of Alma's unrenderable `Invalid field value … Value: {1}` rejection |
| `get_user_rs_request(user_id, request_id, ...)` | Fetch one borrowing request |
| `cancel_user_rs_request(user_id, request_id, ...)` | Cancel a borrowing request |

##### build_user_rs_request() *(new in 0.5.0, module-level helper)*

```python
from almaapitk import build_user_rs_request

def build_user_rs_request(
    owner: str,
    format: str,
    citation_type: str,
    *,
    title: str | None = None,
    journal_title: str | None = None,
    author: str | None = None,
    year: Any | None = None,
    pickup_location: str | None = None,
    pickup_location_type: str | None = None,
    agree_to_copyright_terms: bool | None = True,
    external_id: str | None = None,
    extra: dict | None = None,
) -> dict
```

Pure, network-free builder for the borrowing-request body. Encodes Alma's
plain-vs-`{"value": ...}` wrapping asymmetry exactly once: `owner` and
`pickup_location_type` are emitted as **plain strings**, while `format`,
`citation_type` and `pickup_location` are wrapped as `{"value": ...}`.
`extra=` merges advanced fields under the same wrapping rules (a plain
string destined for a wrapped field gets wrapped; an already-wrapped
fragment passes through untouched).

```python
body = build_user_rs_request(
    owner="<RS_LIBRARY>",
    format="DIGITAL",
    citation_type="CR",
    title="Life is pretty meaningful",
    journal_title="American Psychologist",
    author="Heintzelman, Samantha J.; King, Laura A.",
    year=2014,
    pickup_location="<PICKUP_LIBRARY>",
    pickup_location_type="LIBRARY",
    extra={"volume": "69", "issue": "6", "doi": "10.1037/a0035049"},
)
response = users.create_user_rs_request("<user_primary_id>", body)
```

---

### BibliographicRecords

Handles bibliographic records, holdings, items, and digital representations.

#### Constructor

```python
BibliographicRecords(client: AlmaAPIClient)
```

#### Key Methods

##### get_record()

```python
def get_record(
    self,
    mms_id: str,
    view: str = "full",
    expand: str = None
) -> AlmaResponse
```

Retrieve a bibliographic record by MMS ID.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `mms_id` | `str` | Required | The MMS ID of the bibliographic record |
| `view` | `str` | `'full'` | Level of detail (`brief`, `full`) |
| `expand` | `str` | `None` | Additional data (`p_avail`, `e_avail`, `d_avail`) |

**Returns:** `AlmaResponse` containing the bibliographic record

**Example:**

```python
response = bibs.get_record('991234567890123456')
bib_data = response.json()
```

##### Keyword search not available

`search_records()` was removed in the #11 follow-up. The
`GET /almaws/v1/bibs` endpoint is identifier-only and never accepted a
`q=` parameter (rejects with `HTTP 400 / errorCode 401873`). Use
`get_record(mms_id)` for single lookup or
`client.get("almaws/v1/bibs", params={"mms_id": "id1,id2,..."})` for
multi-fetch by ID. For keyword search, Ex Libris directs API consumers
to the SRU endpoint (`/view/sru/{institution_code}`).

##### create_record()

```python
def create_record(
    self,
    marc_xml: str,
    validate: bool = True,
    override_warning: bool = False
) -> AlmaResponse
```

Create a new bibliographic record.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `marc_xml` | `str` | Required | MARC XML data for the record |
| `validate` | `bool` | `True` | Whether to validate the record |
| `override_warning` | `bool` | `False` | Whether to override validation warnings |

**Returns:** `AlmaResponse` containing the created record

##### create_record_from_fields() *(new in 0.5.0)*

```python
def create_record_from_fields(
    self,
    spec: Dict[str, Any],
    validate: bool = True,
    override_warning: bool = False
) -> AlmaResponse
```

Create a bibliographic record from a native, JSON-serializable field
structure — no hand-built MARCXML required. The `spec` is converted with
`build_alma_bib_xml(spec)` and funnelled into `create_record()`.

```python
spec = {
    "leader": "     nam a22     3i 4500",   # optional; documented default if omitted
    "fields": [
        {"tag": "008", "data": "..."},                       # control field
        {"tag": "245", "ind1": "1", "ind2": "0",
         "subfields": [["a", "Data Reduction Methods"]]},
        {"tag": "650", "ind1": " ", "ind2": "0",
         "subfields": [["a", "Data reduction"]]},
        {"tag": "650", "ind1": " ", "ind2": "0",             # repeated tags OK
         "subfields": [["a", "Data science"]]},
    ],
}
response = bibs.create_record_from_fields(spec)
```

##### create_record_from_pymarc() *(new in 0.5.0)*

```python
def create_record_from_pymarc(
    self,
    record: Any,          # a pymarc.Record
    validate: bool = True,
    override_warning: bool = False
) -> AlmaResponse
```

Adapter from a `pymarc.Record` to `create_record_from_fields()`. Requires
the optional extra `pip install almaapitk[pymarc]`; without it the method
raises a clear, actionable error. The core install pulls no pymarc.

##### build_alma_bib_xml() *(new in 0.5.0, module-level helper)*

```python
from almaapitk import build_alma_bib_xml

def build_alma_bib_xml(spec: Dict[str, Any], require_245: bool = False) -> str
```

Pure, network-free builder: converts the field `spec` (shape above) into
Alma's non-namespaced `<bib><record>` XML. Preserves field order, repeated
tags and repeated subfield codes; escapes XML exactly once; enforces MARC
content designation (3-digit tags, control-vs-data decided by the tag,
single lowercase letter/digit subfield codes, valid indicators). With
`require_245=True` it additionally rejects a spec lacking a 245 field.

##### update_record()

```python
def update_record(
    self,
    mms_id: str,
    marc_xml: str,
    validate: bool = True,
    override_warning: bool = True,
    override_lock: bool = True,
    stale_version_check: bool = False
) -> AlmaResponse
```

Update an existing bibliographic record.

##### get_record_marc() and update_record_marc()

```python
def get_record_marc(self, mms_id: str) -> pymarc.Record

def update_record_marc(
    self,
    mms_id: str,
    record: pymarc.Record,
    validate: bool = True,
    override_warning: bool = True,
    override_lock: bool = True,
    stale_version_check: bool = False
) -> AlmaResponse
```

The recommended way to change MARC fields: fetch as a `pymarc.Record`, edit any number of
fields, save once. Requires `pip install almaapitk[pymarc]` (`ImportError` without it). The
saved record replaces the bib's MARC.

##### Holdings Methods

| Method | Description |
|--------|-------------|
| `get_holdings(mms_id, holding_id=None)` | Get holdings for a bib record |
| `create_holding(mms_id, holding_data)` | Create a new holding record |

##### Items Methods

| Method | Description |
|--------|-------------|
| `get_items(mms_id, holding_id='ALL', item_id=None)` | Get items for a bib record |
| `create_item(mms_id, holding_id, item_data)` | Create a new item |
| `scan_in_item(mms_id, holding_id, item_pid, library, ...)` | Scan in an item |

##### scan_in_item()

```python
def scan_in_item(
    self,
    mms_id: str,
    holding_id: str,
    item_pid: str,
    library: str,
    department: Optional[str] = None,
    circ_desk: Optional[str] = None,
    work_order_type: Optional[str] = None,
    status: Optional[str] = None,
    done: bool = False,
    confirm: bool = True
) -> AlmaResponse
```

Scan in an item to a department with optional work order.

**Example:**

```python
bibs.scan_in_item(
    mms_id="99123456789",
    holding_id="22123456789",
    item_pid="23123456789",
    library="ACQ_LIB",
    department="ACQ_DEPT",
    work_order_type="AcqWorkOrder",
    status="CopyCataloging",
    done=False
)
```

##### Digital Representations Methods

| Method | Description |
|--------|-------------|
| `get_representations(mms_id, representation_id=None)` | Get digital representations |
| `create_representation(mms_id, access_rights_value, ...)` | Create a representation |
| `get_representation_files(mms_id, representation_id, file_id=None)` | Get files |
| `link_file_to_representation(mms_id, representation_id, file_path)` | Link a file |
| `update_representation_file(mms_id, representation_id, file_id, file_data)` | Update a file |

##### MARC Field Methods

| Method | Description |
|--------|-------------|
| `get_marc_subfield(mms_id, field, subfield, strict=False)` | Get MARC subfield values; reads control fields too. With `strict=True`, fetch/parse failures raise instead of returning `[]` (0.5.0) |
| `update_marc_field(mms_id, field, subfields, ind1, ind2, mode="replace_first")` | Update/replace/append a MARC field. `mode` = `replace_first` \| `replace_all` \| `append`; untargeted occurrences of a repeatable tag are always preserved (0.5.0). `subfields` accepts an ordered list of `[code, value]` pairs (repeated codes survive) alongside the legacy dict |

---

### Admin

Handles sets management and administrative operations.

#### Constructor

```python
Admin(client: AlmaAPIClient)
```

#### Key Methods

##### get_set_members()

```python
def get_set_members(
    self,
    set_id: str,
    expected_type: Optional[str] = None
) -> List[str]
```

Extract all member IDs from an Alma set using pagination.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `set_id` | `str` | Required | The ID of the Alma set |
| `expected_type` | `Optional[str]` | `None` | Validate type: `'BIB_MMS'`, `'USER'`, or `None` for auto-detect |

**Returns:** List of member IDs (MMS IDs for BIB sets, User IDs for USER sets)

**Example:**

```python
# Get all members from any set type
members = admin.get_set_members('25793308630004146')

# Get members with type validation
bib_ids = admin.get_set_members('25793308630004146', expected_type='BIB_MMS')
```

##### Convenience Methods

| Method | Description |
|--------|-------------|
| `get_user_set_members(set_id)` | Get user IDs from a USER set |
| `get_bib_set_members(set_id)` | Get MMS IDs from a BIB_MMS set |

##### get_set_info()

```python
def get_set_info(self, set_id: str) -> Dict[str, Any]
```

Get detailed information about a set.

**Returns:** Dictionary containing:
- `id`: Set ID
- `name`: Set name
- `description`: Set description
- `content_type`: Set type (`'BIB_MMS'`, `'USER'`)
- `status`: Set status
- `total_members`: Number of members
- `created_date`: Creation date
- `created_by`: Creator

##### validate_user_set()

```python
def validate_user_set(self, set_id: str) -> Dict[str, Any]
```

Validate that a set exists and is a USER type set.

**Returns:** Set information if valid

**Raises:** `AlmaValidationError` if set is not USER type

##### list_sets()

```python
def list_sets(
    self,
    limit: int = 25,
    offset: int = 0,
    content_type: str = None,
    include_member_counts: bool = False
) -> AlmaResponse
```

List sets with optional filtering.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | `int` | `25` | Maximum results (max 100) |
| `offset` | `int` | `0` | Starting point |
| `content_type` | `str` | `None` | Filter by type (`'BIB_MMS'`, `'USER'`) |
| `include_member_counts` | `bool` | `False` | Fetch member counts (slower) |

**Returns:** `AlmaResponse` containing the list of sets

##### get_set_metadata_and_member_count()

```python
def get_set_metadata_and_member_count(self, set_id: str) -> Dict[str, Any]
```

Get set metadata with processing estimates.

**Returns:** Dictionary containing:
- `basic_info`: Set details
- `member_info`: Member count and processing estimates
- `creation_info`: Creation details
- `processing_warnings`: List of warnings for large sets

---

### ResourceSharing

Handles resource sharing lending and borrowing requests via the Partners API.

#### Constructor

```python
ResourceSharing(client: AlmaAPIClient)
```

#### Key Methods

##### create_lending_request()

```python
def create_lending_request(
    self,
    partner_code: str,
    external_id: str,
    owner: str,
    format_type: str,
    title: str,
    citation_type: Optional[str] = None,
    mms_id: Optional[str] = None,
    **optional_fields
) -> Dict[str, Any]
```

Create a new lending request for a partner.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `partner_code` | `str` | Required | Partner institution code |
| `external_id` | `str` | Required | External identifier for the request |
| `owner` | `str` | Required | Resource sharing library code (e.g., `'MAIN'`) |
| `format_type` | `str` | Required | Request format (`'PHYSICAL'` or `'DIGITAL'`) |
| `title` | `str` | Required | Resource title (required unless mms_id provided) |
| `citation_type` | `Optional[str]` | `None` | Resource type (`'BOOK'`, `'JOURNAL'`) |
| `mms_id` | `Optional[str]` | `None` | Alma MMS ID if resource exists |

**Optional Fields:**
- `author`: str
- `isbn`: str
- `issn`: str
- `publisher`: str
- `year`: str
- `volume`: str
- `issue`: str
- `pages`: str
- `doi`: str
- `pmid`: str
- `status`: Dict[str, str]
- `level_of_service`: Dict[str, str]
- `rs_note`: List[Dict]

**Returns:** Created lending request dictionary with `request_id`

**Example:**

```python
request = rs.create_lending_request(
    partner_code="PARTNER_01",
    external_id="EXT-2025-001",
    owner="MAIN",
    format_type="PHYSICAL",
    title="Introduction to Library Science",
    citation_type="BOOK",
    author="Smith, John",
    isbn="978-0-123456-78-9"
)
print(f"Request ID: {request['request_id']}")
```

##### get_lending_request()

```python
def get_lending_request(
    self,
    partner_code: str,
    request_id: str
) -> Dict[str, Any]
```

Retrieve a lending request by ID.

**Returns:** Lending request data dictionary

##### create_lending_request_from_citation()

```python
def create_lending_request_from_citation(
    self,
    partner_code: str,
    external_id: str,
    owner: str,
    format_type: str,
    pmid: Optional[str] = None,
    doi: Optional[str] = None,
    source_type: Optional[str] = None,
    **override_fields
) -> Dict[str, Any]
```

Create a lending request with metadata auto-populated from PubMed or Crossref.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `partner_code` | `str` | Required | Partner institution code |
| `external_id` | `str` | Required | External identifier |
| `owner` | `str` | Required | Resource sharing library code |
| `format_type` | `str` | Required | Request format |
| `pmid` | `Optional[str]` | `None` | PubMed ID |
| `doi` | `Optional[str]` | `None` | Digital Object Identifier |
| `source_type` | `Optional[str]` | `None` | Explicit source: `'pmid'` or `'doi'` |

**Example:**

```python
# Using PubMed ID
request = rs.create_lending_request_from_citation(
    partner_code="RELAIS",
    external_id="ILL-2025-001",
    owner="MAIN",
    format_type="DIGITAL",
    pmid="33219451",
    source_type='pmid'
)
```

##### get_request_summary()

```python
def get_request_summary(self, request_data: Dict[str, Any]) -> Dict[str, str]
```

Extract key information from a lending request for display.

**Returns:** Summary dictionary with key fields

##### Partners (issue #74)

```python
list_partners(status: Optional[str] = None, limit: int = 10, offset: int = 0) -> List[Dict]
get_partner(partner_code: str) -> Dict
create_partner(partner_data: Dict) -> AlmaResponse
update_partner(partner_code: str, partner_data: Dict) -> AlmaResponse
delete_partner(partner_code: str) -> AlmaResponse
```

On `/almaws/v1/partners`. `list_partners` filters by status (`ACTIVE`/`INACTIVE`) and pages, as
Alma documents. Create and update check the fields Alma marks mandatory, including those each
partner type needs, and raise `AlmaValidationError` naming every missing field before sending.
An update may not change the partner's code. Delete relies on Alma's own error when the partner
is still in use.

---

### Analytics

Pulls Alma Analytics report headers and row data via the Analytics
endpoint. Pagination across large reports is handled internally.

> **Important:** Analytics runs against a single shared production DB.
> SANDBOX has no analytics endpoint — always construct your client with
> `AlmaAPIClient('PRODUCTION')` (and the corresponding
> `ALMA_PROD_API_KEY`) for analytics calls, even when the rest of a
> script uses SANDBOX.

#### Constructor

```python
Analytics(client: AlmaAPIClient)
```

```python
from almaapitk import AlmaAPIClient, Analytics

analytics = Analytics(AlmaAPIClient('PRODUCTION'))
```

See the source under `src/almaapitk/domains/analytics.py` for full
method signatures (headers, row iteration with pagination, report
metadata).

`fetch_report_rows` never returns a report that is not whole: a report that breaks off midway
raises `AlmaAPIError` with the pages and rows received (#313). A report that stops moving raises
`AlmaAnalyticsStalledError`: after `max_empty_pages` empty pages (default 20) or
`max_repeated_pages` identical pages in a row (default 5, at least 2; #314).

---

### Configuration

Foundation for the Alma Configuration API (issue #22). The class
skeleton landed in the 0.3.1 development series; concrete methods for
organizations and locations (#24, #25), code tables (#26, #27), letters
and grab-bag (#30, #33, #35) shipped in 0.4.0. See
[`domains/configuration.md`](domains/configuration.md) for the full
methods reference. The class is exported from the public API so consumer code
can already type-annotate and instantiate against it.

#### Constructor

```python
Configuration(client: AlmaAPIClient)
```

```python
from almaapitk import AlmaAPIClient, Configuration

config = Configuration(AlmaAPIClient('SANDBOX'))
```

---

## Utilities

### TSVGenerator

Config-driven utility for creating TSV files from Alma sets.

#### Constructor

```python
TSVGenerator(config_path: str)
```

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `config_path` | `str` | Path to JSON configuration file |

#### Methods

##### generate_tsv()

```python
def generate_tsv(
    self,
    set_id_override: str = None,
    environment_override: str = None
) -> str
```

Generate TSV file based on configuration.

**Returns:** Path to the created TSV file

##### preview_config()

```python
def preview_config(self) -> None
```

Print a preview of the current configuration.

#### Configuration File Structure

```json
{
    "input": {
        "alma_set_id": "25793308630004146",
        "environment": "SANDBOX"
    },
    "columns": [
        {
            "name": "MMS_ID",
            "source": "alma_set"
        },
        {
            "name": "Library_Code",
            "default_value": "LGBTQ"
        }
    ],
    "output_settings": {
        "file_prefix": "alma_input",
        "include_headers": false,
        "output_directory": "./output"
    }
}
```

#### Convenience Functions

```python
from almaapitk import TSVGenerator

# Create TSV from config
tsv_path = create_tsv_from_config('config.json')

# Preview configuration
preview_config('config.json')

# Create sample config
create_sample_config('sample_config.json')
```

---

### Citation Metadata

Fetch article metadata from PubMed and Crossref.

#### CitationMetadataError

```python
class CitationMetadataError(Exception):
    """Base exception for citation metadata errors."""
    pass
```

#### Functions

##### get_pubmed_metadata()

```python
def get_pubmed_metadata(pmid: str) -> Dict[str, Any]
```

Fetch article metadata from PubMed using PubMed ID.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `pmid` | `str` | PubMed ID (e.g., `'12345678'`) |

**Returns:** Dictionary with:
- `title`: Article title
- `authors`: List of author names
- `author`: Comma-separated author string
- `journal`: Journal name
- `year`: Publication year. Read from `PubDate/Year`, falling back to the first
  4-digit year inside `PubDate/MedlineDate` and then to `ArticleDate/Year`
  *(0.5.1)*. PubMed omits `<Year>` on irregular cover dates — a month range, a
  season, a year span — so `<Year>` alone silently lost the year on those
  records. `MedlineDate` is tried before `ArticleDate` because it is the
  issue's cover date, which is the year a citation should carry
- `medline_date`: Raw `PubDate/MedlineDate` string when the record has one
  (e.g. `'2023 Jan-Feb 01'`), else `''` *(new in 0.5.1)*. The original of a
  year that had to be derived
- `volume`: Journal volume
- `issue`: Journal issue
- `pages`: Page range
- `doi`: DOI if available
- `pmid`: PubMed ID
- `issn`: ISSN
- `publication_date`: Full publication date — the joined year/month/day, never
  the raw `MedlineDate` string (`ResourceSharing` passes this straight into
  Alma's `year` field)

**Raises:**
- `PubMedError`: If API request fails
- `ValueError`: If PMID is invalid format

##### get_crossref_metadata()

```python
def get_crossref_metadata(doi: str) -> Dict[str, Any]
```

Fetch article metadata from Crossref using DOI.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `doi` | `str` | Digital Object Identifier |

**Returns:** Dictionary with same fields as PubMed, plus:
- `publisher`: Publisher name
- `type`: Work type

**Raises:**
- `CrossrefError`: If API request fails
- `ValueError`: If DOI is invalid

##### enrich_citation_metadata()

```python
def enrich_citation_metadata(
    pmid: Optional[str] = None,
    doi: Optional[str] = None,
    source_type: Optional[str] = None
) -> Dict[str, Any]
```

Fetch citation metadata from PubMed or Crossref with fallback support.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `pmid` | `Optional[str]` | `None` | PubMed ID |
| `doi` | `Optional[str]` | `None` | Digital Object Identifier |
| `source_type` | `Optional[str]` | `None` | Explicit source: `'pmid'`, `'doi'`, or `None` for auto-detect |

**Returns:** Metadata dictionary with `source` field indicating which API was used

**Example:**

```python
from almaapitk.utils.citation_metadata import enrich_citation_metadata

# Explicit source
metadata = enrich_citation_metadata(pmid="33219451", source_type='pmid')
print(f"Source: {metadata['source']}")  # 'pubmed'

# Auto-detect with fallback
metadata = enrich_citation_metadata(pmid="33219451", doi="10.1038/example")
```

### Personal-data mask

`redact` and `redact_text` (issue #256) give masked copies, for writing records or messages to
logs, reports or tickets. The arguments are never changed.

| Function | Description |
|----------|-------------|
| `redact(obj)` | Masked copy of a record, list or string, by Alma field name. |
| `redact_text(text)` | Masked copy of a string (log line, message, serialised body). Non-strings are returned unchanged. |

```python
from almaapitk import redact, redact_text

safe_record = redact(user_record)
safe_line = redact_text(error_message)
```

Guide: [Personal-data mask](site/guides/personal-data-mask.md).

---

## See Also

- [Getting Started Guide](getting-started.md)
- [API Contract](API_CONTRACT.md)
- [Resource Sharing Guide](RESOURCE_SHARING_GUIDE.md)
- [CLAUDE.md](../CLAUDE.md) - Project guidelines and architecture
