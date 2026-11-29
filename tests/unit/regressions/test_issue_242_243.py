"""R10 regression tests: issues #242 and #243 (ResourceSharing.create_lending_request).

#242: the method sent ``mms_id`` and ``requested_media`` wrapped as
``{"value": ...}``. The lending-request schema (JSON and XSD) types both as
plain strings, and Alma returns them plain on GET. Both must be sent plain.

#243: ``title`` was a required argument, so an ``mms_id``-only call raised
``TypeError``. The schema requires ``title`` and ``citation_type`` only when no
``mms_id`` is given; the method's own validator already encodes that rule.

No creds, no network: real client + ResourceSharing against the dry-run
recorder. R9: all values are synthetic placeholders.
"""
from __future__ import annotations

import json

import pytest

from almaapitk import ResourceSharing
from almaapitk.testing import build_smoke_client

_PARTNER = "EXAMPLE_PARTNER"
_OWNER = "MAIN"
_EXTERNAL_ID = "EXT-REGRESSION-242"
_MMS_ID = "<mms_id>"
_REQUEST_ID = "RS-REGRESSION-0001"


def _rs():
    body = json.dumps({"request_id": _REQUEST_ID}).encode()
    client, transport = build_smoke_client(
        environment="SANDBOX",
        readonly=False,
        dry_run=True,
        api_key="<placeholder>",
        canned_response_factory=lambda req: (200, body, "application/json"),
    )
    return ResourceSharing(client), client, transport


# --- #242 --------------------------------------------------------------------


def test_242_mms_id_is_sent_as_a_plain_string():
    rs, client, transport = _rs()
    try:
        rs.create_lending_request(
            partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
            format_type="PHYSICAL", title="Synthetic", mms_id=_MMS_ID,
        )
    finally:
        client.close()
    assert transport.calls[-1].body["mms_id"] == _MMS_ID


def test_242_requested_media_string_is_sent_plain():
    rs, client, transport = _rs()
    try:
        rs.create_lending_request(
            partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
            format_type="PHYSICAL", title="Synthetic", citation_type="BOOK",
            requested_media="PRINTED",
        )
    finally:
        client.close()
    assert transport.calls[-1].body["requested_media"] == "PRINTED"


def test_242_other_code_table_fields_stay_wrapped():
    # Only requested_media moved; the other code-table fields keep their
    # documented wrapped form.
    rs, client, transport = _rs()
    try:
        rs.create_lending_request(
            partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
            format_type="PHYSICAL", title="Synthetic", citation_type="BOOK",
            level_of_service="RUSH",
        )
    finally:
        client.close()
    assert transport.calls[-1].body["level_of_service"] == {"value": "RUSH"}


# --- #243 --------------------------------------------------------------------


def test_243_mms_id_only_call_is_accepted_and_sends_no_title():
    rs, client, transport = _rs()
    try:
        result = rs.create_lending_request(
            partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
            format_type="DIGITAL", mms_id=_MMS_ID,
        )
    finally:
        client.close()
    assert result["request_id"] == _REQUEST_ID
    body = transport.calls[-1].body
    assert "title" not in body
    assert "citation_type" not in body


def test_243_no_title_and_no_mms_id_still_raises_before_any_request():
    rs, client, transport = _rs()
    try:
        with pytest.raises(ValueError, match="title is mandatory"):
            rs.create_lending_request(
                partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
                format_type="PHYSICAL", citation_type="BOOK",
            )
    finally:
        client.close()
    assert transport.calls == []


# --- production path must not change -----------------------------------------
# Alma-RS-lending-request-automation creates every lending request through
# create_lending_request_from_citation. These pin its exact POST body (written
# from the pre-fix code), so the #242/#243 fix cannot alter what production sends.


def _fake_enrich_factory(title):
    def _fake_enrich(pmid=None, doi=None, source_type=None):
        return {
            "source": "pmid",
            "title": title,
            "author": "Synthetic, Author",
            "year": "2024",
            "volume": "1",
            "issue": "2",
            "pages": "3-4",
            "journal": "Synthetic Journal",
            "issn": "0000-0000",
            "pmid": pmid,
        }
    return _fake_enrich


def test_production_path_body_is_unchanged(monkeypatch):
    monkeypatch.setattr(
        "almaapitk.utils.citation_metadata.enrich_citation_metadata",
        _fake_enrich_factory("Synthetic Article"),
    )
    rs, client, transport = _rs()
    try:
        rs.create_lending_request_from_citation(
            partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
            format_type="DIGITAL", pmid="00000000", source_type="pmid",
            note="synthetic note",
        )
    finally:
        client.close()
    assert transport.calls[-1].body == {
        "external_id": _EXTERNAL_ID,
        "owner": _OWNER,
        "partner": {"value": _PARTNER},
        "format": {"value": "DIGITAL"},
        "title": "Synthetic Article",
        "citation_type": {"value": "JOURNAL"},
        "author": "Synthetic, Author",
        "year": "2024",
        "volume": "1",
        "issue": "2",
        "pages": "3-4",
        "pmid": "00000000",
        "issn": "0000-0000",
        "publisher": "Synthetic Journal",
        "journal_title": "Synthetic Journal",
        "note": "synthetic note",
    }


def test_production_path_empty_title_still_rejected_before_any_request(monkeypatch):
    # Metadata with no title: today the validator refuses before any POST.
    monkeypatch.setattr(
        "almaapitk.utils.citation_metadata.enrich_citation_metadata",
        _fake_enrich_factory(""),
    )
    rs, client, transport = _rs()
    try:
        with pytest.raises(ValueError, match="title is mandatory"):
            rs.create_lending_request_from_citation(
                partner_code=_PARTNER, external_id=_EXTERNAL_ID, owner=_OWNER,
                format_type="DIGITAL", pmid="00000000", source_type="pmid",
            )
    finally:
        client.close()
    assert transport.calls == []
