"""Unit tests for scripts.ci.check_release_protocol (issue #305).

Network-free: the GitHub API and ``git merge-base`` are replaced by fakes,
and the repo files by a ``tmp_path`` tree.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ci.check_release_protocol import main, run_checks

REPO = "owner/repo"
SHA = "a" * 40


def make_root(tmp_path: Path, version: str = "1.2.3", changelog: str | None = None) -> Path:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "x"\nversion = "{version}"\n', encoding="utf-8"
    )
    if changelog is None:
        changelog = f"# Changelog\n\n## [Unreleased]\n\n## [{version}] — 2026-12-15\n"
    (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    return tmp_path


class FakeApi:
    """Answers the three API paths the script uses."""

    def __init__(self, testpypi_runs=None, blockers=None, ci_runs=None):
        self.testpypi_runs = [{"id": 1}] if testpypi_runs is None else testpypi_runs
        self.blockers = [] if blockers is None else blockers
        self.ci_runs = (
            [{"status": "completed", "conclusion": "success", "created_at": "2026-12-15T10:00:00Z"}]
            if ci_runs is None
            else ci_runs
        )
        self.paths: list[str] = []

    def __call__(self, path: str):
        self.paths.append(path)
        if "testpypi.yml/runs" in path:
            return {"workflow_runs": self.testpypi_runs}
        if "/issues?" in path:
            return self.blockers
        if "ci.yml/runs" in path:
            return {"workflow_runs": self.ci_runs}
        raise AssertionError(f"unexpected path {path}")


def on_main(commit: str, ref: str) -> bool:
    return True


def check(tmp_path, tag="v1.2.3", api=None, is_ancestor=on_main, **root_kw):
    root = make_root(tmp_path, **root_kw)
    return run_checks(tag, SHA, REPO, root, api=api or FakeApi(), is_ancestor=is_ancestor)


def test_all_green_passes(tmp_path):
    api = FakeApi()
    assert check(tmp_path, api=api) == []
    assert any("branch=release/1.2.3&status=success" in p for p in api.paths)
    assert any(f"head_sha={SHA}" in p for p in api.paths)


def test_commit_not_on_main_fails(tmp_path):
    failures = check(tmp_path, is_ancestor=lambda c, r: False)
    assert len(failures) == 1
    assert failures[0].startswith("Phase I")


def test_tag_version_mismatch_fails(tmp_path):
    failures = check(tmp_path, tag="v1.2.4", changelog="## [1.2.4]\n")
    assert len(failures) == 1
    assert failures[0].startswith("Phase E")


def test_poetry_style_version_is_read(tmp_path):
    root = make_root(tmp_path)
    (root / "pyproject.toml").write_text(
        '[tool.poetry]\nname = "x"\nversion = "1.2.3"\n', encoding="utf-8"
    )
    assert run_checks("v1.2.3", SHA, REPO, root, api=FakeApi(), is_ancestor=on_main) == []


def test_missing_changelog_section_fails(tmp_path):
    failures = check(tmp_path, changelog="## [Unreleased]\n\n## [1.2.2]\n")
    assert len(failures) == 1
    assert failures[0].startswith("Phase D")


def test_changelog_prefix_version_does_not_count(tmp_path):
    # "## [1.2.30]" must not satisfy "1.2.3"
    failures = check(tmp_path, changelog="## [1.2.30]\n")
    assert [f[:7] for f in failures] == ["Phase D"]


def test_no_testpypi_run_fails(tmp_path):
    failures = check(tmp_path, api=FakeApi(testpypi_runs=[]))
    assert len(failures) == 1
    assert failures[0].startswith("Phase H")


def test_open_release_blocker_fails(tmp_path):
    api = FakeApi(blockers=[{"number": 42}, {"number": 7, "pull_request": {}}])
    failures = check(tmp_path, api=api)
    assert len(failures) == 1
    assert failures[0].startswith("Phase A")
    assert "#42" in failures[0] and "#7" not in failures[0]


@pytest.mark.parametrize(
    "runs, word",
    [
        ([], "no CI"),
        ([{"status": "in_progress", "conclusion": None, "created_at": "t"}], "still in_progress"),
        ([{"status": "completed", "conclusion": "failure", "created_at": "t"}], "'failure'"),
        (
            [
                {"status": "completed", "conclusion": "success", "created_at": "2026-01-01"},
                {"status": "completed", "conclusion": "failure", "created_at": "2026-01-02"},
            ],
            "'failure'",
        ),
    ],
)
def test_ci_not_green_fails(tmp_path, runs, word):
    failures = check(tmp_path, api=FakeApi(ci_runs=runs))
    assert len(failures) == 1
    assert failures[0].startswith("Tests not green")
    assert word in failures[0]


def test_failures_are_reported_together(tmp_path):
    api = FakeApi(testpypi_runs=[], blockers=[{"number": 1}], ci_runs=[])
    failures = check(tmp_path, api=api, is_ancestor=lambda c, r: False)
    assert [f.split(" ")[0] for f in failures] == ["Phase", "Phase", "Phase", "Tests"]
    assert len(failures) == 4


def test_api_error_is_a_failure_not_a_crash(tmp_path):
    def broken(path):
        raise RuntimeError("boom")

    failures = check(tmp_path, api=broken)
    assert [f.split(" could not be checked")[0] for f in failures] == [
        "Phase H (TestPyPI dry run)",
        "Phase A (pre-flight)",
        "Tests not green",
    ]
    assert all("RuntimeError: boom" in f for f in failures)


def test_unreadable_file_names_its_phase(tmp_path):
    root = make_root(tmp_path)
    (root / "CHANGELOG.md").unlink()
    failures = run_checks("v1.2.3", SHA, REPO, root, api=FakeApi(), is_ancestor=on_main)
    assert len(failures) == 1
    assert failures[0].startswith("Phase D (CHANGELOG) could not be checked")


def test_git_error_names_its_phase(tmp_path):
    def broken(commit, ref):
        raise OSError("no git")

    failures = check(tmp_path, is_ancestor=broken)
    assert len(failures) == 1
    assert failures[0].startswith("Phase I (release PR) could not be checked")


def test_release_blocker_on_a_later_page_is_found(tmp_path):
    from scripts.ci.check_release_protocol import PAGE_SIZE

    prs = [{"number": 1000 + n, "pull_request": {}} for n in range(PAGE_SIZE)]
    pages = {1: prs, 2: [{"number": 42}]}
    api = FakeApi()
    api.blockers = None

    def paged(path):
        if "/issues?" in path:
            api.paths.append(path)
            page = int(path.rsplit("page=", 1)[1])
            return pages.get(page, [])
        return api(path)

    failures = check(tmp_path, api=paged)
    assert len(failures) == 1
    assert failures[0].startswith("Phase A") and "#42" in failures[0]
    assert sum("/issues?" in p for p in api.paths) == 2


def test_non_release_tag_fails(tmp_path):
    assert check(tmp_path, tag="nightly")[0].startswith("Tag nightly")


def test_main_exit_codes(tmp_path, monkeypatch, capsys):
    root = make_root(tmp_path)
    import scripts.ci.check_release_protocol as mod

    monkeypatch.setattr(
        mod, "run_checks",
        lambda tag, sha, repo, root_: run_checks(tag, sha, repo, root_, api=FakeApi(), is_ancestor=on_main),
    )
    args = ["--tag", "v1.2.3", "--sha", SHA, "--repo", REPO, "--root", str(root)]
    assert main(args) == 0
    assert main(["--tag", "v9.9.9", "--sha", SHA, "--repo", REPO, "--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "::error::Phase E" in out
