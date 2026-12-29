# almaapitk

AlmaAPITK is a Python client library (SDK) for the Ex Libris Alma REST APIs: bibliographic records and MARC, holdings and items, users, acquisitions, resource sharing, configuration and Alma Analytics.

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

📖 **Documentation:** <https://hagaybar.github.io/AlmaAPITK/> — guides plus a full API reference generated from the source.

## What can I do with it?

| Task | Method | Docs |
|---|---|---|
| Read the holdings and items of a record | `BibliographicRecords.get_holdings`, `BibliographicRecords.get_items` | [Bibs](https://hagaybar.github.io/AlmaAPITK/reference/bibs/) |
| Edit MARC fields with pymarc | `BibliographicRecords.get_record_marc`, `BibliographicRecords.update_record_marc` | [Bibs](https://hagaybar.github.io/AlmaAPITK/reference/bibs/) |
| Download a large Analytics report (paging handled) | `Analytics.fetch_report_rows` | [Analytics](https://hagaybar.github.io/AlmaAPITK/reference/analytics/) |
| Look up and update a patron | `Users.get_user`, `Users.update_user` | [Users](https://hagaybar.github.io/AlmaAPITK/reference/users/) |
| Update many patrons' emails, dry run first | `Users.bulk_update_emails` | [Users](https://hagaybar.github.io/AlmaAPITK/reference/users/) |
| List a patron's loans | `Users.list_user_loans` | [Users](https://hagaybar.github.io/AlmaAPITK/reference/users/) |
| Place a borrowing request for a patron | `Users.create_user_rs_request` | [Users](https://hagaybar.github.io/AlmaAPITK/reference/users/) |
| Create a lending request from a partner | `ResourceSharing.create_lending_request` | [Resource sharing](https://hagaybar.github.io/AlmaAPITK/reference/resource-sharing/) |
| Build an itemized set and add members | `Admin.create_set`, `Admin.add_members_to_set` | [Sets](https://hagaybar.github.io/AlmaAPITK/reference/admin/) |
| Check whether an order line is invoiced | `Acquisitions.check_pol_invoiced` | [Acquisitions](https://hagaybar.github.io/AlmaAPITK/reference/acquisitions/) |
| Create an invoice with its lines; **it is also approved** unless you pass `auto_process=False` | `Acquisitions.create_invoice_with_lines` | [Acquisitions](https://hagaybar.github.io/AlmaAPITK/reference/acquisitions/) |
| Read libraries, locations and code tables | `Configuration.list_libraries`, `Configuration.list_locations`, `Configuration.get_code_table` | [Configuration](https://hagaybar.github.io/AlmaAPITK/reference/configuration/) |
| Walk any paged list | `AlmaAPIClient.iter_paged` | [Client](https://hagaybar.github.io/AlmaAPITK/reference/client/) |
| Run one call over thousands of records, paced | `bulk_call` (`pip install "almaapitk[async]"`) | [Async client](https://hagaybar.github.io/AlmaAPITK/guides/async-client/) |
| Call an endpoint the library does not wrap | `AlmaAPIClient.raw_request` | [Raw requests](https://hagaybar.github.io/AlmaAPITK/guides/raw-requests/) |

Which Alma endpoints are wrapped, and by which method: [endpoint map](https://hagaybar.github.io/AlmaAPITK/reference/endpoint-map/).

## Features

- **Simple API Client**: Easy-to-use HTTP client with automatic authentication and error handling
- **Domain Classes**: High-level abstractions for common Alma operations
  - `Acquisitions` - POL operations, invoicing, item receiving
  - `Admin` - Sets management (BIB_MMS, USER), full CRUD + member management
  - `Analytics` - Analytics reports with pagination support
  - `BibliographicRecords` - Bib records, holdings, items; structure-driven
    record creation (`create_record_from_fields`, optional pymarc adapter);
    MARC editing with pymarc (`get_record_marc`, `update_record_marc`)
  - `Configuration` - Libraries/locations, code tables, letters, mapping tables
    *(active expansion area — more endpoints land in each 0.x release)*
  - `ResourceSharing` - Lending/borrowing via Partners API
  - `Users` - User management, loans, requests, CRUD, search, expiry
    processing; resource-sharing borrowing requests with a body builder
    (`build_user_rs_request`) and opt-in code-table validation
- **Environment Support**: Seamless switching between Sandbox and Production
- **Response Wrapper**: Consistent response handling with `AlmaResponse`
- **Comprehensive Logging**: Built-in logging with automatic API key redaction

## Installation

```bash
pip install almaapitk
```

Or with Poetry:

```bash
poetry add almaapitk
```

## Quick Start

### Setup

Set your Alma API keys as environment variables:

```bash
export ALMA_SB_API_KEY="your-sandbox-api-key"
export ALMA_PROD_API_KEY="your-production-api-key"
```

### Basic Usage

```python
from almaapitk import AlmaAPIClient, AlmaAPIError

# Initialize client (uses ALMA_SB_API_KEY)
client = AlmaAPIClient('SANDBOX')

# Make API calls
try:
    response = client.get('almaws/v1/conf/libraries')
    if response.success:
        libraries = response.json()
        for lib in libraries.get('library', []):
            print(f"Library: {lib['name']}")
except AlmaAPIError as e:
    print(f"API error: {e} (status: {e.status_code})")
```

### Using Domain Classes

```python
from almaapitk import AlmaAPIClient

client = AlmaAPIClient('SANDBOX')

# Acquisitions operations
# Note: get_pol returns a plain dict directly
pol = client.acq.get_pol("POL-12345")
print(f"POL Status: {pol['status']['value']}")

# User operations
# Note: get_user takes a primary ID (NOT email) and returns an AlmaResponse
user_response = client.users.get_user("PRIMARY_ID_12345")
user_data = user_response.json()
print(f"User: {user_data['full_name']}")
```

The client reaches five areas directly: `client.acq`, `client.bibs`, `client.users`,
`client.analytics` and `client.conf`. Creating the class yourself works the same, and is
how you reach `Admin` and `ResourceSharing`:

```python
from almaapitk import AlmaAPIClient, Users

client = AlmaAPIClient('SANDBOX')
users = Users(client)
user_response = users.get_user("PRIMARY_ID_12345")
```

### Working with Bibliographic Records

```python
from almaapitk import AlmaAPIClient, BibliographicRecords

client = AlmaAPIClient('SANDBOX')
bibs = BibliographicRecords(client)

# Get a bib record (signature: get_record(mms_id, view="full", expand=None))
record = bibs.get_record("99123456789")

# Get holdings for a bib
holdings = bibs.get_holdings("99123456789")
```

To change MARC fields, fetch the record as a [pymarc](https://pymarc.readthedocs.io/) object,
edit as many fields as you need, and save once (`pip install "almaapitk[pymarc]"`):

```python
import pymarc
from almaapitk import AlmaAPIClient

client = AlmaAPIClient('SANDBOX')
mms_id = "991234567890123456"

record = client.bibs.get_record_marc(mms_id)      # a pymarc.Record
record["245"]["a"] = "New title"
record.add_ordered_field(pymarc.Field(
    tag="650",
    indicators=[" ", "0"],
    subfields=[pymarc.Subfield(code="a", value="Data science")],
))
client.bibs.update_record_marc(mms_id, record)    # one save for all edits
```

### Resource Sharing

```python
from almaapitk import AlmaAPIClient, ResourceSharing

client = AlmaAPIClient('SANDBOX')
rs = ResourceSharing(client)

# Create a lending request
# Mandatory: partner_code, external_id, owner, format_type, title
# (citation_type is required unless mms_id is supplied)
result = rs.create_lending_request(
    partner_code="PARTNER_CODE",
    external_id="EXT-2025-001",
    owner="MAIN",                  # resource sharing library code
    format_type="PHYSICAL",
    title="Introduction to Python",
    citation_type="BOOK",
    author="Smith, John",
)
```

### Analytics Reports

```python
from almaapitk import AlmaAPIClient, Analytics

# Analytics API only works with PRODUCTION
client = AlmaAPIClient('PRODUCTION')
analytics = Analytics(client)

# Get column headers for a report
report_path = "/shared/University/Reports/MyReport"
headers = analytics.get_report_headers(report_path)
print(f"Columns: {headers}")

# Fetch rows with pagination (limit must be 25-1000)
rows = analytics.fetch_report_rows(report_path, limit=100, max_rows=500)
for row in rows:
    print(row)  # Dict with Column0, Column1, etc.

# Optional: pass a progress_callback to track progress for large reports.
# The callback receives one argument: the cumulative row count fetched so far.
def show_progress(rows_so_far: int) -> None:
    print(f"  fetched {rows_so_far} rows...")

rows = analytics.fetch_report_rows(
    report_path,
    limit=100,
    max_rows=500,
    progress_callback=show_progress,
)

# A report stuck on Alma's side raises AlmaAnalyticsStalledError (an
# AlmaAPIError) after 20 pages or 10 minutes without new rows. Pass
# should_stop to cancel a running fetch (raises AlmaOperationCancelled).
rows = analytics.fetch_report_rows(report_path, should_stop=job.is_cancelled)
```

### Many calls at once: the async client

`pip install "almaapitk[async]"` adds `AsyncAlmaAPIClient`: the same settings, responses and
errors as `AlmaAPIClient`, with `await client.get(...)` / `post` / `put` / `delete`, so a job can
run many calls concurrently. A GET is retried on 429 and server errors; writes are never retried
unless you pass `retry_writes=True`. It does not pace itself: keep calls in flight under Alma's
limits, or use `bulk_call(client, items, operation)`, which runs one operation over many items
from plain sync code, paced under Alma's limits, and returns each success and each failure (with
its tracking ID) in input order. Guide: `docs/site/guides/async-client.md`.

### Alma Lab: test API calls and keep evidence

`pip install "almaapitk[lab]"`, then run `almaapitk-lab` for a full-screen app that runs any
almaapitk operation and shows the request and response side by side. Scripts and agents use
`almaapitk-lab call bibs.get_record --mms-id <mms_id> --expect "status == 200"`. Every call
leaves an evidence record (exact request, raw response, versions, time) in
`alma-lab-evidence/`, which holds real IDs: keep it out of git. Writes are confirmed one by one,
with the method name typed on Production. Guide: `docs/site/guides/alma-lab.md`.

The "Raw · all Alma endpoints" branch (and `almaapitk-lab raw GET almaws/v1/...`) reaches every
endpoint in Alma's API definitions, including ones almaapitk does not wrap yet; an update always
starts from the current record. In code, the same reach is `client.raw_request(method, path)`
(guide: `docs/site/guides/raw-requests.md`).

## API Reference

### Core Classes

| Class | Description |
|-------|-------------|
| `AlmaAPIClient` | Main HTTP client for Alma API |
| `AlmaResponse` | Response wrapper with `.data`, `.json()`, `.success`, `.status_code` |
| `AlmaAPIError` | Base exception for API errors |
| `AlmaValidationError` | Exception for validation failures |

### Domain Classes

| Class | Description |
|-------|-------------|
| `Acquisitions` | POL operations, invoicing, item receiving |
| `Analytics` | Analytics reports with pagination (ResumptionToken) |
| `Users` | User management, email updates |
| `BibliographicRecords` | Bib records, holdings, items, scan-in |
| `Admin` | Sets management (BIB_MMS, USER sets) |
| `Configuration` | Libraries/locations, code tables, letters, mapping tables (active growth area) |
| `ResourceSharing` | Lending/borrowing via Partners API |

### Utilities

| Class | Description |
|-------|-------------|
| `TSVGenerator` | TSV file generation utilities |
| `CitationMetadataError` | Exception for citation metadata errors |

## Environment Configuration

See [Quick Start → Setup](#setup) for environment variable setup. The client
automatically picks `ALMA_SB_API_KEY` for `'SANDBOX'` and `ALMA_PROD_API_KEY`
for `'PRODUCTION'`.

## Error Handling

```python
from almaapitk import AlmaAPIClient, AlmaAPIError, AlmaValidationError

client = AlmaAPIClient('SANDBOX')

try:
    response = client.get('almaws/v1/users/invalid-user')
except AlmaValidationError as e:
    # Input validation failed
    print(f"Validation error: {e}")
except AlmaAPIError as e:
    # API returned an error
    print(f"API error: {e}")
    print(f"Status code: {e.status_code}")
    print(f"Response: {e.response}")
```

## Requirements

- Python 3.12+
- requests

## License

MIT License - see [LICENSE](LICENSE) for details.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## Links

- [Alma API Documentation](https://developers.exlibrisgroup.com/alma/apis/)
- [GitHub Repository](https://github.com/hagaybar/AlmaAPITK)
