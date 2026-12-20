# Where this library could loop, retry or pile up unnoticed (2026-12-20)

Audit for issue #232, of `main` at b0ee448. Research only: no code was changed.

Two earlier incidents had the same shape: something failed without changing anything, inside a job
that kept running with nobody watching. This page lists where the library could cause that again.
Findings marked *reproduced* were run against a local fake server or a mocked client; no call was
made to Alma. How often Alma itself behaves this way is not known.

The map of how and where the library runs in production is kept in the owner's private
documentation, by the owner's decision.

## The short version

- **Nothing in the library runs on its own.** It has no scheduler, no state file, no lock and no
  temporary files. Every loop below runs only while a caller's job runs.
- **By default, retries of a single call are bounded.** At most 4 attempts of 60 seconds each, and
  at most 120 seconds for each wait Alma asks for. The default policy does not resend a POST after
  a timeout or an error status. It does when the connection was never made, which is harmless, and
  when the secure connection breaks while the answer is coming back, which is not (finding 9). A caller who passes their own `retry=` object replaces all of
  these limits (see the notes below).
- **Redirects are separate from retries.** The client follows up to 30 redirects per call, and each
  hop gets its own set of attempts. On a 307 or 308 answer, a POST is sent again with its body (see the
  notes below).
- **The weak spots are the loops around those calls.** Three trust the server to say when to stop,
  and the batch methods carry on when nothing can succeed any more.
- **The worst case is a report that breaks off midway and passes as complete** (finding 1).

## Findings worth fixing

| # | Where | Trigger | Consequence | How fast it grows | Risk | Follow-up |
|---|---|---|---|---|---|---|
| 1 | `Analytics.fetch_report_rows` | A later page arrives without report content, or says "not finished" without a token to continue | Part of the report is returned as if complete. A job that removes what is missing from the report would remove the wrong things. *Reproduced.* | Once per run | High | #313 |
| 2 | `Analytics.fetch_report_rows` | Alma keeps sending the same page with rows | Endless fetch: the #229 guard counts only empty pages, and there is no page cap by default. *Reproduced.* | One request per round trip, around the clock; up to 1,000 more rows in memory each time | Medium: severe, but not seen in practice | #314 |
| 3 | `AlmaAPIClient.iter_paged`, also used by the borrowing-request lookup (`reconcile=True`) | The endpoint ignores `offset` | No total reported: endless walk. Total reported: it ends, but hands out duplicates, so a caller may repeat its writes. *Reproduced.* | As finding 2 | Medium | #315 |
| 4 | `AlmaAPIClient.iter_paged` | Page size above the endpoint's cap, an empty page midway, or a mistyped record key | Records are skipped and nothing is logged. *Reproduced:* 200 of 1,000 returned | Every run | Medium | #316 |
| 5 | `Users.process_users_batch`, `Users.bulk_update_emails`, `Admin.list_sets(include_member_counts=True)` | Rejected key, used-up quota, or Alma not answering | Every remaining item is still tried. *Reproduced:* 40 users made 160 requests on a 429 or 503 | Up to 4 requests and about 4 minutes per item: about 3 days for 1,000 people | Medium | #317 |
| 6 | Retries under every call | Alma answers 429 or 5xx, or times out | The library's own log never mentions a retry, and the pace limit counts 4 requests as 1. *Reproduced.* urllib3 does log them, under its own logger names: timeouts and broken connections at WARNING, retried statuses (429, 5xx) only at DEBUG | Up to 4 times the expected requests | Medium | #318 |
| 7 | `Acquisitions.create_invoice_with_lines(check_duplicates=True)` | An order line is already invoiced | The invoice is created before the check, so each refusal leaves an empty invoice, and the error does not name it. *Reproduced.* | One invoice per attempt | Medium | #319 |
| 8 | `Acquisitions.check_pol_invoiced` | The order line is past line 100 of its invoice | The answer is "not invoiced", so it may be invoiced twice. *Reproduced.* | Per long invoice | Medium | #320 |
| 9 | Retries under every POST | The secure (TLS) connection breaks while the answer is coming back | urllib3 2.5.0 retries this kind of error without checking the method, so a create that Alma already handled is sent again. *Reproduced:* one `post()` call was received 4 times | Up to 4 copies per call | Medium: duplicate writes, but a rare failure | #323 |

