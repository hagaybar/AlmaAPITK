"""R10 regression tests for issue #353.

A finished Analytics report whose last page holds the same rows as the pages
before it failed with ``AlmaAnalyticsStalledError``: the repeat guard ran
before ``IsFinished`` was honoured. A one-column report of a low-cardinality
value (5000 rows of the same library code, ``limit=1000``) has five identical
pages, and the fifth says ``IsFinished=true``.

The repeat guard still stops an unfinished report that keeps sending the same
page (#314); only a page that says the report is finished is kept and ends
the fetch, still logging the kept-repeat WARNING (#355).
"""
from typing import List, Optional
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAnalyticsStalledError, Analytics

_REPORT = "/shared/PLACEHOLDER/Reports/identical-last-page"


def _page(n_rows: int, value: str, finished: bool = False,
          token: Optional[str] = "TOKEN-A") -> str:
    rows = f"<Row><Column0>{value}</Column0></Row>" * n_rows
    token_xml = f"<ResumptionToken>{token}</ResumptionToken>" if token else ""
    return (
        f"<report>{rows}{token_xml}<IsFinished>"
        f"{'true' if finished else 'false'}</IsFinished></report>"
    )


def _fetch(pages: List[str], **kwargs):
    client = MagicMock()
    client.logger = MagicMock()
    client.get.side_effect = [MagicMock(json=lambda p=p: {"anies": [p]}) for p in pages]
    analytics = Analytics(client)
    rows = analytics.fetch_report_rows(_REPORT, limit=kwargs.pop("limit", 1000), **kwargs)
    return rows, client


def test_finished_report_with_five_identical_pages_returns_all_rows():
    """The issue's scenario: 5000 rows of one library code, limit=1000."""
    pages = [_page(1000, "PLACEHOLDER") for _ in range(4)] + [
        _page(1000, "PLACEHOLDER", finished=True, token=None)
    ]
    rows, client = _fetch(pages)
    assert len(rows) == 5000
    assert all(row == {"Column0": "PLACEHOLDER"} for row in rows)
    assert client.get.call_count == 5


def test_identical_finished_page_is_still_warned():
    """Its rows are kept as data, and like any kept repeat it logs a WARNING (#355)."""
    pages = [_page(25, "X") for _ in range(4)] + [
        _page(25, "X", finished=True, token=None)
    ]
    rows, client = _fetch(pages, limit=25)
    assert len(rows) == 125

    warnings = [call.args[0] for call in client.logger.warning.call_args_list]
    assert len(warnings) == 4
    assert all(f"page {n} is identical" in w for n, w in zip(range(2, 6), warnings))


def test_custom_max_repeated_pages_does_not_stop_a_finished_report():
    pages = [_page(25, "X"), _page(25, "X", finished=True, token=None)]
    rows, client = _fetch(pages, limit=25, max_repeated_pages=2)
    assert len(rows) == 50
    assert client.get.call_count == 2


def test_unfinished_repeated_page_still_raises():
    """The guard is unchanged for a page that says the report is not finished."""
    pages = [_page(25, "X") for _ in range(5)]
    with pytest.raises(AlmaAnalyticsStalledError) as exc_info:
        _fetch(pages, limit=25)
    assert "max_repeated_pages=5" in str(exc_info.value)


def test_four_identical_pages_then_a_finished_same_page_is_not_a_stall():
    pages = [_page(25, "X") for _ in range(5)]
    pages[-1] = _page(25, "X", finished=True, token=None)
    rows, client = _fetch(pages, limit=25)
    assert len(rows) == 125
    assert client.get.call_count == 5
