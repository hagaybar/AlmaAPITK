# CLAUDE.md

Guidance for Claude Code in this repository. Keep this file short: it holds rules and
pointers, not reference material. Reference lives in `docs/`.

## What this repo is

`almaapitk`, a Python toolkit for the Ex Libris Alma ILS REST API, published on PyPI.
It is a **core library only**. Workflows that use it live in their own repos (the
production consumers): `Fetch_Alma_Analytics_Reports`, `Alma-RS-lending-request-automation`,
`Update_Alma_Digital_Collections`, `Alma-Digital-Upload`, `Alma-update-expired-users-emails`,
`Alma-Acquisitions-Automation`, `TAU-Alma-letters`.
Keep them on the current release. A release here ends by opening a "Bump almaapitk to <version>"
issue in each consumer (tracking: #211). The bump itself is done **one repo at a time, from that
repo**, following its binding `docs/almaapitk-bump-protocol.md` (audit → pin → L2/L3 → PR →
DevSandbox → `prod` by the user). Never bump consumers from this repo or as a batch.

## Rules

- **R7 (deny-paths):** `.github/**` and `secrets/**` are blocked by deny rules in
  `.claude/settings.json`. Changes there need the owner.
- **R8:** never run SANDBOX tooling with `ALMA_PROD_API_KEY` set. `scripts/regression_smoke.py`
  refuses to run if it is set; tell the operator to `unset ALMA_PROD_API_KEY` and retry.
- **R9 (public repo, no real identifiers):** never put real user IDs, MMS IDs, vendor codes,
  POL IDs, institution codes or emails in committed files, commit messages, PR or issue
  text, docs, or `example` fields. Use placeholders (`<user_primary_id>`, `tau000000`).
  Operator-supplied IDs may be used for a run but are redacted in anything written or pushed.
  `tests/sandbox/*/test-data.json` is gitignored for this reason.
- **R10 (bug-driven regression tests):** for every real bug, first write a failing test in
  `tests/unit/regressions/test_issue_<N>.py` (or `test_bug_found_at_<YYYY-MM-DD>.py` if there
  is no issue), confirm it fails, fix, confirm it passes, and commit test and fix together.
  A SANDBOX smoke does not count as the R10 test.

## How work is done

Work issues directly from GitHub (the chunk pipeline was retired in 2026-10; it is archived
in `docs/archive/chunk-pipeline/`). The loop:

1. One issue, or a small group of related issues (grouped by GitHub milestone), per branch.
   Before changing code, read the lines about that file in `docs/OPEN-TASKS.md` (`grep -n '<file name>'`). Fix
   what your change touches anyway, and delete the line; if your lane doesn't include `docs/`, name the line in the PR.
2. Bugs: R10 test first. Features: tests alongside the code.
3. Before the PR, run `make check` (smoke_import + the CI/release test set).
4. PR → CI green → the agent merges it and tells the owner; no review and no asking (owner, 2026-12-29). Merge with
   `gh pr merge <n> -R hagaybar/AlmaAPITK --squash --match-head-commit <full sha>`. A change to `CLAUDE.md`, `AGENTS.md`, `.claude/` or `.github/`
   still needs a review and the owner. So does a release: never push a `v*` tag without the owner's word.
5. If a change alters API request/response shapes, run the live SANDBOX smokes before the next
   release: `poetry run python -m scripts.regression_smoke` (needs `ALMA_SB_API_KEY` and local
   fixtures; this is not a release gate).

Releases follow `docs/RELEASE_CHECKLIST.md`; a `v*` tag triggers `.github/workflows/release.yml`.

Deployment and operations notes for the production host (where consumers run, the
report-file exception to the personal-data mask) are kept in the owner's private
documentation; the user-level instructions say where.

## Lanes (the owner's agent board)

Work can start from the owner's agent board, one agent per card and one issue per card. A card's
**lane** is the part of the repo its agent may change; two cards never run in clashing lanes.
- `src/`: the library (`src/`) and its tests (`tests/`), plus the card's own entry in
  `CHANGELOG.md` (every code PR adds one). `docs/`: `docs/` and the nav in `mkdocs.yml`.
  `scripts/`: `scripts/` and the tests that cover a script (e.g. `tests/unit/test_fetch_domain_codes.py`).
  `*`: the whole repo (`.github/`, `config/`, `pyproject.toml`, `poetry.lock`, `Makefile`,
  `README.md`, `CLAUDE.md`, other root files); it clashes with every lane. `.github/**` still
  needs the owner (R7).
- Every issue names its lane in its **Lane:** line (see Issue format). Pick the narrowest lane that holds every file the issue changes (not files it only
  reads). A change that touches two lanes is `*`; split work to fit a lane where that is natural.
  A new public symbol usually also touches `docs/API_CONTRACT.md` or `README.md`, so it is `*`.
- On a card, change only files in its lane. If the work needs a file outside it, stop and ask the
  owner in one or two sentences; don't widen the lane yourself.

## Auto-build (the owner's agent board)

An issue can start on the board without the owner picking it, and its PR merges once CI is green (see "How work is done").
A merge to `main` releases nothing; it does republish the documentation site when the docs or `src/` changed, which is
fine without asking. A release needs a `v*` tag, and consumers move only when the owner bumps them.
- Add `auto-build: safe` only when all hold: risk low; one lane named, not `*`; no decision or task
  for the owner; no Alma call, not even Sandbox (so no coverage issue that asks for a SANDBOX
  integration test); no release, tag or version bump; no change to an existing public name,
  signature or documented behaviour (adding a method is fine); doable in any order: no open
  "Blocked by" or hard prerequisite, and no open issue waits on it. When in doubt, leave it off.
- Never add `auto-build: approved`: only the owner sets it, on the board.
- An issue that changes after it was marked (a new question, a wider lane, a higher risk) loses
  `auto-build: safe`: remove it and say why in a comment.

## Issue format (every new issue)

Write every new issue work-ready, parts in this order: **title** (the outcome, not the
technique); **Why** (one or two plain sentences on what changes for users); **Done when** (a
checklist a test or a person can verify); **Lane** (above); **Risk** (`Risk: low|medium|high`
plus one reason; low only if it touches no production, no build/dependency/deploy file, no rule
book (`CLAUDE.md`, `AGENTS.md`, `.claude/`, `.github/`, pre-commit), fits one PR of under ~400
lines and 20 files, and is easy to undo); **Order** (`Blocked by #N`, `Blocks #N` or
`Any order`; those words nowhere else); **Decide first** (owner choices as options A, B… with a
recommendation, or empty); **Out of scope** (always including test answer keys: expected-output
and fixture files). Domain detail (endpoints, methods, files) goes below these parts. Too big
for one PR: split it, and the parent becomes an umbrella checklist that is never built. Once
work starts the text is frozen; changes go in comments. One issue, one PR.

## Backlog

- Architecture: `is:open is:issue label:enhancement -label:api-coverage`
- API coverage: `is:open is:issue label:api-coverage` (use `priority:*` labels to narrow)
- Bugs: `is:open is:issue label:bug`

Coverage issues add a standard detail section under the format above (Domain, Priority, Effort,
endpoints, methods to add, files to touch). Check the backlog before proposing a new improvement;
it is probably already filed. Design rationale:
`docs/superpowers/specs/2026-04-30-coverage-expansion-design.md`.

## Alma swagger snapshot

`docs/alma-swagger/` holds a committed copy of Ex Libris' OpenAPI per domain (retrieved
2026-05-29; `task-lists` has none). Treat it as the source of truth for endpoints, verbs,
params, body shapes and error codes. How to refresh it and the domain/file aliases are in
`docs/alma-swagger/README.md`. Gotcha: numeric fields inside `{value, link}` objects are
typed `string` (e.g. `number_of_members.value`), so coerce with `int()`.

