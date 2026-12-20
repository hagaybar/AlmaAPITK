"""Live SANDBOX round trip for get_record_marc / update_record_marc (issue #19).

Creates a throwaway bib from synthetic data, changes two fields in one save,
fetches it again and checks the result. Also checks that a save with
``stale_version_check=True`` is refused once the stored record has changed.

STATE-CHANGING: the bib is deleted in a ``finally``. No operator-supplied
identifiers are used, so there is nothing to load or redact (R9).
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET

import pytest

from almaapitk import AlmaAPIClient, AlmaAPIError
from almaapitk.domains.bibs import BibliographicRecords

pymarc = pytest.importorskip("pymarc")

_SPEC = {
    "leader": "00000nam a2200000 a 4500",
    "fields": [
        {"tag": "008", "data": "230101s2023    xx            000 0 eng d"},
        {"tag": "245", "ind1": "1", "ind2": "0",
         "subfields": [["a", "AlmaAPITK pymarc round trip"]]},
        {"tag": "650", "ind1": " ", "ind2": "0",
         "subfields": [["a", "Physics"], ["x", "History"], ["x", "20th century"]]},
        {"tag": "650", "ind1": " ", "ind2": "0", "subfields": [["a", "Cosmology"]]},
    ],
}


def _data_fields(record) -> list:
    return [(f.tag, tuple(f.indicators), [tuple(s) for s in f.subfields])
            for f in record.fields if not f.control_field]


def test_two_fields_changed_in_one_save():
    if os.environ.get("ALMA_PROD_API_KEY"):
        pytest.fail("R8: ALMA_PROD_API_KEY is set; run `unset ALMA_PROD_API_KEY` and retry")
    if not os.environ.get("ALMA_SB_API_KEY"):
        pytest.skip("ALMA_SB_API_KEY not set; live SANDBOX credentials required")

    bibs = BibliographicRecords(AlmaAPIClient("SANDBOX"))
    created = bibs.create_record_from_fields(_SPEC, override_warning=True)
    mms_id = ET.fromstring(created.text()).findtext("mms_id")
    assert mms_id
    try:
        record = bibs.get_record_marc(mms_id)
        record["245"]["a"] = "Edited & saved <once> / שלום"
        record.add_ordered_field(pymarc.Field(
            tag="594", indicators=[" ", " "],
            subfields=[pymarc.Subfield(code="a", value="local note")]))
        expected = _data_fields(record)

        assert bibs.update_record_marc(mms_id, record).success

        fetched = bibs.get_record_marc(mms_id)
        assert _data_fields(fetched) == expected
        assert fetched["008"].data == record["008"].data

        # ``record`` still carries the 005 from before the save above.
        assert record["005"].data != fetched["005"].data
        with pytest.raises(AlmaAPIError):
            bibs.update_record_marc(mms_id, record, stale_version_check=True)
        assert bibs.update_record_marc(mms_id, fetched, stale_version_check=True).success
    finally:
        bibs.delete_record(mms_id)
