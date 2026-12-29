# Search-visibility baseline, December 2026

The "before" picture for the discoverability work (#339, child #340). Re-run the same queries,
with the same method, after the Phase 1–3 changes have been live and indexed for 6–8 weeks.

## Method

- **Date:** 2026-12-21 (first engine); 2026-12-22 (second engine, below).
- **Tool:** the web search tool of a Claude Code session (US results). The engine behind it is not
  disclosed, so this is one engine, one day, one location.
- **Reading a result:** rank = position of the first AlmaAPITK page (PyPI, GitHub or the docs site)
  in the returned link list; "not found" = absent from the list (10–20 links per query).
- **Not measured here:** whether an AI agent would discover, choose or correctly use AlmaAPITK.
  That is the benchmark (#339, §15), a separate baseline.

## Earlier observation (for context, different environment)

An exploratory run earlier in December 2026, in another environment, reported: "Ex Libris Alma API
Python client github" outside the top 10; "site:pypi.org Ex Libris Alma API python" outside the
top 10; "python script Alma API retrieve holdings by MMS ID" 3rd; "python Alma API create resource
sharing borrowing request" 8th; "Alma analytics API python pagination resumption token" outside the
top 10; "python ex libris alma api update MARC pymarc" outside the top 10; "almaapitk" 1st. Several
of these differ sharply from the results below, which is the main lesson: a single snapshot is noisy.

## Results

| # | Query | AlmaAPITK | What ranked instead / notes |
|---|---|---|---|
| 1 | Ex Libris Alma API Python client github | 1 (PyPI) | Then jhu alma-api, almonaut, almapy, almapipy, python-alma-sdk |
| 2 | site:pypi.org Ex Libris Alma API python | 1 (PyPI) | almapy, almapipy, almonaut, almar, almapiwrapper |
| 3 | python script Alma API retrieve holdings by MMS ID | not found | Ex Libris Ideas, library wikis, a 2015 blog; no Python library |
| 4 | python Alma API create resource sharing borrowing request | not found | Only Ex Libris staff documentation |
| 5 | Alma analytics API python pagination resumption token | not found | No Alma-specific Python answer at all (an open niche) |
| 6 | python ex libris alma api update MARC pymarc | 5 (PyPI) | almar, a Code4Lib article, almapy |
| 7 | almaapitk | not found | Results about Almaty; the exact name is not matched |
| 8 | python Alma API get item by barcode | not found | Library wikis, a Ruby gem, almapi-wrapper docs (missing feature: the library has no barcode lookup, #346) |
| 9 | Alma API python sets add members itemized set | not found | almapi-wrapper docs, library guides |
| 10 | python Alma users API update email bulk | not found | Alma UI documentation, other vendors |
| 11 | Alma API python library rate limit 429 retry | 9 (PyPI) | almapy 1st, whose page describes rate limiting and retries; the AlmaAPITK snippet showed no retry or 429 logic, although the library has both |

## What it suggests (to test, not conclusions)

- Generic "Alma Python client" queries already find the PyPI page. Task queries (holdings, sets,
  borrowing requests, Analytics paging) find no AlmaAPITK page, although the library does exactly
  that task. This supports task-shaped recipe pages (#339, W1).
- The barcode query (8) also finds no AlmaAPITK page, but for another reason: the library has no
  item-by-barcode lookup yet (#346). A page cannot fix that, and a better rank after the feature
  ships is not a result of the documentation work.
- The README already mentions these topics (at v0.9.0: "Analytics reports with pagination
  (ResumptionToken)", "A GET is retried on 429 and server errors"), but the search snippet for the
  rate-limit query did not show them. So missing words do not explain the poor results for those
  queries. The README task table (#339, W2) is a test of whether naming the tasks near the top
  helps, not of adding words that were absent.
- The exact name was not matched by this engine, so even someone told the name may not find it by
  search; PyPI and GitHub metadata (#339, W3) matter for name lookups too.

## Second engine: DuckDuckGo (2026-12-22)

Few people search on DuckDuckGo directly; it is used here because its web results come mostly
from Bing, so it stands in for Bing. The first engine stands in for the search an AI tool runs.
Google, which most people use, does not allow automated queries and is not measured here; its own
Search Console report (owner set-up, see #339) is the way to see real Google searches.

Same queries, `html.duckduckgo.com` (US, no login), first 10 results, one day after the Phase 1
docs changes went live. The ranked pages are mostly older reference pages, so this still counts as
"before"; whether the engine has re-read the changed pages is unknown.

| # | Query | AlmaAPITK | Ranked above or around it |
|---|---|---|---|
| 1 | Ex Libris Alma API Python client github | 3 (docs home) | WRLC alma-api-client, almapipy; almapy docs 4th |
| 2 | site:pypi.org Ex Libris Alma API python | 3 (PyPI) | almapipy, almapy; almonaut 4th |
| 3 | python script Alma API retrieve holdings by MMS ID | 5 (PyPI) | almapy docs (bibs page) 1st |
| 4 | python Alma API create resource sharing borrowing request | 4 (reference: resource sharing) | Ex Libris staff documentation |
| 5 | Alma analytics API python pagination resumption token | 3 (reference: analytics) | almapy docs (analytics page) 1st |
| 6 | python ex libris alma api update MARC pymarc | not found | NLM discovery tool, almapipy, almapy |
| 7 | almaapitk | 1 (all 10 results are AlmaAPITK pages) | none |
| 8 | python Alma API get item by barcode | not found | Ex Libris docs, AlmaBarcode add-ons (the library has no barcode lookup: #346) |
| 9 | Alma API python sets add members itemized set | 2 (reference: sets) | Ex Libris staff documentation |
| 10 | python Alma users API update email bulk | not found | Ex Libris staff documentation |
| 11 | Alma API python library rate limit 429 retry | not found | generic rate-limit articles |

**What the two engines together suggest.** The engines disagree sharply: here an
AlmaAPITK page ranks for 6 of the 10 task and library queries (4 docs-site pages: 1, 4, 5 and 9;
2 PyPI pages: 2 and 3) and the exact name (query 7) ranks first, while the first engine found no AlmaAPITK page for
most task queries and did not match the name at all. The earlier exploratory run (holdings 3rd,
borrowing request 8th) looks closer to this engine. Results depend heavily on the engine, so the
Phase 5 re-run must use both, with the same queries.

The most frequent neighbour is almapy (Bodleian Libraries, async-only, actively released), whose
docs pages rank first for the holdings and Analytics queries. Neither library has task-oriented
pages; that is still the open ground.

## Query list (fixed; reuse word for word)

1. Ex Libris Alma API Python client github
2. site:pypi.org Ex Libris Alma API python
3. python script Alma API retrieve holdings by MMS ID
4. python Alma API create resource sharing borrowing request
5. Alma analytics API python pagination resumption token
6. python ex libris alma api update MARC pymarc
7. almaapitk
8. python Alma API get item by barcode
9. Alma API python sets add members itemized set
10. python Alma users API update email bulk
11. Alma API python library rate limit 429 retry

## Real search data (from 2026-12-22)

Google Search Console (property `https://hagaybar.github.io/AlmaAPITK/`, verified by the file
`docs/site/google366c4567f637506d.html`; keep that file, or verification is lost) and Bing
Webmaster Tools (imported from Search Console) report the searches that showed docs pages and the
clicks. Owner sign-in. Read them monthly and at the Phase 5 re-run (#339, #371).
