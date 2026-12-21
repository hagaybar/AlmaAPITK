---
description: "How to change AlmaAPITK itself: branches, tests, the rules for issues and pull requests."
---

# Contributing

Short notes for anyone changing AlmaAPITK itself. The repository's
[`CLAUDE.md`](https://github.com/hagaybar/AlmaAPITK/blob/main/CLAUDE.md) is the
source of truth for how work is done and for the rules; this page is a plain
summary of it. If the two ever disagree, `CLAUDE.md` wins.

## Why there are two configuration classes: `Admin` and `Configuration`

Alma keeps sets, libraries, locations, code tables and other institution-level
settings under one area of its API (`/almaws/v1/conf/...`). This library
splits that area between two classes:

- **`Admin`** came first. It holds the **set** methods: reading set
  information and members (`get_set_info`, `get_set_members`, `list_sets`, …)
  and changing sets (`create_set`, `update_set`, `delete_set`,
  `add_members_to_set`, `remove_members_from_set`).
- **`Configuration`** came later and wraps much of the rest of that area,
  for example libraries and their circulation desks and locations
  (`/conf/libraries`), departments, code and mapping tables, import and
  deposit profiles, letters, printers, workflows (`/conf/workflows`) and
  general configuration (`/conf/general`). It does not cover every
  configuration endpoint; Alma's job endpoints (`/conf/jobs`), for one,
  have no method yet.

The split is historical, not a design choice, and it makes script writers guess
which class holds what. The plan is to give sets one home in `Configuration`,
in stages, without breaking running scripts
([#111](https://github.com/hagaybar/AlmaAPITK/issues/111)):

1. `Configuration` gains all the set methods; `Admin`'s become thin
   pass-throughs to them.
2. `Admin` becomes a deprecated alias of `Configuration` (it still works, with
   a deprecation warning).
3. `Admin` is removed, one release later, and only after every known consumer
   project has moved to `Configuration`.

Until then: use `Admin` for sets and `Configuration` for the other
configuration calls it offers. New
configuration-area methods go in `Configuration`.

## How work is done

The full loop is in `CLAUDE.md`, section
[*How work is done*](https://github.com/hagaybar/AlmaAPITK/blob/main/CLAUDE.md#how-work-is-done).
In brief:

1. Work comes from GitHub issues: one issue (or a small group of related
   issues) per branch, and one pull request per issue.
2. Bugs start with a failing regression test (rule R10 below); features bring
   their tests with them.
3. Before opening the pull request, run `make check` (import smoke plus the
   test set CI and releases use).
4. Pull request → CI green → review → merge, done by the maintainer.
5. If a change alters what is sent to or received from Alma, run the live
   SANDBOX smokes before the next release
   (`poetry run python -m scripts.regression_smoke`).

The older "chunk" workflow and its playbook were retired in October 2026 and
are kept only as an archive; don't follow them.

Releases follow
[`docs/RELEASE_CHECKLIST.md`](https://github.com/hagaybar/AlmaAPITK/blob/main/docs/RELEASE_CHECKLIST.md).
Merging to `main` releases nothing: a release needs a version tag.

## The repo's rules in brief

The exact wording lives in
[`CLAUDE.md`, section *Rules*](https://github.com/hagaybar/AlmaAPITK/blob/main/CLAUDE.md#rules).

- **R7: some folders are owner-only.** The CI/release setup (`.github/`) and
  `secrets/` are blocked for automated changes; changes there go through the
  maintainer.
- **R8: never mix test and production keys.** Sandbox tooling must not run
  while the production key (`ALMA_PROD_API_KEY`) is set. The smoke script
  refuses to start if it is; unset it and try again.
- **R9: no real identifiers anywhere public.** This is a public repository.
  No real user IDs, MMS IDs, vendor codes, order line IDs, institution codes or
  email addresses in code, docs, commits, issues or pull requests. Use
  placeholders such as `<user_primary_id>` or `tau000000`.
- **R10: every real bug gets a regression test first.** Write a test that
  fails because of the bug (in `tests/unit/regressions/`), fix the bug, see
  the test pass, and commit both together. A live SANDBOX run does not count
  as that test.
