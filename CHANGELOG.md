# Changelog

All notable changes to `almaapitk` are documented in this file.

The format is based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning 2.0.0](https://semver.org/).

## [Unreleased]

### Added

- README, docs home and PyPI describe AlmaAPITK as a Python client library (SDK) for the Ex Libris
  Alma REST APIs; the README gains a "What can I do with it?" task table, kept true by a test;
  more PyPI keywords and classifiers (#347).
- Docs: an endpoint map listing every Alma REST operation and the method that calls it, generated
  from the code (`scripts/build_endpoint_map.py`, kept current by a test). Reference pages no
  longer embed source code (several times smaller) and link to it instead; every page has its own
  description (#344).

### Changed

- `Analytics.fetch_report_rows` logs a WARNING for each page identical to the page before it, since
  its rows may be duplicates. The rows returned are unchanged (#355).

### Fixed

- `Analytics.fetch_report_rows` keeps the last page of a finished report even when its rows
  match the pages before it, so a report of a low-cardinality value no longer stops with
  `AlmaAnalyticsStalledError`; an identical page that says the report is not finished still
  stops the fetch (#353).
- `AsyncAlmaAPIClient` encodes query parameters as the sync client does for a list of
  `(key, value)` pairs, a set or other iterable, and `bytes`. A list of pairs used to raise
  `AttributeError`; a set or `bytes` value was sent as its Python text form.
  `bytes` that are not UTF-8 are sent unchanged, percent-encoded (#366).
- A `bulk_call` refused because the client is already running one no longer closes the running
  call's connections (#369).
- Alma Lab now shows the Alma address for methods that build it with a one-line helper, such as
  `ResourceSharing.get_partner`, `update_partner` and `delete_partner` (#342).
- The endpoint map and Alma Lab list both writes of `Acquisitions.receive_and_keep_in_department`:
  the receive and the scan-in, which it makes through a second domain object (#373).
- The endpoint map says it follows `main` and can be ahead of the PyPI release (#374).

## [0.9.0] — 2026-12-21

### Upgrading from 0.8.0

Some calls that used to run on now stop or say more. Scripts that call these should expect it:

- `AlmaAPIClient.iter_paged` raises `AlmaAPIError` when Alma repeats a page (#315), or when no
  record comes although the total is above zero, e.g. a mistyped `record_key` (#316). A walk that
  ends short after some records logs a WARNING and returns them.
- `Analytics.fetch_report_rows` raises `AlmaAnalyticsStalledError` after 5 identical pages in a
  row (`max_repeated_pages`, #314).
- `Users.process_users_batch`, `Users.bulk_update_emails` and
  `Admin.list_sets(include_member_counts=True)` stop on a rejected key, or after 20 failures in a
  row; untried items come back with `success` False and an `error` starting "Not tried" (#317).
- Each automatic retry logs a WARNING and, with `rate_limit` set, counts toward it (#318).

Everything else is additive: the async client and `bulk_call` need the new `async` extra, and
partner management is new methods only.

### Added

- **Run one operation over many items, paced, from ordinary scripts** (#283): `bulk_call`
  (module `almaapitk.aio`, needs `pip install almaapitk[async]`) takes an
  `AsyncAlmaAPIClient`, a list of items and an `async def op(client, item)`, runs several at
  once (`max_concurrency`, default 10) and returns a `BulkResult`: successes and errors in
  input order, each error with its position, item, exception and Alma tracking ID. One
  failure never stops the batch (`on_error` `collect`, `skip` or `raise`). Every request is
  paced, retries included: default 25/sec in production and 8/sec in Sandbox, never above
  Alma's published 50/sec and 10/sec, and within its per-minute limits (1500 / 300). GETs are
  retried as the client does; writes only when the client or the call has `retry_writes=True`
  (`bulk_call` has no switch of its own; `retry_writes` must be a real `True` or `False`, so a
  string such as `"false"` is refused). `bulk_call_async` is the
  awaitable form. Guide: `docs/site/guides/async-client.md`.

- **An async client for many Alma calls at once** (#282): `AsyncAlmaAPIClient` (module
  `almaapitk.aio`, new optional extra `pip install almaapitk[async]`, which adds aiohttp).
  `get`, `post`, `put` and `delete` are awaitable and take the same settings (environment,
  `api_key` or the `ALMA_*_API_KEY` variables, `region`, `host`, `timeout`, `max_retries`,
  `backoff_factor`) and return the same `AlmaResponse` and typed errors as `AlmaAPIClient`.
  A GET that gets 429 or a server error is retried, following Alma's `Retry-After` hint when
  present (capped at 120 seconds), else backing off 1, 2, 4 seconds. Writes are never retried
  unless the caller passes `retry_writes=True`. `import almaapitk` works without aiohttp.
  Guide: `docs/site/guides/async-client.md`.

- **Scripts can look up, create, edit and remove resource-sharing partners** (#74):
  `ResourceSharing` gains `list_partners` (status `ACTIVE`/`INACTIVE` and paging only, as Alma
  documents), `get_partner`, `create_partner`, `update_partner` and `delete_partner`, on
  `/almaws/v1/partners`. Create and edit check the fields Alma marks mandatory, including the
  details each partner type needs (e.g. `iso_18626_details.ill_server` and `iso_symbol` for an
  ISO 18626 partner), and raise `AlmaValidationError` naming every missing field before anything
  is sent. An edit may not change the partner's code. Delete relies on Alma's own error when the
  partner is still in use. A read-only SANDBOX test is in `tests/sandbox/rs-partners/`.

### Changed

- **Walking a paged list stops when Alma repeats a page** (#315): some Alma lists ignore
  `limit`/`offset` and send the same records every time. `AlmaAPIClient.iter_paged` used to loop
  forever on such a list, or hand the same records back many times. It now raises `AlmaAPIError`,
  naming the endpoint and the offset, as soon as a page holds the same records as the page before
  it; none of the repeated records are handed back. Normal walks are unchanged.
- **A report that keeps sending the same page is stopped** (#314): the stall guard in
  `Analytics.fetch_report_rows` only noticed empty pages, so a report that kept answering with
  the same full page was fetched forever. It now raises `AlmaAnalyticsStalledError` when
  `max_repeated_pages` identical pages arrive in a row (new keyword argument, default 5, at
  least 2). Up to four identical pages in a row are kept as real data. Reports that make
  progress, including those that reuse one token on every page, are unchanged.

### Fixed

- **Automatic retries show in the log and count toward the pace limit** (#318): when Alma
  answered 429 or 5xx, the client quietly tried the call again (up to three more times) and
  logged and counted it once. Each retry now logs a WARNING, "Retrying request", with the method,
  the endpoint (no host, no query string, no key), the attempt number, the reason (`HTTP 503`, or
  the error's type) and the wait in seconds. With `rate_limit` set, each retry counts as a request
  and waits for room in the window before it is sent. How many times and how long the client
  retries is unchanged. A caller's own `retry=` object works as before; its retries are not
  logged or counted.
- **Batch jobs stop early when every remaining item is bound to fail** (#317):
  `Users.process_users_batch`, `Users.bulk_update_emails` and
  `Admin.list_sets(include_member_counts=True)` used to try every item even when Alma had
  rejected the key or was down (about four minutes per item with Alma not answering). They now
  stop at once on a rejected key (HTTP 401), and after 20 rate-limit, server, timeout or
  connection failures in a row; one success resets the count. Every input still gets a result:
  the ones not tried have `success` False (for sets, `number_of_members.value` is `"ERROR"`)
  and an `error` that starts with "Not tried". Errors for one item (not found, invalid data)
  never stop a batch.

- **Walking a paged list never drops records without saying so** (#316):
  `AlmaAPIClient.iter_paged` now moves on by the records it actually received, so a
  `page_size` above an endpoint's per-page cap no longer skips records. When a walk ends
  before the reported `total_record_count` after some records, a WARNING gives both numbers
  and the endpoint, and the records are returned. When no record came at all although the
  total is above zero (for example a mistyped `record_key`), `AlmaAPIError` is raised.
  Normal walks make the same requests as before. Limit: on a list that reports no total, a
  short page still ends the walk, so keep `page_size` at or below such an endpoint's cap.

## [0.8.0] — 2026-12-21

### Upgrading from 0.7.0

Calls that used to carry on quietly now raise. Scripts that call these should expect the error:

- `Acquisitions.check_pol_invoiced` raises `AlmaAPIError` when it cannot check (#245); the
  `search_error` key is gone. `create_invoice_with_lines(check_duplicates=True)` checks before
  creating anything (#319).
- `Analytics.fetch_report_rows` raises `AlmaAPIError` when a report breaks off midway (#313).
- A POST whose answer is lost to a broken connection is no longer resent; the error is raised (#323).
- `Users.extract_user_emails` entries lost the `type` and `original_entry` keys (#244).
- Error messages, reprs and log lines are masked for personal data (#256); returned data is not.
  `repr()` of an `AlmaAPIError` or `AlmaValidationError` shows only the masked message, not the
  constructor arguments.

These calls keep working but can give a different result:

- `Acquisitions.check_pol_invoiced` reads past the first 100 invoices and the first 100 lines of an
  invoice (#320), so `create_invoice_with_lines(check_duplicates=True)` can refuse an invoice it
  used to create.
- `ResourceSharing.create_lending_request` sends `mms_id` and `requested_media` as plain strings,
  not wrapped in `{"value": ...}` (#242, #243).
- `redact_sensitive_data(data, patterns)` adds `patterns` to the built-in list instead of replacing
  it.

New options are off by default. Smaller changes are listed under Changed and Fixed below.

### Added

- **Edit several MARC fields in one save** (#19): `BibliographicRecords.get_record_marc(mms_id)`
  returns the bib as a `pymarc.Record`, and `update_record_marc(mms_id, record)` saves it back in
  one call, with the same options as `update_record`. This is now the recommended way to change
  MARC fields; `update_marc_field` and the other helpers are unchanged. Needs the existing
  `almaapitk[pymarc]` extra; without it both methods raise `ImportError`.

- **Reach the main areas straight from the client** (#15): `client.acq`, `client.bibs`,
  `client.users`, `client.analytics` and `client.conf` give the `Acquisitions`,
  `BibliographicRecords`, `Users`, `Analytics` and `Configuration` objects without importing
  them. Each is created on first use and kept for that client; `switch_environment()` starts
  fresh ones. `Acquisitions(client)` and the other classes work as before.

- **Type hints visible to editors and type checkers** (#300): the package now ships an empty
  `py.typed` marker (PEP 561), so mypy, pyright and IDEs use the library's inline type hints.
  A unit test checks that the built wheel contains it.

- **Client-side pace limit** (#8): `AlmaAPIClient(rate_limit=N)` caps the client at N
  requests per minute over a rolling 60-second window. When the window is full the client
  waits until a slot frees and logs a WARNING with the wait (`sleep_seconds`) and how full
  the window is (`window_requests`, `rate_limit_per_min`). The value is used as given, not
  capped to Alma's published thresholds (production 1500/min, Sandbox 300/min). The limit is
  per client in one process; separate processes do not share a budget.
  **Default: off (`rate_limit=None`)**, by owner decision on 2026-12-15, so no consumer's job
  speed changes on upgrade; scripts that run bulk jobs turn pacing on when they want it.

- **Typed exceptions for resource-sharing create outcomes** (#198): a failing
  `POST /almaws/v1/users/{user_id}/resource-sharing-requests` now raises
  `AlmaRSDuplicateRequestError` (402362), `AlmaRSAvailabilityWarningError` (401604),
  `AlmaRSInvalidPickupLocationError` (401929), `AlmaRSMissingArticleFieldsError` (401930) or
  `AlmaRSPatronNotAffiliatedError` (401768), all under `AlmaRSRequestError` (an `AlmaAPIError`,
  so existing `except AlmaAPIError` blocks still catch them). Typed only on that endpoint;
  elsewhere the codes stay a plain `AlmaAPIError`.

- **One personal-data mask** (#256): `almaapitk.redact(obj)` and `almaapitk.redact_text(str)`
  expose the #142 logic as a public API with one field list (`almaapitk.redaction`). The list
  adds staff names in records (`created_by`, `operator`, `approved_by`, ...), free-text notes
  (user, request, receiving, vendor, renewal, cancellation-restriction notes, `note_text`),
  address parts, the lending request's requester contact (`text_email`, `text_postal_1`..`4`)
  and every `user_identifier` value (partial, last 3 characters); patron-typed request text (`comment`, `citation_note`)
  stays visible. Guide: `docs/site/guides/personal-data-mask.md`.

### Changed

- **The duplicate-invoice check reads long invoices to the end** (#320):
  `Acquisitions.check_pol_invoiced` now reads every line of every matching invoice. Before, it read
  only the first 100 lines of an invoice and the first 100 matching invoices, so an order line
  further down was reported as not invoiced. Invoices with up to 100 lines cost no extra request.
  `get_invoice_lines` is unchanged.

- **A report that breaks off midway raises an error** (#313): `Analytics.fetch_report_rows` now
  raises `AlmaAPIError` when a later page comes without report content, or a page says "not
  finished" without a token to continue. The message says how many pages and rows had arrived.
  Before, the rows so far were returned as if the report were complete. An empty finished report
  and a report cut by `max_rows` behave as before.

- **The duplicate-invoice check stops when it cannot check** (#245):
  `Acquisitions.check_pol_invoiced` now raises `AlmaAPIError` when the invoice search, or reading
  the lines of an invoice it found, fails. Before, it returned `is_invoiced: False` with a
  `search_error` key, so "could not check" read as "not invoiced"; the `search_error` key is gone.
  `create_invoice_with_lines(check_duplicates=True)` now stops with `AlmaAPIError` when a POL cannot
  be checked, instead of carrying on; since #319 (below) nothing is created in that case.
  **Callers that relied on the old result must handle the error.**

- **`Users.list_user_attachments` docstring flags its undocumented endpoint** (#175): the
  collection `GET /almaws/v1/users/{user_id}/attachments` is not in the public swagger (only
  `POST` is); it was verified live in SANDBOX. Documentation only, no behaviour change.

- **`Users.extract_user_emails` returns Alma's email entries** (#244): each item is Alma's own
  entry, unchanged (`email_address`, `preferred`, `email_type` as Alma's list of `{value, desc}`,
  `segment_type`, `description`, ...), plus `address` (the stripped `email_address`). The `type`
  key, which held the stringified type list, and the duplicate `original_entry` are removed.
  `address` is unchanged and `preferred` now comes straight from Alma (no `False` default when
  absent), so `process_users_batch` callers reading `address` and `.get("preferred")` are unaffected.

- **Every output path masks personal data** (#256). Log messages and tracebacks (not only
  context fields) are masked, and a filter on every `almapi.*` logger covers handlers a
  consumer attaches and Python's last-resort handler. `str()` / `repr()` of `AlmaAPIError`,
  `AlmaValidationError` and their subclasses are masked (`exc.args` stay raw). `repr()` of
  `AlmaResponse` and `AlmaAPIClient` show status / environment only. `requests` errors the
  client chains or re-raises are masked copies of the same type, so a traceback's "direct
  cause" block is masked. Alma Lab's saved files (evidence records, `--baseline-out`) are
  masked; its screen output stays raw. The reprs of lab and testing records are masked; the
  lab's export rule takes its personal fields from the shared list. Returned data is
  unchanged.
- **Alma Lab updates are filled back** (#256). A PUT edited from a masked baseline (CLI
  `--body-file`/`--baseline`, or the app) is applied field by field onto the record fetched
  fresh from Alma (after a masked-form "baseline changed" check), so masked fields left alone
  keep their real values; the field-level changes are shown on screen before sending and kept,
  masked, in the evidence (`body_diff` is now this list for JSON updates). A field set to
  `"<ask>"` is asked for at send time, sent and never saved (`<asked>` in evidence). No
  placeholder is ever sent: refused by the runner and, as a backstop, by the Lab's transport.
  JSON bodies only; an XML update holding a placeholder is refused.
- **Alma Lab app: user ID handles** (#256). Every user ID the app shows gets `@u1`, `@u2`, …
  beside it; any request input accepts a handle, swapped for the real ID at send time
  (`Ctrl+O` picks one). In memory only; headless commands refuse handles.
- `redact_text` no longer masks a path template (`users/{user_id}`), which broke Lab updates of
  user records from a saved baseline. New public helper: `almaapitk.redaction.is_user_id_field`.
- `repr()` of an `AlmaAPIError` / `AlmaValidationError` shows only the masked message (not the
  constructor arguments).
- Error strings in returned dicts (`result['error']` in some `Users` and `Admin` methods) are
  built from `str(exc)`, so they are masked now.
- A log message that is one whole JSON document is masked as data and written back
  re-serialised (indentation kept, key order kept; spacing may change).
- A malformed `%`-style log call on an `almapi.*` logger no longer reaches handlers rendered;
  Python's usual "--- Logging error ---" is printed and the caller is never interrupted.
- `redact_sensitive_data(data, patterns)`: `patterns` now **adds** credential patterns to the
  built-in list instead of replacing it.

- **Alma Lab: finding the right call.** A method's form says what it sends, including the
  query values it fixes (`approve_invoice` → `POST /acq/invoices/{invoice_id}?op=process_invoice`),
  and **Open in Raw** (`r`) opens that request in the Raw console, filled in. Raw query
  parameters with listed values (`op`, `view`, status filters) are dropdowns. Raw labels keep the
  end of the path visible, endpoints called with different `op` values say so instead of naming
  one method, and the form lists each method with its query. Search matches those query values,
  allowed values and method names. A method that sends two requests gets a row per request,
  and when all methods are in one domain the domain is named once, so the rows fit the pane.

### Fixed

- **The duplicate-invoice check runs before the invoice is created** (#319):
  `Acquisitions.create_invoice_with_lines(check_duplicates=True)` used to create the invoice and
  only then check the POLs, so each refusal left an empty invoice in Alma that the API cannot
  delete. Now a refusal creates nothing, and neither does a check that cannot be completed. When the invoice was created but none of its lines could
  be added, the `AlmaAPIError` names the invoice ID. Without `check_duplicates` the steps are
  unchanged.

- **A create is no longer sent again when the connection breaks on the answer** (#323). After a
  TLS error, or a proxy dropping the connection, while Alma's answer was coming back, a POST was
  repeated up to three times and could create duplicates. It is now sent once and the error is
  raised. GET, PUT and DELETE are still retried, and so is a POST whose connection was never
  made. A caller's own `retry=` object is used as given.

- **`ResourceSharing.create_lending_request`** (#242, #243): `mms_id` and `requested_media` are
  sent as plain strings, as the lending-request schema defines them (they were wrapped in
  `{"value": ...}`). `title` is optional when `mms_id` is given; without `mms_id`, `title` and
  `citation_type` are still required before any request is sent. Callers that pass `title`
  (including `create_lending_request_from_citation`) send exactly the same body as before.

## [0.7.0] — 2026-11-11

### Added

- **Alma Lab** (#230): an interactive API test tool, `almaapitk.lab`. `almaapitk-lab` opens a
  full-screen three-pane terminal app (needs the new `lab` extra, Textual); `almaapitk-lab call
  | run | list | show | export` is the headless form for scripts and agents. Operations are
  read from almaapitk's public methods, so new coverage appears automatically. Every call
  writes an evidence record (exact request with the key masked, raw response, tracking ID,
  retries, result, checks, versions, time) to `alma-lab-evidence/`. Every write is confirmed
  before it is sent (typed method name on Production); the lab's client never retries a write.
  Redacted export for sharing. Guide: `docs/site/guides/alma-lab.md`.
- **Alma Lab raw calls** (#183): a "Raw · all Alma endpoints" branch in the app and
  `almaapitk-lab endpoints` / `almaapitk-lab raw` headless, covering every endpoint in
  `docs/alma-swagger/` (bundled index `almaapitk/lab/data/alma_endpoints.json`, rebuilt with
  `python -m scripts.build_lab_endpoints`). A PUT starts from the current record, is refused if
  the record changed meanwhile, and records baseline and diff in the evidence. Production
  writes need `METHOD <last fixed segment>`, e.g. `PUT courses`. Credentials typed as query values
  (`password`, `apikey`, ...) are sent but recorded as `***`; a recorded `***` is refused on
  resend until you type the value again.
- **`AlmaAPIClient.raw_request(method, endpoint, ...)`** (#183): call any Alma path,
  including endpoints almaapitk does not wrap yet (Courses, TaskLists, new fields). It runs
  through the same engine as `get`/`post`/`put`/`delete`, so auth, region, session pooling,
  redacted logging and the typed error taxonomy all apply. Lower guarantee tier by design: no
  body validation, raw Alma payloads, no stability promise, no pagination (use `iter_paged`).
  Absolute URLs and verbs other than GET/POST/PUT/DELETE are refused before sending. A new
  meta test fails if a domain class calls an HTTP library directly. Guide:
  `docs/site/guides/raw-requests.md`.

### Changed

- **401, 429 and 5xx now outrank a mapped Alma error code** (#205). A body code in
  `ERROR_CODE_REGISTRY` used to win over the HTTP status, so an HTTP 429 carrying
  `401890` raised `AlmaResourceNotFoundError` and retry-on-rate-limit logic gave up.
  Now 401 raises `AlmaAuthenticationError`, 429 `AlmaRateLimitError` and 5xx
  `AlmaServerError`, whatever the code. 400/404 behaviour is unchanged. If you catch a
  mapped type (`AlmaResourceNotFoundError`, `AlmaDuplicateInvoiceError`,
  `AlmaInvalidPolModeError`) on a 401/429/5xx response, catch the status type instead.

### Fixed

- **`Configuration` list methods no longer truncate** (#139).
  `get_fee_transactions_report()` stopped at Alma's default of 10 records;
  `list_printers()`, `list_deposit_profiles()` and `list_circ_desks()` stopped at 100.
  All four now walk every page through `iter_paged`. `get_fee_transactions_report()`
  still returns exactly one page when you pass `limit` or `offset` yourself. The other
  seven list methods (libraries, departments, locations, code tables, mapping tables,
  import profiles, letters) no longer send `limit`/`offset`: Alma ignores both on those
  endpoints and always returns the full list (checked in SANDBOX).
- `client.iter_paged()` now yields a lone record that Alma serialised as a dict, instead
  of iterating over its keys.

## [0.6.0] — 2026-11-10

### Added

- **`Analytics.fetch_report_rows()` can no longer loop forever** (#229). If
  Alma kept answering `IsFinished=false` with a token but no rows, it used to
  request Alma without end, using up the shared daily API quota, and nothing
  could stop it. New keyword-only arguments, all with defaults:
  `max_empty_pages=20`, `max_stall_seconds=600`, `empty_page_delay=2.0`
  (doubling, at most 30 s, between empty pages), `max_pages=None`, and
  `should_stop=None` (checked before every request and during waits). New
  errors, both `AlmaAPIError` subclasses: `AlmaAnalyticsStalledError` and
  `AlmaOperationCancelled`. A reused resumption token is not treated as a
  stall; only pages without new rows count.
- **`AlmaTimeoutError`** (#196): `requests` connect / read timeouts are now
  raised as a typed `AlmaAPIError`. It is still a
  `requests.exceptions.Timeout`, so existing handlers keep working.
  `request_sent` tells a safe-to-retry connect timeout from an ambiguous read
  timeout.
- **Per-call `timeout=`** on `AlmaAPIClient.get/post/put/delete` and on
  `Users.create_user_rs_request` (#196).
- **`create_user_rs_request(..., reconcile=True, reconcile_marker=None)`**
  (#196): puts a marker in the request `note`. After a read timeout, or a
  `402362` "Patron has duplicate request", it finds the request through the
  linked hold in the user's active requests, which carries the note and the
  request id, and returns it. Verified end to end in SANDBOX with a forced
  timeout. Also `Users.find_user_rs_request_by_marker()` for checking later.
  (`external_id` cannot do this: Alma replaces the POSTed value.) Found in
  SANDBOX: a create with `override_blocks=True` took over 60 s, timed out on
  the client, and was created anyway.

### Changed

- **A stuck Analytics report now fails instead of hanging** (#229): after
  about 10 minutes, or 20 pages, without new rows, `fetch_report_rows()`
  raises `AlmaAnalyticsStalledError`. Adjust with `max_empty_pages` /
  `max_stall_seconds`.
- **`Retry-After` waits are capped at 120 s** in the client's default retry
  policy (#229). urllib3 otherwise honours up to 6 hours per retry. A
  caller-supplied `retry=` policy is unchanged.
- **`list_invoices` / `search_invoices`: `total_record_count` is now always
  Alma's grand total** (#173). At `offset=0` it used to be the length of the
  returned page, while at `offset>0` it was the grand total. Both methods now
  make one direct request and return Alma's payload unchanged. Callers that
  read `total_record_count` as "records in this page" should use
  `len(result["invoice"])`.
- **`TSVGenerator`: the unbuilt "direct TSV" mode is removed** (#170). With
  `use_direct_tsv` / `skip_tsv_generation` set, `alma_set_id` stopped being
  required, but nothing read those flags, so generation crashed later with
  `KeyError: 'alma_set_id'`. No consumer used the mode and it was never
  documented. `alma_set_id` is now always required, so such a config fails at
  load with "Missing 'alma_set_id'"; a config that also has `alma_set_id` runs
  exactly as before.

### Fixed

- **A 5xx that outlasts the retries is raised as `AlmaServerError`, not a raw
  `requests.exceptions.RetryError`** (#208). The error now carries the status
  and Alma's tracking ID, and `except AlmaAPIError` catches it. On the
  Analytics surface a 500 is no longer retried at all: Alma answers a
  nonexistent report path with 500, so a typo cost ~20 s of retries before
  failing. 429/502/503/504 are still retried there. A caller-supplied
  `retry=` policy is used as given; if it raises `RetryError`, that is wrapped
  too.
- **Invoice builders send schema-correct fields** (#172): line type as `type`,
  line VAT as `invoice_line_vat`, and `payment_method` as `{"value": code}`.
  Alma silently dropped the old names.
- **`iter_paged` no longer stops after one full page when Alma omits
  `total_record_count`** (#173); it now stops on a short or empty page.
- **PubMed titles and abstracts keep text inside inline markup** (`<i>`,
  `<sub>`, ...) instead of being cut at the first tag (#173).
- **Crossref `date-parts: [[null]]` gives an empty year, not `'None'`** (#173).
- **`get_request_summary` reports `owner`** instead of always `'N/A'` (#171).
- **`update_user_email` raises `AlmaValidationError` for invalid input**, as
  documented, instead of wrapping it in `AlmaAPIError` (#174).
- **Set members without a `link` are no longer dropped**: the canonical `id`
  is read first (#176).
- **`create_sample_config()` returns its path** instead of raising
  `NameError` (#169).
- `_build_invoice_line_structure`'s `currency` argument is documented as
  ignored: invoice lines inherit the invoice currency (#173).

### Internal

- **`make check` is the one local gate** (#221): the same test set CI runs,
  plus `poetry check --lock` (#204). CI gained a Tests job that runs
  `poetry install --sync`, so a stale `poetry.lock` now fails the PR instead
  of the release workflow.
- Repo housekeeping: the chunk pipeline is retired (#218), dated reports are
  archived (#223), and `CLAUDE.md` is trimmed (#222). Nothing in the wheel
  changes.

## [0.5.1] — 2026-09-02

### Fixed

- **PubMed publication year is no longer lost to `MedlineDate`** (#214).
  `get_pubmed_metadata` read the year only from `PubDate/Year`, but PubMed
  omits `<Year>` whenever the issue's cover date is irregular — a month range,
  a season, a year span — and puts the whole date in `<MedlineDate>` instead
  (`2023 Jan-Feb 01`). Those records came back with `year=''` even though the
  year was in the response. The year now falls back to the first 4-digit year
  inside `PubDate/MedlineDate`, then to `ArticleDate/Year`; `MedlineDate` is
  tried first because it is the issue's cover date, which is the year a
  citation should carry, while `ArticleDate` is the online-ahead-of-print date
  and can be a year earlier. A record with no year anywhere still yields `''`
  — never a guess. Found in production by the
  `Alma-RS-lending-request-automation` borrowing pipeline, where Alma rejects
  an article citation with no year (`alma_code 401930`).

### Added

- **`medline_date` on the PubMed metadata dict** — the raw
  `PubDate/MedlineDate` string when the record has one, else `''`. Keeps the
  original available to consumers whenever the year above had to be derived
  from it. Purely additive; existing keys are unchanged.

### Internal

- **`valid_collection_id` test fixture now verifies before use.** With
  `TEST_COLLECTION_ID` unset, `tests/integration/domains/test_bibs_collections.py`
  sent its placeholder default to the live SANDBOX and Alma answered "The
  parameter pid is invalid" — four hard failures unrelated to any code under
  test, which blocked Phase F of the release checklist. The fixture now probes
  the collection and skips when it is not usable, matching the `valid_mms_id`
  fixture beside it. No package behaviour changes. Surfaced during the 0.5.1
  release walk; see #216.

## [0.5.0] — 2026-07-22

### Documentation

- **Hosted documentation site** (MkDocs Material) published to GitHub Pages at
  <https://hagaybar.github.io/AlmaAPITK/>, built and deployed by
  `.github/workflows/docs.yml` on every push to `main`. Includes the existing
  getting-started / examples / error-handling / logging guides plus a full
  **API reference auto-generated from the source docstrings** (mkdocstrings),
  so method signatures and parameters can never drift from the code. Source
  lives in `docs/site/` + `mkdocs.yml`; the PyPI `Documentation` URL now points
  at the site. (`close()`'s docstring changed a `Raises: None` block to a
  `Note:` — no behavior change.)

### Added

- **L1 ResourceSharing contract tests** (`tests/unit/contracts/test_resource_sharing_contract.py`).
  Pin the `almaapitk` surface the `Alma-RS-lending-request-automation`
  consumer relies on — importable symbols, `ResourceSharing` construction,
  `create_lending_request` (returns a dict with `request_id`; `owner` sent as
  a plain string while `partner`/`format`/`citation_type` are wrapped;
  POSTs to `partners/{code}/lending-requests`; missing mandatory fields raise
  a client-side `ValueError` before any request), `get_lending_request`,
  `get_request_summary` output shape, `create_lending_request_from_citation`
  enrich-and-delegate, and the error hierarchy. Run with no creds/network via
  the dry-run harness; a regression in any pinned behavior goes red before a
  release is cut. Part of the consumer-rollout gate work (meta #158).
- **L1 BibliographicRecords collection contract tests** (`tests/unit/contracts/test_bibs_collections_contract.py`).
  Pin the surface the `Update_Alma_Digital_Collections` consumer relies on —
  `get_collection_members` (GET `bibs/collections/{id}/bibs`, paged, with
  `response.json()["total_record_count"]` exposed), `add_to_collection`
  (POST `{"mms_id": ...}` to the same path), `remove_from_collection`
  (DELETE `bibs/collections/{id}/bibs/{mms_id}`), and client-side
  `AlmaValidationError` on empty `collection_id`/`mms_id` before any request.
  This consumer is pinned far back (`>= 0.3.1`), so these contracts plus its
  own live SANDBOX smoke de-risk the bump to the current release. Part of the
  consumer-rollout gate work (meta #158).
- **Structure-driven bib creation** (issue #179). Three layers, all funnelling
  into the existing `BibliographicRecords.create_record(xml)`:
  - `build_alma_bib_xml(spec) -> str` — a new **public**, pure, network-free
    helper (exported from `almaapitk`). Turns a plain JSON-serialisable `spec`
    (`{"leader": ..., "fields": [...]}`) into Alma's **non-namespaced**
    `<bib><record>…</record></bib>` MARCXML. Preserves field order, supports
    repeated fields and repeated subfields, renders control fields (`00X` /
    fields carrying `data`) as `<controlfield>` and data fields as
    `ind1`/`ind2` + `<subfield>`. Uses a documented default leader when
    omitted. Lets `ElementTree` handle escaping so `&`/`<` are escaped
    **exactly once** (fixes the double-escaping of the old
    `_sanitize_xml_text` + ET path); only illegal XML control characters are
    stripped.
  - `BibliographicRecords.create_record_from_fields(spec)` — builds XML from a
    native field structure and creates the bib (`content_type=application/xml`).
    Zero new runtime dependencies.
  - `BibliographicRecords.create_record_from_pymarc(record)` — converts a
    `pymarc.Record` → spec → XML → create. `pymarc` is a new **optional extra**
    (`pip install almaapitk[pymarc]`) imported lazily; calling the adapter
    without it installed raises a clear, actionable `AlmaValidationError`. The
    core install pulls no pymarc.
  - Malformed specs (missing `tag`, a data field with neither `data` nor
    `subfields`, bad subfield pairs, multi-character indicators, …) raise
    `AlmaValidationError`.

  Purely additive — no existing signatures or behaviour change.

- **Resource-sharing borrowing-request builder** (issue #197).
  `build_user_rs_request(...)` — a new **public**, pure, network-free helper
  (`from almaapitk import build_user_rs_request`) that assembles the body for
  `Users.create_user_rs_request` from plain keyword arguments. Alma's
  plain-vs-`{"value": ...}` wrapping asymmetry (`owner` and
  `pickup_location_type` plain; `format`, `citation_type`, `pickup_location`
  wrapped) is encoded exactly once; `extra=` merges advanced fields under the
  same rules. The raw-dict path of `create_user_rs_request` is unchanged —
  `request_data` is still forwarded verbatim.
- **Opt-in validation + actionable errors for RS-borrowing creates**
  (issue #194). `Users.create_user_rs_request(..., validate=True)` rejects
  wrong code-table values for `format` / `citation_type` /
  `pickup_location_type` with an `AlmaValidationError` naming the field
  **before any HTTP request** — replacing Alma's unrenderable
  `Invalid field value. Field: [Ljava.lang.Object;@… Value: {1}` dead end.
  Validation is opt-in (default off) because Alma code tables are
  tenant-extensible. The accepted `citation_type` set includes the
  electronic siblings `E_CR`/`E_BK` (live-verified against SANDBOX
  2026-07-22). Even with validation off, a mangled Alma rejection on the
  RS surface gets an appended `[almaapitk hint: ...]` naming the likely
  field and pointing at the builder.

### Fixed

- **MARC editing path: repeatable-field data loss** (issue #184).
  `update_marc_field` used to replace the first occurrence of the target tag
  and silently DROP every other occurrence (three 650s in, one 650 out). It
  now only touches the occurrence(s) selected by the new `mode` parameter
  (`replace_first` — the default — `replace_all`, or `append`) and preserves
  the rest.
- **MARC editing path: repeated subfield codes** (issue #185).
  `update_marc_field` accepts an ordered list of `[code, value]` pairs, so
  fields like `650 $a Science $x History $x 20th century` are expressible;
  the legacy dict shape (which cannot hold a repeated code) still works.
- **MARC editing path: double-escaping** (issue #186). Field values are
  XML-escaped exactly once; `Law & order` no longer lands in Alma as
  `Law &amp; order`.
- **`get_marc_subfield`: failures no longer hidden** (issue #190). A new
  `strict=` flag distinguishes "subfield absent" (`[]`) from "fetch/parse
  failed" (raises under `strict=True`); control-field (00X) tags are rejected
  with a clear message instead of a misleading `[]`.
- **`delete_record(override_attached_items=True)` no longer always 400s**
  (issue #193). The override now sends `override=true` (boolean, per the
  Alma bibs swagger) instead of the invalid `override=attached_items`.
- **Alma error `40166411` no longer misclassified off the acq surface**
  (issue #209). Five domain swaggers publish the code as the generic
  "Param value is invalid"; the PO-line meaning is the acq-observed
  exception. `AlmaInvalidPolModeError` is now raised only for acq URLs (or
  when no URL is available); bibs/conf/partners/users surfaces get the base
  `AlmaAPIError`. (Behavior change for callers matching the exception class
  on non-acq calls — see *Changed*.)
- **`poetry.lock` regenerated for the `pymarc` extra** (#202) — unbreaks the
  release workflow's locked install. Internal packaging fix, no runtime
  change.

### Changed

- **`almaapitk.testing.build_smoke_client` now enforces R-H2 in the Infra.**
  Building a *writable* PRODUCTION smoke client
  (`environment="PRODUCTION", readonly=False`) now raises `ValueError` at
  construction instead of silently returning an unguarded client — "PRODUCTION
  is read-only, always" is no longer left to the caller to remember.
  Read-only PRODUCTION smokes and writable SANDBOX smokes are unchanged.
  Surfaced by the first mutating consumer (RS-lending), whose L3 smoke is the
  first to pass `readonly=False`.
- **`build_alma_bib_xml` enforces MARC content designation** (issue #187,
  behavior change). Input the old builder silently accepted is now rejected:
  tags must be exactly 3 digits; control-vs-data is decided by the TAG
  (00X = control with `data`; 010–999 = data with `subfields` — a data-range
  tag carrying `data` raises instead of emitting a bogus `<controlfield>`);
  subfield codes must be a single lowercase letter or digit; indicators must
  be blank / digit / lowercase letter (fill character `|` rejected). Callers
  feeding sloppy specs will start seeing validation errors after this bump.
- **`DEFAULT_LEADER` byte 18 changed `u` → `i`** (issue #188, behavior
  change): records created without an explicit leader now declare RDA/ISBD
  punctuation conventions instead of "unknown". 24-char length and Ldr/09=a
  (Unicode) kept.
- **`create_record_from_fields` / `create_record_from_pymarc` pre-flight a
  245 check** (issue #189): they default `require_245=True` (a title check
  before the network round-trip); the pure `build_alma_bib_xml` defaults
  `False` and delegates completeness to Alma.
- **Exception class on non-acq `40166411` errors** (issue #209, behavior
  change — see *Fixed*): code that caught `AlmaInvalidPolModeError` for
  bibs/conf/partners/users calls must catch `AlmaAPIError` instead.

## [0.4.6] — 2026-06-01

### Added

- **`AlmaAPIClient(api_key=...)` constructor injection** (issue #143). The
  client now accepts an optional keyword-only `api_key`, mirroring the
  `OpenAI(api_key=...)` / `Anthropic(api_key=...)` pattern. An explicit key
  is used verbatim and takes precedence; when omitted the client falls back
  to the existing environment variables (`ALMA_SB_API_KEY` /
  `ALMA_PROD_API_KEY`), so all existing callers are unchanged. Enables
  injecting keys from a secrets manager, keyring, or CLI argument, and
  running two clients with different keys in one process.
- **`CredentialError`** exception, exported from the public package (issue
  #143). Raised when no API key can be resolved from either the `api_key`
  argument or the environment-variable fallback, with a message naming both
  options. Subclasses `AlmaValidationError` (and therefore `ValueError`), so
  code that previously caught the bare `ValueError` on a missing key keeps
  working.

### Changed

- **Logging defaults are now safe and quiet** (issue #142, problems #2/#3):
  - All domains default to `INFO`. Previously `acquisitions` and
    `api_client` defaulted to `DEBUG`, so a bare `get_logger()` call dumped
    request/response detail. Verbosity is now opt-in.
  - File output is **off by default** — the toolkit no longer creates a
    `logs/api_requests/<date>/<domain>.log` file under the consumer's
    working directory unprompted. Enable it with `output.file = true`.
  - The level gate moved to the shared `almapi` parent logger, so the whole
    toolkit can be quieted (or opened up) with a single call —
    `logging.getLogger("almapi").setLevel(logging.WARNING)` — instead of
    reconfiguring each `almapi.<domain>` logger by name. This resolves the
    logger-namespace fragmentation noted in 0.4.5 and completes issue #142.
- **HTTP retry policy no longer retries `POST`** (issue #166). The urllib3
  `Retry` mounted on the session previously listed `POST` alongside the
  429/5xx status forcelist. POST is non-idempotent, so an automatic retry
  after a 5xx that may already have committed a create could produce a
  duplicate (e.g. a duplicate invoice). POST is now excluded, matching
  urllib3's own default; the idempotent verbs (GET/PUT/DELETE) are still
  retried. **Behaviour change:** a `POST` that hits a transient 429/5xx now
  surfaces that error to the caller instead of being silently retried.
- **`Users.get_user` validates the `expand` parameter client-side** (issue
  #144). Unknown values previously forwarded to Alma and failed with an
  opaque HTTP 400 (`alma_code 401666`) only after the round-trip. Invalid
  values now raise `AlmaValidationError` immediately, listing the allowed
  options (`loans`, `requests`, `fees`; comma-separated; default `none`).

### Fixed

- **`Admin` set-member operations no longer crash on real responses** (issue
  #164). Alma serialises `number_of_members.value` as a string; the code fed
  it straight to `range()` and integer arithmetic, raising `TypeError` on
  every non-empty set (and the empty-set guard `"0" == 0` also failed). The
  count is now coerced to `int` at the extraction points, so pagination, the
  empty-set guard, and the metadata math all work.
- **`Users.list_user_deposits` returns the user's deposits** (issue #162). It
  unwrapped the response under the non-existent key `deposit`; the schema key
  is `user_deposit`, so it silently returned `[]` for users who had deposits.
  It now reads `user_deposit` (with a `deposit` fallback).
- **`Configuration.get_fee_transactions_report` returns transactions** (issue
  #163). It unwrapped under `fee_transaction`, which is not in the `rest_fees`
  schema (the array key is `fee`), so it always returned `[]`. It now reads
  `fee`.
- **Bib create/update send a valid XML `Content-Type`** (issue #167).
  `BibliographicRecords.create_record` / `update_record` passed
  `content_type='xml'`, producing an invalid `Content-Type: xml` header and a
  mismatched `Accept: application/json` over a MARCXML body. They now send
  `application/xml`.
- **`Analytics.fetch_report_rows` accepts a non-int `limit`/`max_rows`**
  (issue #177). A `limit` supplied as a string (e.g. from a JSON config or
  CLI argument) raised a raw `TypeError`; a float was sent to Alma as an
  invalid token. Both are now coerced to `int`, with a clear
  `AlmaValidationError` on non-numeric input.

### Security

- **Personal data (PII) is now redacted from all log output by default**
  (issue #142), at every level, on both the console and file handlers. User
  identifiers (`user_id`, `primary_id`, …) keep only their last three
  characters (`123456789` → `<...>789`), including ids embedded in
  `users/<id>` request URLs; names, emails, addresses and phone numbers are
  blanked entirely. Bibliographic identifiers (`mms_id`) are not personal
  and remain visible. The credential redaction shipped in 0.4.5 is unchanged.
- **Full request/response bodies are no longer logged** unless the new
  `log_bodies` configuration flag is explicitly enabled (issue #142). A
  single user lookup returns the entire patron record, so bodies were the
  largest single PII source.

  R10 regression suites for the above: `tests/unit/regressions/test_issue_142.py`,
  `tests/unit/regressions/test_issue_143.py`.
- **Email addresses no longer leak into log messages** (issue #168).
  `Users.update_user_email` / `bulk_update_emails` interpolated the email into
  the log *message* via f-strings, bypassing the redactor (which only scrubs
  structured fields and the `users/<id>` URL form), so the address — PII under
  R9 — reached the console and JSON file handlers verbatim. These calls now
  log via structured kwargs so the redactor blanks the address, and the
  `Invalid email format` validation errors no longer embed it. The remaining
  `user_id`-only message sites in `users.py` were converted in the same pass.
  R10 regression suite: `tests/unit/regressions/test_issue_168.py`.

### CI

- Added a push-time CI workflow (`.github/workflows/ci.yml`) with two guards
  on every push to `main` and every PR (issues #150, #151): a wheel/sdist
  **contents check** (catches packaging regressions such as the pre-0.3.1
  empty wheel, or stray `tests/`/`docs/`/secrets leaking into a release) and
  a **bandit** scan that fails on any High-severity finding (adoption
  baseline: 0 High). Neither affects the installed package.

## [0.4.5] — 2026-05-18

### Fixed

- **Logging: `TextFormatter` no longer leaks `Authorization` header values
  to stderr** (issue #142, problem #1). The toolkit's `redact_sensitive_data()`
  helper was wired into `JSONFormatter` only — `TextFormatter` (the stderr
  console handler) rendered structured fields straight from
  `record.__dict__`, so every `api_client` DEBUG request line printed
  `headers={'Authorization': 'apikey <real_key>', ...}` in plain text.
  `TextFormatter.format()` now recursively redacts custom fields the same
  way `JSONFormatter` does, using the same default pattern set
  (`apikey`, `api_key`, `password`, `token`, `secret`, `authorization`).
  The module-level default in `redact_sensitive_data()` was also expanded
  to include `'authorization'` so direct callers of the helper get the
  same protection. R10 regression suite:
  `tests/unit/regressions/test_issue_142.py`.

  **Strongly recommended for anyone running the toolkit with DEBUG-level
  logging enabled.** This was the cause of the 2026-05-18 in-session
  leaks documented in the rotation history of the maintainer's keys.

  Note: this is the narrow patch fix for problem #1 from issue #142.
  Problems #2 (CWD `FileHandler` default) and #3 (logger namespace
  fragmentation) remain open and target 0.5.0.

### Rollback

If 0.4.5 misbehaves in your environment, three rollback paths are
available:

1. **PyPI yank** — maintainer-side, via the PyPI web UI's "Yank this
   release" button on the 0.4.5 release page. Pinned consumers continue
   to resolve 0.4.5; new installs see 0.4.4 as the latest.
2. **Explicit downgrade** — `pip install almaapitk==0.4.4` (or
   `poetry add almaapitk@0.4.4`). One command, immediate revert.
3. **Git tag** — `git checkout v0.4.4` returns the source tree to the
   previous release state.

The 0.4.4 → 0.4.5 surface change is intentionally minimal (one method
in `alma_logging/formatters.py` plus a regression test). If a downstream
fault is observed, the rollback to 0.4.4 is safe; the only behavior
change in 0.4.5 is *more redaction*, never less data fidelity for
non-secret fields.

## [0.4.3] — 2026-05-11

### Fixed

- `almaapitk.__version__` now reads dynamically from the installed
  distribution's metadata (`importlib.metadata.version("almaapitk")`)
  instead of a hardcoded string. The hardcoded value had drifted —
  `0.4.2` shipped to PyPI with `__version__ == "0.3.1"` baked into
  `src/almaapitk/__init__.py` because the version-bump step only
  touched `pyproject.toml`. A regression test at `tests/test_version.py`
  now asserts `__version__` matches the installed-metadata version,
  per CLAUDE.md R10 (bug-driven regression tests).

## [0.4.2] — 2026-05-11 [YANKED 2026-05-11]

> **⚠️ Yanked from PyPI on 2026-05-11.** This release shipped with a
> stale `__version__` string: `pip install almaapitk==0.4.2` resolved
> correctly, but `import almaapitk; almaapitk.__version__` returned
> `"0.3.1"` because `src/almaapitk/__init__.py` had a hardcoded version
> constant that drifted from `pyproject.toml`. Fixed in `0.4.3` —
> `__version__` is now resolved dynamically from package metadata, and
> a regression test (`tests/test_version.py`) prevents the bug from
> recurring. Upgrade to `0.4.3`; pinned consumers can keep `0.4.2`
> safely (the API surface is identical to `0.4.3`; only the reported
> `__version__` string differs).

First publish of the 0.4.x series to PyPI. (`0.4.0` and `0.4.1` were
uploaded to TestPyPI during pre-publish verification but never
released to real PyPI; doc-completeness corrections caught during the
TestPyPI gate required two version bumps in succession, mirroring the
`0.3.0` → `0.3.1` path. The final bump to `0.4.2` added `Analytics`
and `Configuration` to the top-level discoverability surfaces —
`README.md`, `docs/index.md`, `docs/getting-started.md` — and noted
that `Configuration` is the active expansion area going into 0.5.x.)
The full 0.4.0 content set is preserved below.

### Added

- `AlmaAPIClient` now uses a persistent `requests.Session` for all HTTP calls
  (issue #3) and routes every verb through a single `_request()` method
  (issue #4), giving every later feature one chokepoint for retry, timeout,
  and rate-limit policy.
- HTTP retry with exponential backoff for transient failures
  (`429`, `500`, `502`, `503`, `504`) (issue #5).
- Configurable per-call timeout (default lowered from 300s to 60s) and
  a region map covering the published Alma endpoints (NA, EU, APAC,
  China) (issues #6, #7).
- Mapped Alma error codes to `AlmaAPIError` subclasses
  (`AlmaAuthenticationError`, `AlmaRateLimitError`, `AlmaServerError`,
  `AlmaResourceNotFoundError`, `AlmaDuplicateInvoiceError`,
  `AlmaInvalidPolModeError`) and surfaced `tracking_id` / `error_code`
  on raised exceptions (issues #9, #10).
- `client.iter_paged(endpoint, ...)` generator that walks paged Alma
  endpoints with on-demand fetching, `max_records` cap, and centralized
  `limit` / `offset` / `total_record_count` bookkeeping (issue #11).
  `Acquisitions.list_invoices` and `Acquisitions.search_invoices` migrated
  as proof points.
- `AlmaAPIClient` is now a context manager (`with AlmaAPIClient(...) as c:`)
  and exposes an explicit `close()` (issue #13).
- `AlmaResponse.data` caches its parsed payload across repeated access
  (issue #16).
- `Configuration` domain foundation skeleton added under
  `almaapitk.domains.configuration` (issue #22). Concrete methods land
  in sibling tickets #24–#35.
- `Admin.Sets` full CRUD + member management (issue #23).
- `Configuration` organizations and locations methods
  (issues #24, #25).
- `Configuration` code-table methods (issues #26, #27).
- `Configuration` letters and grab-bag methods
  (issues #30, #33, #35).
- `Users.list_users` / `search_users` / `get_user_personal_data`
  (PR #117).
- `Users.create_user` / `delete_user` (PR #122).
- `Users` grab-bag methods (issues #39, #44, #45).
- `Users` loans coverage (issue #40).
- `Users` requests coverage (issue #41).

### Changed

- Replaced direct `print()` calls in domain code with the project logger
  (issue #14). All operational events now flow through
  `almaapitk.alma_logging`.
- Tightened `try / except` blocks across the client to catch only the
  exceptions actually raised, not bare `Exception` (issue #16).

### Fixed

- Filtered `taskName` from custom-context log output. Python 3.12 added
  `taskName` as a built-in `LogRecord` attribute, which both formatters
  were leaking into every log line as `(taskName=None)` (issue #2).
- `Configuration.update_letter` now sends an XML body; previously
  silently broken (issue #114).

### Removed

- Dropped 7 unused dependencies, including the transitive
  CVE-2023-36464 source. Runtime dependency surface is now `requests`
  only (issue #83).
- `BibliographicRecords.search_records` removed. `q=` against
  `/bibs` was never functional, so no consumer could have a
  working dependency on it. Not considered a breaking change.
  (Commit `72b0d93`.)

## [0.3.1] — 2026-04-27

First publish of `almaapitk` to PyPI. (0.3.0 was uploaded to TestPyPI
during pre-publish verification but never released; README content
corrections caught during the TestPyPI gate required a version bump
to 0.3.1.)

### Added

- `Analytics` domain class with `get_report_headers()` and
  `fetch_report_rows()`, including built-in pagination. Alma Analytics
  is backed by a single shared database accessible only via PRODUCTION
  credentials; SANDBOX has no analytics endpoint.
- `progress_callback` hook on `Analytics.fetch_report_rows()`, invoked
  after each page so callers can display progress for long-running
  fetches.
- Generous `timeout=300` on every `requests` call in `AlmaAPIClient` to
  prevent indefinite hangs.

### Changed

- Documented `process_users_batch.max_workers` as a no-op pending a
  future concurrency feature, instead of implying parallelism.
- Moved internal `alma_logging` documentation out of the package source
  tree to `docs/alma_logging/` so the published wheel contains zero
  non-Python content.

[Unreleased]: https://github.com/hagaybar/AlmaAPITK/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.9.0
[0.8.0]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.8.0
[0.7.0]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.7.0
[0.6.0]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.6.0
[0.5.1]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.5.1
[0.5.0]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.5.0
[0.4.6]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.4.6
[0.4.5]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.4.5
[0.4.3]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.4.3
[0.4.2]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.4.2
[0.3.1]: https://github.com/hagaybar/AlmaAPITK/releases/tag/v0.3.1
