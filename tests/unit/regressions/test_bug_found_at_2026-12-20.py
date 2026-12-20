"""R10 regression: pymarc fields without exactly two indicators (PR #312).

pymarc 5.0/5.1 keep ``Field.indicators`` as a plain list: empty when the caller
gave none, and of any length otherwise. ``create_record_from_pymarc`` crashed
with ``IndexError`` on the empty list. An empty list means two blanks; any other
wrong length must be refused, never replaced by blanks.

Newer pymarc cannot build such fields, so a stand-in module with the 5.0 field
shape is used. The tests therefore also run where pymarc is not installed.
"""

import sys
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaValidationError
from almaapitk.domains.bibs import BibliographicRecords


class _Record:
    """The parts of a pymarc 5.0 ``Record`` the library reads."""

    def __init__(self, indicators):
        self.leader = "00000nam a2200000 a 4500"
        self.fields = [SimpleNamespace(
            tag="245", indicators=indicators, is_control_field=lambda: False,
            subfields=[SimpleNamespace(code="a", value="Title")])]


@pytest.fixture
def bibs(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymarc", SimpleNamespace(Record=_Record))
    return BibliographicRecords(MagicMock())


def test_create_with_omitted_indicators_sends_blanks(bibs):
    response = bibs.create_record_from_pymarc(_Record([]))

    assert response is bibs.client.post.return_value
    bibs.client.post.assert_called_once()
    field = ET.fromstring(bibs.client.post.call_args.kwargs["data"]).find(".//datafield")
    assert (field.get("ind1"), field.get("ind2")) == (" ", " ")


@pytest.mark.parametrize("indicators", [["1"], ["1", "0", "2"]])
def test_wrong_number_of_indicators_is_refused_before_sending(bibs, indicators):
    with pytest.raises(AlmaValidationError, match="245.*indicators"):
        bibs.create_record_from_pymarc(_Record(indicators))
    with pytest.raises(AlmaValidationError, match="245.*indicators"):
        bibs.update_record_marc("<mms_id>", _Record(indicators))

    bibs.client.post.assert_not_called()
    bibs.client.put.assert_not_called()
