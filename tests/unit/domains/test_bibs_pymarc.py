"""Unit tests for editing a bib as a pymarc record (issue #19).

Covers ``BibliographicRecords.get_record_marc`` and ``update_record_marc``.
No HTTP: a fake client serves one bib and records each call.

``pymarc`` is an optional extra, so the tests that need a real
``pymarc.Record`` are skipped without it. The missing-extra tests hide
``pymarc`` themselves and always run.
"""

import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAPIError, AlmaValidationError
from almaapitk.domains.bibs import BibliographicRecords

MMS_ID = "<mms_id>"
LEADER = "01234cam a2200289 i 4500"

# Includes content Alma stores but the creation builder would reject: a
# non-numeric local tag, an uppercase subfield code, a '|' indicator.
MARC_XML = (
    '<?xml version="1.0" encoding="UTF-16"?>'
    f"<record><leader>{LEADER}</leader>"
    '<controlfield tag="001">000000000</controlfield>'
    '<controlfield tag="005">20260101000000.0</controlfield>'
    '<datafield ind1="1" ind2="0" tag="245">'
    '<subfield code="a">R &amp; D &lt;notes&gt; / שלום</subfield></datafield>'
    '<datafield ind1=" " ind2="0" tag="650"><subfield code="a">Science</subfield>'
    '<subfield code="x">History</subfield><subfield code="x">20th century</subfield>'
    "</datafield>"
    '<datafield ind1=" " ind2="0" tag="650"><subfield code="a">Physics</subfield></datafield>'
    '<datafield ind1="|" ind2=" " tag="LKR"><subfield code="A">local</subfield>'
    '<subfield code="b"/></datafield>'
    "</record>"
)


class FakeClient:
    """Serves one bib on GET and records every call."""

    def __init__(self, body: Optional[Dict[str, Any]] = None):
        self.logger = MagicMock()
        self.body = {"anies": [MARC_XML]} if body is None else body
        self.gets: List[str] = []
        self.puts: List[Dict[str, Any]] = []
        self.put_response = MagicMock(success=True)

    def get(self, endpoint, params=None, **_):
        self.gets.append(endpoint)
        return MagicMock(success=True, json=lambda: self.body)

    def put(self, endpoint, data=None, params=None, content_type=None, **_):
        self.puts.append({"endpoint": endpoint, "data": data,
                          "params": params, "content_type": content_type})
        return self.put_response


def _fields(record: ET.Element) -> list:
    """Every field of a ``<record>`` as plain comparable data, in order."""
    out: list = [("leader", record.findtext("leader"))]
    for elem in record:
        if elem.tag == "controlfield":
            out.append((elem.get("tag"), elem.text))
        elif elem.tag == "datafield":
            out.append((elem.get("tag"), elem.get("ind1"), elem.get("ind2"),
                        [(sf.get("code"), sf.text or "") for sf in elem]))
    return out


def _saved_record(client: FakeClient) -> ET.Element:
    root = ET.fromstring(client.puts[0]["data"])
    assert root.tag == "bib"
    return root.find("record")


class TestGetRecordMarc:
    def test_returns_pymarc_record_with_all_content(self):
        pymarc = pytest.importorskip("pymarc")
        client = FakeClient()

        record = BibliographicRecords(client).get_record_marc(MMS_ID)

        assert isinstance(record, pymarc.Record)
        assert client.gets == [f"almaws/v1/bibs/{MMS_ID}"]
        assert str(record.leader) == LEADER
        assert record["001"].data == "000000000"
        assert record["245"]["a"] == "R & D <notes> / שלום"
        assert tuple(record["245"].indicators) == ("1", "0")
        assert [f["a"] for f in record.get_fields("650")] == ["Science", "Physics"]
        assert record.get_fields("650")[0].get_subfields("x") == ["History", "20th century"]

    @pytest.mark.parametrize("body", [{}, {"anies": []}, {"anies": [""]}, {"anies": None}])
    def test_record_without_marc_raises(self, body):
        pytest.importorskip("pymarc")
        with pytest.raises(AlmaAPIError, match="No MARC XML"):
            BibliographicRecords(FakeClient(body)).get_record_marc(MMS_ID)

    @pytest.mark.parametrize("marc_xml", [
        "<record><leader>",                           # not XML
        "<record><leader>too short</leader></record>",  # bad leader
    ])
    def test_unreadable_marc_raises_validation_error(self, marc_xml):
        pytest.importorskip("pymarc")
        client = FakeClient({"anies": [marc_xml]})
        with pytest.raises(AlmaValidationError):
            BibliographicRecords(client).get_record_marc(MMS_ID)

    def test_empty_mms_id_raises(self):
        with pytest.raises(AlmaValidationError):
            BibliographicRecords(FakeClient()).get_record_marc("")


