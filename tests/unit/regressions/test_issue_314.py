"""R10 regression tests for issue #314.

The stall guard from issue #229 only noticed pages without rows. If Alma kept
answering with the same full page (``IsFinished=false``, a token, the same
rows), every page reset the stall counters and ``fetch_report_rows`` ran
without end, collecting copies of the same rows.

The fetch now tolerates a few identical pages in a row (a report may really
hold repeated rows) and raises ``AlmaAnalyticsStalledError`` once
``max_repeated_pages`` identical pages have arrived in a row (default 5).
"""
from typing import List, Optional
from unittest.mock import MagicMock, patch

import pytest

from almaapitk import AlmaAnalyticsStalledError, AlmaValidationError, Analytics

_HARD_LIMIT = 200
_REPORT = "/shared/PLACEHOLDER/Reports/repeat"
_SLEEP = "almaapitk.domains.analytics.time.sleep"


def _page(n_rows: int, start: int = 0, finished: bool = False,
          token: Optional[str] = "TOKEN-A") -> str:
    rows = "".join(
        f"<Row><Column0>{start + i}</Column0></Row>" for i in range(n_rows)
    )
    token_xml = f"<ResumptionToken>{token}</ResumptionToken>" if token else ""
    return (
        f"<report>{rows}{token_xml}<IsFinished>"
        f"{'true' if finished else 'false'}</IsFinished></report>"
    )


class _Response:
    def __init__(self, xml: str):
        self._body = {"anies": [xml]}

    def json(self):
        return self._body


class _FakeClient:
    """Answers each GET with the next scripted page; the last one repeats."""

    def __init__(self, pages: List[str]):
        self.pages = pages
        self.calls = 0
        self.logger = MagicMock()

    def get(self, endpoint, params=None, custom_headers=None):
        self.calls += 1
        if self.calls > _HARD_LIMIT:
            raise RuntimeError("fetch_report_rows never stopped (issue #314)")
        return _Response(self.pages[min(self.calls, len(self.pages)) - 1])


def test_same_page_forever_is_a_stall():
    """The failing test from the issue, as written there."""
    rows = "".join(f"<Row><Column0>{i}</Column0></Row>" for i in range(25))
    xml = f"<r>{rows}<ResumptionToken>T</ResumptionToken><IsFinished>false</IsFinished></r>"
    client = MagicMock()
    client.get.side_effect = [MagicMock(json=lambda: {"anies": [xml]})] * 200
    with pytest.raises(AlmaAnalyticsStalledError):
        Analytics(client).fetch_report_rows("/shared/report", limit=25)
    assert client.get.call_count < 200


def test_stops_at_the_fifth_identical_page_by_default():
    client = _FakeClient([_page(25)])
    with pytest.raises(AlmaAnalyticsStalledError) as exc_info:
        Analytics(client).fetch_report_rows(_REPORT, limit=25)
    assert client.calls == 5
    assert "max_repeated_pages=5" in str(exc_info.value)


def test_custom_max_repeated_pages():
    client = _FakeClient([_page(3, 100), _page(25)])
    with pytest.raises(AlmaAnalyticsStalledError):
        Analytics(client).fetch_report_rows(_REPORT, limit=25, max_repeated_pages=3)
    assert client.calls == 1 + 3


def test_a_few_identical_pages_then_progress_completes():
    """Four identical pages in a row are real data: all rows are kept."""
    pages = [_page(25)] * 4 + [_page(2, 25, finished=True)]
    client = _FakeClient(pages)
    rows = Analytics(client).fetch_report_rows(_REPORT, limit=25)
    assert len(rows) == 4 * 25 + 2
    assert client.calls == 5


def test_identical_pages_that_are_not_in_a_row_do_not_count():
    a, b = _page(25), _page(25, 500)
    pages = [a, a, a, a, b, a, a, a, a, _page(1, 900, finished=True)]
    client = _FakeClient(pages)
    rows = Analytics(client).fetch_report_rows(_REPORT, limit=25)
    assert len(rows) == 9 * 25 + 1


@patch(_SLEEP)
def test_empty_pages_between_identical_pages_break_the_run(mock_sleep):
    """Empty pages are the empty-page guard's business, not this one's."""
    a = _page(25)
    pages = [a, a, a, _page(0), a, a, a, _page(1, 900, finished=True)]
    client = _FakeClient(pages)
    rows = Analytics(client).fetch_report_rows(_REPORT, limit=25)
    assert len(rows) == 6 * 25 + 1


def test_same_token_with_new_rows_is_not_a_repeat():
    pages = [_page(25, i * 25) for i in range(10)] + [_page(1, 250, finished=True)]
    client = _FakeClient(pages)
    rows = Analytics(client).fetch_report_rows(_REPORT, limit=25)
    assert len(rows) == 251


@pytest.mark.parametrize("bad", [0, 1, -3, 2.5, "5", True, None])
def test_max_repeated_pages_is_validated(bad):
    client = _FakeClient([_page(1, finished=True)])
    with pytest.raises(AlmaValidationError):
        Analytics(client).fetch_report_rows(_REPORT, max_repeated_pages=bad)
    assert client.calls == 0
