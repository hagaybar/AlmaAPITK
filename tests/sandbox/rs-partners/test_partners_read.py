"""SANDBOX read-path test for ResourceSharing partner operations (issue #74).

Lists partners (both statuses, then ACTIVE only) and reads the first one
back with get_partner, checking the shapes the toolkit promises. Read-only:
no partner is created, changed or removed. Needs no fixture file — the
partner it reads is whichever one the Sandbox lists first.

Skipped when ALMA_SB_API_KEY is not set, and refused when
ALMA_PROD_API_KEY is set (rule R8). R9: no partner code or name is
asserted against a literal or printed; logging goes to the gitignored
sandbox-test-output/ (see conftest.py).

Run: poetry run pytest tests/sandbox/rs-partners -q
"""

from __future__ import annotations

import os

import pytest

from almaapitk import AlmaAPIClient, AlmaAPIError, ResourceSharing

pytestmark = [
    pytest.mark.skipif(not os.environ.get("ALMA_SB_API_KEY"),
                       reason="needs ALMA_SB_API_KEY (SANDBOX)"),
    pytest.mark.skipif(bool(os.environ.get("ALMA_PROD_API_KEY")),
                       reason="R8: unset ALMA_PROD_API_KEY before running SANDBOX tests"),
]


@pytest.fixture(scope="module")
def rs() -> ResourceSharing:
    return ResourceSharing(AlmaAPIClient(environment="SANDBOX"))


def test_list_then_get_partner(rs):
    page = rs.list_partners(limit=5)
    assert isinstance(page, list)
    assert len(page) <= 5
    if not page:
        pytest.skip("SANDBOX has no resource-sharing partners to read")

    first = page[0]
    code = first["partner_details"]["code"]
    assert isinstance(code, str) and code

    partner = rs.get_partner(code)
    assert isinstance(partner, dict)
    assert partner["partner_details"]["code"] == code
    assert partner["partner_details"]["profile_details"]["profile_type"]


def test_list_active_partners_only(rs):
    page = rs.list_partners(status="ACTIVE", limit=10)
    for partner in page:
        status = partner["partner_details"]["status"]
        status = status.get("value") if isinstance(status, dict) else status
        assert status == "ACTIVE"


def test_paging_offset_moves_on(rs):
    first = rs.list_partners(limit=1, offset=0)
    second = rs.list_partners(limit=1, offset=1)
    if not first or not second:
        pytest.skip("SANDBOX has fewer than two partners")
    assert first[0]["partner_details"]["code"] != second[0]["partner_details"]["code"]


def test_unknown_partner_raises_alma_error(rs):
    with pytest.raises(AlmaAPIError):
        rs.get_partner("ALMAAPITK_NO_SUCH_PARTNER_74")
