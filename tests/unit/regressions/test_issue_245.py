"""R10 regression test for issue #245.

``Acquisitions.check_pol_invoiced`` guards against invoicing the same POL
twice, but it failed open: when the invoice search failed (or raised) it
returned ``is_invoiced: False``, so "could not check" read as "not invoiced".
``create_invoice_with_lines(check_duplicates=True)`` also swallowed a failed
check and went on to add the lines.

Fix (owner's decision, 2026-12-15): raise ``AlmaAPIError`` when the check
cannot be made, and let it stop the workflow.
"""

from unittest.mock import MagicMock

import pytest
import requests

from almaapitk import AlmaAPIClient, AlmaAPIError, AlmaRateLimitError
from almaapitk.domains.acquisition import Acquisitions

POL_ID = "POL-12345"
SEARCH = "almaws/v1/acq/invoices"
LINES = f"{SEARCH}/INV-1/lines"


def _response(body=None, status_code=200):
    response = MagicMock()
    response.success = status_code < 400
    response.status_code = status_code
    response.json.return_value = body
    return response


def _acq(responses):
    """Acquisitions whose GETs answer from ``{endpoint: response or exception}``."""

    def get(endpoint, params=None, **kwargs):
        answer = responses[endpoint]
        if isinstance(answer, Exception):
            raise answer
        if not answer.success:  # as the real client does
            raise AlmaAPIError("request failed", answer.status_code, answer)
        return answer

    client = AlmaAPIClient("SANDBOX", api_key="test")
    client.get = get
    client.post = MagicMock()
    return Acquisitions(client)


FOUND = _response({"invoice": [{"id": "INV-1", "number": "N-1"}]})


# --- check_pol_invoiced ------------------------------------------------------


def test_failed_search_raises():
    acq = _acq({SEARCH: _response(status_code=500)})

    with pytest.raises(AlmaAPIError) as excinfo:
        acq.check_pol_invoiced(POL_ID)

    assert excinfo.value.status_code == 500


def test_alma_error_from_search_reaches_the_caller_unchanged():
    error = AlmaRateLimitError("slow down", status_code=429)
    acq = _acq({SEARCH: error})

    with pytest.raises(AlmaRateLimitError) as excinfo:
        acq.check_pol_invoiced(POL_ID)

    assert excinfo.value is error


def test_other_search_exception_is_raised_as_alma_api_error():
    error = requests.exceptions.ConnectionError("connection dropped")
    acq = _acq({SEARCH: error})

    with pytest.raises(AlmaAPIError) as excinfo:
        acq.check_pol_invoiced(POL_ID)

    assert excinfo.value.__cause__ is error


def test_failure_reading_a_found_invoices_lines_raises():
    acq = _acq({SEARCH: FOUND, LINES: _response(status_code=500)})

    with pytest.raises(AlmaAPIError):
        acq.check_pol_invoiced(POL_ID)


def test_completed_search_without_matches_still_says_not_invoiced():
    acq = _acq({SEARCH: _response({"total_record_count": 0})})

    assert acq.check_pol_invoiced(POL_ID) == {
        "is_invoiced": False,
        "invoice_count": 0,
        "invoices": [],
    }


def test_completed_search_with_a_matching_line_still_says_invoiced():
    lines = _response({"invoice_line": [{"id": "L-1", "po_line": POL_ID}]})
    acq = _acq({SEARCH: FOUND, LINES: lines})

    check = acq.check_pol_invoiced(POL_ID)

    assert check["is_invoiced"] is True
    assert check["invoice_count"] == 1
    assert check["invoices"][0]["invoice_id"] == "INV-1"


# --- create_invoice_with_lines(check_duplicates=True) ------------------------


def test_workflow_stops_before_adding_lines_when_a_pol_cannot_be_checked():
    acq = _acq({SEARCH: requests.exceptions.ReadTimeout("timed out")})
    acq.client.post.return_value = _response({"id": "INV-NEW"})

    with pytest.raises(AlmaAPIError, match=POL_ID) as excinfo:
        acq.create_invoice_with_lines(
            invoice_number="N-NEW",
            invoice_date="2026-01-01",
            vendor_code="VENDOR",
            lines=[{"pol_id": POL_ID, "amount": 10.0, "fund_code": "FUND"}],
            check_duplicates=True,
        )

    assert "INV-NEW" in str(excinfo.value)
    # Only the invoice itself was posted: no line, no approval, no payment.
    posted = [call.args[0].rstrip("/") for call in acq.client.post.call_args_list]
    assert posted == [SEARCH]