## Architecture

```python
from almaapitk import AlmaAPIClient, Acquisitions, ResourceSharing
```

- `src/almaapitk/client/`: `AlmaAPIClient` (persistent session, retry/backoff, timeouts,
  `iter_paged`), `AlmaResponse`, and the error hierarchy (`AlmaAPIError`,
  `AlmaValidationError`, `AlmaRateLimitError`, `AlmaAuthenticationError`, …).
- `src/almaapitk/domains/`: `Acquisitions`, `Admin`, `Analytics`, `BibliographicRecords`,
  `Configuration`, `ResourceSharing`, `Users`, plus `Electronic` (import from
  `almaapitk.domains.electronic`; not exported at top level).
- `src/almaapitk/utils/`: `TSVGenerator`, citation metadata. Body builders live with their
  domain (`build_alma_bib_xml` in `bibs.py`, `build_user_rs_request` in `users.py`).
- `src/almaapitk/testing/`: smoke-test harness and pytest plugin (`almaapitk[smoke]`).
- The public surface is defined in `docs/API_CONTRACT.md` and guarded by
  `tests/test_public_api_contract.py`.

Patterns: domain classes take a client instance and log via `get_logger`; every call goes
through `AlmaAPIClient`; walk paged endpoints with `client.iter_paged(path, params=...,
record_key=..., max_records=...)` (a generator, so stop early when you can). Method names
are `get_*` / `create_*` / `update_*` / `delete_*`.

## Coding standards

- PEP 8, type hints and docstrings on public methods; functions focused (~50 lines max).
- Domain-flavoured names (`bib_mms_id`, `user_primary_id`).
- Logging through `almaapitk.alma_logging.get_logger`, never `print`. Log method entry with
  key IDs, successes with result IDs, and errors with code, message and tracking ID. Never
  log keys or full personal-data payloads. Details: `docs/logging.md`.
- No hardcoded keys; configuration comes from env vars. Scripts default to dry-run.
- Test in SANDBOX (`ALMA_SB_API_KEY`) before PRODUCTION (`ALMA_PROD_API_KEY`).

## Commands

```bash
poetry install
make check                                                                # smoke_import + CI/release test set
poetry run python scripts/smoke_import.py                                 # public API imports
poetry run pytest tests/unit tests/logging tests/integration tests/meta -q   # release test set
poetry run pytest tests/unit/regressions/ -q                              # R10 suite
make smoke / make smoke-live                                              # workflow smokes
```

## Skills and git

Alma knowledge lives in domain skills (installed at user level, `~/dotfiles/claude/skills/`):
- `alma-api-expert`: the shared core and router: authentication, general errors, paging and
  queries, sets, code tables, cross-domain quirks; it points to the right domain skill.
- Domains: `alma-acquisitions-specialist` (POs, POLs, invoices, funds), `alma-resource-sharing`
  (lending and borrowing), `alma-digital` (representations, S3 uploads), `alma-users` (patrons,
  loans, requests), `alma-bibs-inventory` (bibs, holdings, items), `alma-letters` (notification
  letters). Domain claims carry evaluation records (`references/evaluation.md` in each skill);
  `alma-api-knowledge-evaluator` checks them.

Git: commit granularly with descriptive messages and push after committing; never push to `prod`.
`AGENTS.md` is the reviewer's brief (Codex reviews, report only).
