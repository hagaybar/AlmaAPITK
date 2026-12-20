"""R10 regression tests for issue #313.

``Analytics.fetch_report_rows()`` returned the rows it had so far, as if the
report were complete, when a later page carried no report content or said "not
finished" without a ResumptionToken to continue with. A job acting on what is
missing from the report would then act on a wrong list.

On a real multi-page report (read 2026-12-20) every unfinished page carries the
token; only the last page, ``IsFinished=true``, comes without one.
"""
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAPIError, Analytics

_REPORT = "/shared/PLACEHOLDER/Reports/interrupted"
_NO_CONTENT = {"anies": []}


def _page(rows, token, finished):
    body = "".join(f"<Row><Column0>{r}</Column0></Row>" for r in rows)
    tok = f"<ResumptionToken>{token}</ResumptionToken>" if token else ""
    return {"anies": [f"<r>{body}{tok}<IsFinished>{finished}</IsFinished></r>"]}


def _analytics(*pages):
    client = MagicMock()
    client.get.side_effect = [MagicMock(json=lambda b=b: b) for b in pages]
    return Analytics(client)


@pytest.mark.parametrize("second, arrived", [
    (_NO_CONTENT, "1 pages and 25 rows"),
    (_page(range(25, 50), None, "false"), "2 pages and 50 rows"),
], ids=["no-content", "unfinished-without-token"])
def test_interrupted_report_is_not_returned_as_complete(second, arrived):
    analytics = _analytics(_page(range(25), "T", "false"), second)
    with pytest.raises(AlmaAPIError) as exc_info:
        analytics.fetch_report_rows(_REPORT, limit=25)
    assert arrived in str(exc_info.value)


def test_first_page_unfinished_without_token_raises():
    analytics = _analytics(_page(range(25), None, "false"))
    with pytest.raises(AlmaAPIError):
        analytics.fetch_report_rows(_REPORT, limit=25)


def test_max_rows_reached_on_an_unfinished_page_is_not_an_error():
    """The caller asked for a cut, so nothing they wanted is missing."""
    analytics = _analytics(_page(range(25), None, "false"))
    assert len(analytics.fetch_report_rows(_REPORT, limit=25, max_rows=10)) == 10


def test_empty_finished_report_returns_no_rows():
    analytics = _analytics(_page([], None, "true"))
    assert analytics.fetch_report_rows(_REPORT) == []
