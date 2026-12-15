#!/usr/bin/env python3
"""Release protocol check: refuse to publish unless the checklist was followed.

Run by the ``protocol-check`` job in ``.github/workflows/release.yml`` before
``publish`` (issue #305). Each check maps to a step of
``docs/RELEASE_CHECKLIST.md``; a failed check prints one plain line naming the
missed step, and the script exits non-zero so nothing is published.

Checks, for tag ``v<version>`` on commit ``<sha>``:

1. The tagged commit is on ``main`` (Phase I: release PR merged).
2. The tag matches ``pyproject.toml``'s version (Phase E).
3. ``CHANGELOG.md`` has a ``## [<version>]`` section (Phase D).
4. A green TestPyPI dry run exists on ``release/<version>`` (Phase H).
5. No open issue carries the ``release-blocker`` label (Phase A).
6. The CI workflow (``ci.yml``) has a successful run on the tagged commit;
   missing, failed or still running all fail (all tests green).

Usage (in Actions; needs ``gh`` with ``GH_TOKEN`` and full git history)::

    python scripts/ci/check_release_protocol.py --tag v0.8.0 --sha <sha> \\
        --repo hagaybar/AlmaAPITK

Stdlib only, so the job needs no ``poetry install``.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Callable

# A GitHub API GET: path (with query) -> parsed JSON.
ApiGet = Callable[[str], Any]

PAGE_SIZE = 100


def gh_api_get(path: str) -> Any:
    """GET a GitHub REST path through the ``gh`` CLI and parse the JSON."""
    out = subprocess.run(
        ["gh", "api", path], check=True, capture_output=True, text=True
    ).stdout
    return json.loads(out)


def version_from_tag(tag: str) -> str | None:
    """``v0.8.0`` -> ``0.8.0``; ``None`` if the tag is not ``v<something>``."""
    tag = tag.removeprefix("refs/tags/")
    return tag[1:] if tag.startswith("v") and len(tag) > 1 else None


def check_tag_matches_pyproject(tag: str, pyproject_text: str) -> str | None:
    """Phase E: the tag names the version that ``pyproject.toml`` declares."""
    version = version_from_tag(tag)
    data = tomllib.loads(pyproject_text)
    declared = data.get("project", {}).get("version") or data.get(
        "tool", {}
    ).get("poetry", {}).get("version")
    if version is None or version != declared:
        return (
            f"Phase E (version bump) missed: tag {tag} does not match "
            f"pyproject.toml version {declared}."
        )
    return None


def check_changelog_section(version: str, changelog_text: str) -> str | None:
    """Phase D: CHANGELOG has a ``## [<version>]`` heading."""
    if re.search(rf"^## \[{re.escape(version)}\]", changelog_text, re.MULTILINE):
        return None
    return (
        f"Phase D (CHANGELOG) missed: CHANGELOG.md has no '## [{version}]' "
        "section."
    )


def check_commit_on_main(sha: str, is_ancestor: Callable[[str, str], bool]) -> str | None:
    """Phase I: the tagged commit is reachable from ``origin/main``."""
    if is_ancestor(sha, "origin/main"):
        return None
    return (
        f"Phase I (release PR) missed: tagged commit {sha[:12]} is not on "
        "main; merge the release PR and tag the merged commit."
    )


def check_testpypi_dry_run(version: str, repo: str, api: ApiGet) -> str | None:
    """Phase H: a successful ``testpypi.yml`` run on ``release/<version>``."""
    branch = f"release/{version}"
    runs = api(
        f"repos/{repo}/actions/workflows/testpypi.yml/runs"
        f"?branch={branch}&status=success&per_page=1"
    ).get("workflow_runs", [])
    if runs:
        return None
    return (
        f"Phase H (TestPyPI dry run) missed: no green testpypi.yml run on "
        f"{branch}."
    )


