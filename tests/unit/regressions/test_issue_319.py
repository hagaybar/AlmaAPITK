"""R10 regression tests for issue #319.

``Acquisitions.create_invoice_with_lines(check_duplicates=True)`` created the
invoice first and looked for duplicates afterwards, so every refused attempt
left an empty invoice in Alma, which the API cannot delete. When a step after
the creation failed, the error did not say which invoice had been left behind.

Fix: check the POLs before anything is created, and name the invoice ID in an
error raised after the invoice exists.
"""

from unittest.mock import MagicMock

import pytest

from almaapitk import Acquisitions, AlmaAPIError

NOT_INVOICED = {"is_invoiced": False, "invoice_count": 0, "invoices": []}
INVOICED = {"is_invoiced": True, "invoice_count": 1, "invoices": [{}]}


def _create(acq, lines=None, **kwargs):
    lines = lines or [{"pol_id": "POL-1", "amount": 1.0, "fund_code": "FUND"}]
    return acq.create_invoice_with_lines(
        "INV-1", "2026-01-01", "VENDOR", lines, **kwargs
    )


def test_duplicate_check_runs_before_anything_is_created():
    acq = Acquisitions(MagicMock())
    acq.check_pol_invoiced = MagicMock(return_value=INVOICED)
    acq.create_invoice_simple = MagicMock(return_value={"id": "1"})

    with pytest.raises(ValueError, match="Duplicate invoicing"):
        _create(acq, check_duplicates=True)

    acq.create_invoice_simple.assert_not_called()


def test_one_invoiced_pol_among_several_creates_nothing():
    acq = Acquisitions(MagicMock())
    acq.check_pol_invoiced = MagicMock(side_effect=[NOT_INVOICED, INVOICED])
    lines = [{"pol_id": p, "amount": 1.0, "fund_code": "FUND"} for p in ("POL-1", "POL-2")]

    with pytest.raises(ValueError, match="Duplicate invoicing"):
        _create(acq, lines=lines, check_duplicates=True)

    acq.client.post.assert_not_called()


def test_clean_duplicate_check_goes_on_to_create_the_invoice():
    acq = Acquisitions(MagicMock())
    acq.check_pol_invoiced = MagicMock(return_value=NOT_INVOICED)
    acq.create_invoice_simple = MagicMock(return_value={"id": "INV-NEW"})
    acq.create_invoice_line_simple = MagicMock(return_value={"id": "L-1"})

    result = _create(acq, check_duplicates=True, auto_process=False)

    assert result["invoice_id"] == "INV-NEW"
    assert result["line_ids"] == ["L-1"]
    assert result["errors"] == []


def test_error_after_the_invoice_was_created_names_the_invoice():
    acq = Acquisitions(MagicMock())
    acq.create_invoice_simple = MagicMock(return_value={"id": "INV-NEW"})
    acq.create_invoice_line_simple = MagicMock(side_effect=AlmaAPIError("refused"))

    with pytest.raises(AlmaAPIError, match="All invoice lines failed") as excinfo:
        _create(acq)

    assert "INV-NEW" in str(excinfo.value)
