"""Regression for #355: ``fetch_report_rows`` keeps up to four identical pages in a row
as data (#314) but said nothing, so rows doubled by a page Alma sent twice could not be
traced. Each repeated page now logs a WARNING; the rows returned are unchanged."""

from unittest.mock import MagicMock

from almaapitk import Analytics

_REPORT = "/shared/PLACEHOLDER/Reports/repeat"


def _page(n_rows, start=0, finished=False):
    rows = "".join(f"<Row><Column0>{start + i}</Column0></Row>" for i in range(n_rows))
    return (f"<report>{rows}<ResumptionToken>T</ResumptionToken>"
            f"<IsFinished>{'true' if finished else 'false'}</IsFinished></report>")


def _fetch(pages):
    client = MagicMock()
    client.get.side_effect = [MagicMock(json=lambda p=p: {"anies": [p]}) for p in pages]
    analytics = Analytics(client)
    analytics.logger = MagicMock()
    rows = analytics.fetch_report_rows(_REPORT, limit=25)
    return rows, analytics.logger.warning


def test_each_repeated_page_is_logged_and_its_rows_are_kept():
    rows, warning = _fetch([_page(25), _page(25, 25), _page(25, 25), _page(25, 25),
                            _page(3, 50, finished=True)])
    assert len(rows) == 4 * 25 + 3
    messages = [c.args[0] for c in warning.call_args_list]
    assert len(messages) == 2
    assert "page 3" in messages[0] and "page 4" in messages[1]
    assert all(_REPORT in m and "25 rows" in m for m in messages)


def test_a_normal_report_logs_no_warning():
    rows, warning = _fetch([_page(25), _page(25, 25), _page(3, 50, finished=True)])
    assert len(rows) == 53
    warning.assert_not_called()
