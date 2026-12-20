"""R10 regression tests for issue #320.

``Acquisitions.check_pol_invoiced`` read only the first 100 lines of each
invoice, and only the first 100 matching invoices. An order line further down
was reported as "not invoiced", so a script could invoice it twice.
"""

from unittest.mock import MagicMock

import pytest

from almaapitk import Acquisitions, AlmaAPIClient, AlmaAPIError

SEARCH = "almaws/v1/acq/invoices"


def _acq(invoices, lines_by_invoice):
    """Acquisitions on a real client whose GETs serve pages of these records.

    Returns it with the list of endpoints requested, in order.
    """
    requested = []

    def get(endpoint, params=None, **kwargs):
        requested.append(endpoint)
        if endpoint == SEARCH:
            key, records = "invoice", invoices
        else:
            key, records = "invoice_line", lines_by_invoice[endpoint.split("/")[-2]]
        start, size = int(params.get("offset", 0)), int(params["limit"])
        body = {key: records[start:start + size], "total_record_count": len(records)}
        return MagicMock(success=True, json=lambda: body)

    client = AlmaAPIClient("SANDBOX", api_key="test")
    client.get = get
    return Acquisitions(client), requested


def _lines(count):
    return [{"id": f"L{i}", "po_line": f"POL-{i}"} for i in range(count)]


def test_order_line_after_the_first_100_invoice_lines_is_found():
    acq, _ = _acq([{"id": "1", "number": "INV-1"}], {"1": _lines(140)})

    check = acq.check_pol_invoiced("POL-120")

    assert check["is_invoiced"] is True
    assert [found["line_id"] for found in check["invoices"]] == ["L120"]


def test_order_line_on_an_invoice_after_the_first_100_is_found():
    invoices = [{"id": str(i), "number": f"INV-{i}"} for i in range(130)]
    lines = {str(i): [{"id": "L", "po_line": "POL-OTHER"}] for i in range(130)}
    lines["120"] = [{"id": "L", "po_line": "POL-X"}]
    acq, _ = _acq(invoices, lines)

    check = acq.check_pol_invoiced("POL-X")

    assert [found["invoice_id"] for found in check["invoices"]] == ["120"]


@pytest.mark.parametrize("line_count", [1, 100])
def test_short_invoice_costs_one_search_and_one_lines_request(line_count):
    acq, requested = _acq([{"id": "1", "number": "INV-1"}], {"1": _lines(line_count)})

    assert acq.check_pol_invoiced("POL-0")["is_invoiced"] is True
    assert requested == [SEARCH, f"{SEARCH}/1/lines"]


def test_found_invoice_without_an_id_is_an_error_not_a_clean_answer():
    acq, _ = _acq([{"number": "INV-1"}], {"None": []})

    with pytest.raises(AlmaAPIError):
        acq.check_pol_invoiced("POL-0")
