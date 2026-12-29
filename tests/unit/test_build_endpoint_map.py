"""Tests for scripts.build_endpoint_map (issue #344)."""

from __future__ import annotations

import json

from scripts.build_endpoint_map import JSON_OUT, MARKDOWN_OUT, REGENERATE, build


def test_committed_map_matches_the_code():
    markdown, document = build()
    hint = f"The endpoint map is stale. Run: {REGENERATE}"
    assert MARKDOWN_OUT.read_text(encoding="utf-8") == markdown, hint
    assert JSON_OUT.read_text(encoding="utf-8") == document, hint


def test_known_methods_are_mapped_to_their_endpoint():
    ops = json.loads(build()[1])["operations"]
    index = {(o["verb"], o["path"]): o["methods"] for o in ops}
    assert "BibliographicRecords.get_holdings" in index[("GET", "/almaws/v1/bibs/{mms_id}/holdings")]
    assert "ResourceSharing.get_partner" in index[("GET", "/almaws/v1/partners/{partner_code}")]
    assert "Analytics.fetch_report_rows" in index[("GET", "/almaws/v1/analytics/reports")]


def test_unwrapped_operations_say_so():
    markdown = build()[0]
    assert "not wrapped" in markdown
    assert "client.raw_request" in markdown


def test_page_says_it_follows_main_not_a_release():
    """The docs site is rebuilt from ``main``, so the map may be ahead of PyPI (#374)."""
    markdown = build()[0]
    assert "matches the release" not in markdown
    assert "`main` branch" in markdown and "ahead of the latest PyPI release" in markdown