def check_no_release_blockers(repo: str, api: ApiGet) -> str | None:
    """Phase A: no open issue labelled ``release-blocker``."""
    # The issues endpoint also returns PRs, so walk every page: a page full of
    # labelled PRs must not hide a real issue on a later page.
    numbers: list[int] = []
    page = 1
    while True:
        items = api(
            f"repos/{repo}/issues?labels=release-blocker&state=open"
            f"&per_page={PAGE_SIZE}&page={page}"
        )
        numbers += [i["number"] for i in items if "pull_request" not in i]
        if len(items) < PAGE_SIZE:
            break
        page += 1
    if not numbers:
        return None
    listed = ", ".join(f"#{n}" for n in numbers)
    return (
        f"Phase A (pre-flight) missed: open release-blocker issue(s): {listed}."
    )


def check_ci_green(sha: str, repo: str, api: ApiGet) -> str | None:
    """All tests green: the latest ``ci.yml`` run on ``sha`` succeeded."""
    runs = api(
        f"repos/{repo}/actions/workflows/ci.yml/runs?head_sha={sha}&per_page=100"
    ).get("workflow_runs", [])
    if not runs:
        return (
            f"Tests not green: no CI (ci.yml) run found on commit {sha[:12]}."
        )
    latest = max(runs, key=lambda r: r.get("created_at", ""))
    if latest.get("status") != "completed":
        return (
            f"Tests not green: the CI (ci.yml) run on commit {sha[:12]} is "
            f"still {latest.get('status')}; wait for it, then re-run this job."
        )
    if latest.get("conclusion") != "success":
        return (
            f"Tests not green: the CI (ci.yml) run on commit {sha[:12]} "
            f"ended '{latest.get('conclusion')}'."
        )
    return None


def git_is_ancestor(commit: str, ref: str) -> bool:
    """True when ``commit`` is reachable from ``ref`` (``git merge-base``)."""
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, ref],
        capture_output=True,
    )
    return result.returncode == 0


def run_checks(
    tag: str,
    sha: str,
    repo: str,
    root: Path,
    api: ApiGet = gh_api_get,
    is_ancestor: Callable[[str, str], bool] = git_is_ancestor,
) -> list[str]:
    """Run every check; return the failure lines (empty means all passed)."""
    version = version_from_tag(tag)
    if version is None:
        return [f"Tag {tag} is not a release tag of the form v<version>."]
    # (checklist step, check): the step names the failure even when the
    # check itself cannot run.
    checks: list[tuple[str, Callable[[], str | None]]] = [
        ("Phase I (release PR)", lambda: check_commit_on_main(sha, is_ancestor)),
        ("Phase E (version bump)", lambda: check_tag_matches_pyproject(
            tag, (root / "pyproject.toml").read_text(encoding="utf-8")
        )),
        ("Phase D (CHANGELOG)", lambda: check_changelog_section(
            version, (root / "CHANGELOG.md").read_text(encoding="utf-8")
        )),
        ("Phase H (TestPyPI dry run)",
         lambda: check_testpypi_dry_run(version, repo, api)),
        ("Phase A (pre-flight)", lambda: check_no_release_blockers(repo, api)),
        ("Tests not green", lambda: check_ci_green(sha, repo, api)),
    ]
    failures = []
    for step, check in checks:
        try:
            line = check()
        except Exception as exc:  # a check that cannot run is a failed check
            line = (
                f"{step} could not be checked "
                f"({type(exc).__name__}: {exc}); treated as missed."
            )
        if line:
            failures.append(line)
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", required=True, help="e.g. v0.8.0")
    parser.add_argument("--sha", required=True, help="the tagged commit")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--root", default=".", type=Path)
    args = parser.parse_args(argv)

    failures = run_checks(args.tag, args.sha, args.repo, args.root)
    if failures:
        print(f"Release protocol check FAILED for {args.tag}; nothing will be published:")
        for line in failures:
            print(f"::error::{line}")
        return 1
    print(f"Release protocol check passed for {args.tag}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
