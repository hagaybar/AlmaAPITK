# Open tasks

Last updated: 2026-12-29 (only the lines on faults #349 to #368)

## PRs
- (none open in AlmaAPITK)

## Work in progress
- (none)

## Issues
- #250 (set members: guard when member list disagrees with set count) — triage, then fix
- #245 (check_pol_invoiced says not-invoiced when the search fails) — next: R10 fix, raise on search failure as the docstring says
- #243 (create_lending_request needs title even with mms_id) — R10 fix with #242, can do alone; ship as 0.7.1 (RS consumer uses this method)
- #242 (create_lending_request wraps mms_id/requested_media wrongly) — R10 fix, can do alone
- #248 (docs follow-up: examples, py.typed, contributor notes, Lab guide) — can do alone
- #230 (Alma Lab) — phase 2 design: owner decides hypothesis-first vs. annotate-after
- #313 to #320 and #323 (traps found by the loop and retry audit, #232) — start with #313 (partial report passes as complete); list in `docs/reviews/2026-12-20-loop-retry-growth-audit.md`
- #349 (the duplicate-invoice check can say "not invoiced" after reading only part of an invoice) — first of these nine: an order line could be invoiced twice
- #364, #367, #368 (async client: writes lost, or sent again with an empty body) — next
- #360, #361, #362 (async client: silent resend with aiohttp 3.10, timeouts, raw connection errors) — after them
- #353, #354 (Analytics: a finished report, or one whose rows really repeat, stops with an error) — after them
- Backlog: api-coverage and enhancement issues — see labels; no action now

## Other
- TAU-Alma-letters (7th consumer) has almaapitk 0.7.0 on `dev` only — reaches main/prod with its own release
- Owner: install updated Alma skills in WSL (claude-toolkit `./install-skills.sh`)
- "Loopholes with upstream consequences" issues filed 2026-11-10 in 13 repos — untouched
- Possible issue: `approve_invoice` is a misleading name for `op=process_invoice` — file?
- **Small known faults: keep these lines when updating this file, although their issues are closed.** Real but
  small or unlikely; the closed issues hold the details. Before changing one of these files, read its lines here,
  fix what fits the change, and delete a line only once it is fixed. Reopen the issue if it happens in real use.
  - `src/almaapitk/client/AlmaAPIClient.py`: #351 (walking a paged list fails when two neighbouring pages hold equal records) — fix with the next change there
  - `src/almaapitk/client/AlmaAPIClient.py`: #352 (a list raises when the endpoint ignores the offset and over-reports its total) — fix with the next change there
  - `src/almaapitk/domains/analytics.py`: #356, #357 (a stuck report that alternates between pages, or with an empty page, runs for ever) — fix with the next change there
  - `src/almaapitk/domains/resource_sharing.py`: #358 (a partner with a profile type the toolkit doesn't list can't be created or updated) — fix with the next change there
  - `src/almaapitk/domains/resource_sharing.py`: #359 (editing a RAPID or BLDSS partner may fail on the password field) — first check in the SANDBOX
  - `src/almaapitk/aio.py`: #363 (a read that times out is not retried) — fix with the next change there
  - `src/almaapitk/aio.py`: #365 (one client reused across several `asyncio.run()` batches fails) — fix with the next change there