Each follow-up issue carries a test that fails today. Two related problems were already filed:
the duplicate check answers "not invoiced" when the search itself fails (#245), and set members are
trusted even when Alma's list does not match the set's count (#250).

## Noted, no follow-up

All low risk in normal use.

- **Dated log folders are never cleaned.** File logging creates one folder per day, with up to
  110 MB per area, and nothing deletes old ones. It is off by default and the client offers no
  setting for it, so this needs attention only if it is ever switched on.
- **A process that runs for days** keeps writing to the first day's log file. Same condition.
- **The timeout limits silence, not the total time.** A server that sends a few bytes every minute
  could hold one call open indefinitely.
- **A redirected write can happen twice.** On a 307 or 308, the `requests` library repeats the POST,
  PUT or DELETE at the new address, with the same body. If the first address had already acted on
  it, the write is repeated. *Reproduced:* one `post()` call sent the same body twice. Low because
  a server normally redirects instead of acting, and Alma is not known to redirect these calls.
- **A caller's own `retry=` object has no safety net.** The client uses it exactly as given, so none
  of the default limits apply:
  - *Count and repeated writes.* `Retry(total=None, allowed_methods=None, status_forcelist=[503])`
    retries forever, POST included. If Alma acted on the request before answering 503, every retry
    can create another record. *Reproduced:* one `post()` call sent the same request 501 times, and
    stopped only because the fake server then answered 200.
  - *Waits.* The 120-second cap is gone. With the locked urllib3 (2.5.0) there is no cap at all: the
    call sleeps for as long as `Retry-After` says. Newer urllib3 releases have a cap of their own.

  The consequence is severe, but it takes a deliberate, unusual setting. Anyone passing `retry=`
  should set `total` and leave POST out of `allowed_methods`.
- **A retried DELETE** can report "not found" although the first attempt worked.
- **`reconcile=True` without a fixed marker** cannot recognise a request made by an earlier run.
  The docstring says so; scheduled jobs should pass `reconcile_marker`.
- **`test_connection()` returns `False` instead of raising.** A caller that ignores the answer
  carries on with a bad key.
- **`process_users_batch` keeps each full patron record in memory** until the batch ends.
- **PubMed and Crossref lookups** have a 30-second timeout and no retry or pacing. A large batch
  could be refused by PubMed.
- **`get_items` and `get_representations`** return Alma's first page (10 records by default). The
  total is in the response, but nothing warns about the rest.

## The questions, answered

- **Failure without state change.** The library keeps no state, so it never retries across runs.
  That is the caller's job. Within a run, see finding 5.
- **Unbounded loops and retries.**
  - Single calls: by default, retries are bounded by count and by time per attempt; redirects by
    count (30). With a caller's own `retry=` object, neither the count nor the waits are guaranteed
    to be bounded.
  - `fetch_report_rows`: the caller can cancel it (`should_stop`); progress is checked only for
    empty pages (findings 1 and 2).
  - `iter_paged`: bounded by `max_records` if the caller sets it; no progress check (findings 3
    and 4). A caller can stop between records.
  - `get_set_members`: bounded by the set's own count (#250).
  - The lookup after an unclear borrowing request (`reconcile=True`): at most 3 tries, 10 seconds
    apart, but each try walks the patron's requests with `iter_paged` and no `max_records`. So
    finding 3 applies: if full pages repeat and no total is reported, the first try never ends and
    the limit of 3 is never reached. *Reproduced* through `find_user_rs_request_by_marker`, which
    uses the same walk. Fixing #315 fixes this too.
  - The pace limit: one wait of at most 60 seconds before a call.
- **Unbounded growth.** Memory in findings 2 and 3; log folders as noted above.
- **Overlap and locks.** No locks, so none can go stale. Two processes do not see each other, and
  the pace limit is per client, so together they can exceed the institution's limit.
- **Validation that comes too late.** Finding 7. Report limits, page sizes and user IDs are checked
  before the first call.
- **Repeated side effects.** By default a POST is not resent after a timeout or an error status, but
  it is after a broken secure connection (finding 9) and on a 307 or 308 redirect. A caller's own
  `retry=` object can resend it without end (see the notes above). Other risks are in findings 3, 7
  and 8. PUT is retried, and sends the same full record again.
- **Swallowed errors.** Findings 1, 4, 5 and 6, and #245.
- **Upstream and downstream effects.** The shared daily quota is the main one (findings 2, 3, 5
  and 6), then wrong writes from partial or repeated lists (findings 1, 3 and 8).
- **Failure visibility.** Findings 1 and 4 leave no trace today. Findings 6 and 9 show up
  only in urllib3's own log, not in the library's. Findings 2 and 3 show up only as
  a job that never ends. Finding 5 logs an error per item.

## What was checked

All of `client/`, `domains/analytics.py` and `alma_logging/`; in the other areas, every loop, wait,
paged call and swallowed error. The Alma Lab app was only skimmed: a person is always in front of it.