class TestUpdateRecordMarc:
    def test_untouched_record_is_saved_exactly_as_fetched(self):
        pytest.importorskip("pymarc")
        client = FakeClient()
        bibs = BibliographicRecords(client)

        bibs.update_record_marc(MMS_ID, bibs.get_record_marc(MMS_ID))

        assert _fields(_saved_record(client)) == _fields(ET.fromstring(MARC_XML))

    def test_several_edits_are_saved_in_one_put(self):
        pymarc = pytest.importorskip("pymarc")
        client = FakeClient()
        bibs = BibliographicRecords(client)

        record = bibs.get_record_marc(MMS_ID)
        record["245"]["a"] = "New & improved"
        record.add_ordered_field(pymarc.Field(
            tag="594", indicators=["0", "0"],
            subfields=[pymarc.Subfield(code="a", value="note\x01")]))
        record.remove_field(record.get_fields("650")[1])
        response = bibs.update_record_marc(MMS_ID, record)

        assert response is client.put_response
        assert len(client.puts) == 1
        put = client.puts[0]
        assert put["endpoint"] == f"almaws/v1/bibs/{MMS_ID}"
        assert put["content_type"] == "application/xml"
        assert "&amp;amp;" not in put["data"]
        saved = _fields(_saved_record(client))
        assert ("245", "1", "0", [("a", "New & improved")]) in saved
        assert ("594", "0", "0", [("a", "note")]) in saved  # control char dropped
        assert [f[3][0][1] for f in saved if f[0] == "650"] == ["Science"]

    def test_control_field_added_last_is_sent_before_data_fields(self):
        pymarc = pytest.importorskip("pymarc")
        client = FakeClient()
        bibs = BibliographicRecords(client)
        record = bibs.get_record_marc(MMS_ID)
        record.add_field(pymarc.Field(tag="008", data="260101"))

        bibs.update_record_marc(MMS_ID, record)

        assert [f[0] for f in _fields(_saved_record(client))][:4] == [
            "leader", "001", "005", "008"]

    def test_save_options_default_like_update_record_and_pass_through(self):
        pytest.importorskip("pymarc")
        client = FakeClient()
        bibs = BibliographicRecords(client)
        record = bibs.get_record_marc(MMS_ID)

        bibs.update_record_marc(MMS_ID, record)
        bibs.update_record_marc(MMS_ID, record, validate=False, override_warning=False,
                                override_lock=False, stale_version_check=True)

        assert client.puts[0]["params"] == {
            "validate": "true", "override_warning": "true",
            "override_lock": "true", "stale_version_check": "false"}
        assert client.puts[1]["params"] == {
            "validate": "false", "override_warning": "false",
            "override_lock": "false", "stale_version_check": "true"}

    def test_records_that_cannot_be_saved_are_refused_before_any_put(self):
        pymarc = pytest.importorskip("pymarc")

        def with_field(field):
            record = pymarc.Record()
            record.add_field(field)
            return record

        sub = pymarc.Subfield
        no_data = pymarc.Field(tag="008", data="x")
        no_data.data = None  # set after: pymarc 5.0 turns data=None into "None"
        bad = [
            "<record/>",                                            # not a pymarc record
            pymarc.Record(),                                        # no fields: would wipe the bib
            with_field(pymarc.Field(tag="650")),                    # no subfields
            with_field(no_data),
            with_field(pymarc.Field(tag="65", subfields=[sub("aa", "x")])),
            with_field(pymarc.Field(tag="AB", subfields=[sub("a", "x")])),
            with_field(pymarc.Field(tag="650", indicators=["10", " "],
                                    subfields=[sub("a", "x")])),
        ]
        client = FakeClient()
        for record in bad:
            with pytest.raises(AlmaValidationError):
                BibliographicRecords(client).update_record_marc(MMS_ID, record)
        assert client.puts == []

    def test_empty_mms_id_raises(self):
        with pytest.raises(AlmaValidationError):
            BibliographicRecords(FakeClient()).update_record_marc("", object())


@pytest.mark.parametrize("call", [
    lambda bibs: bibs.get_record_marc(MMS_ID),
    lambda bibs: bibs.update_record_marc(MMS_ID, object()),
])
def test_without_pymarc_raises_import_error_before_any_call(monkeypatch, call):
    monkeypatch.setitem(sys.modules, "pymarc", None)  # makes ``import pymarc`` fail
    client = FakeClient()

    with pytest.raises(ImportError, match=r"pip install almaapitk\[pymarc\]"):
        call(BibliographicRecords(client))

    assert client.gets == [] and client.puts == []
