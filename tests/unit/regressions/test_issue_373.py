"""Regression for #373: the endpoint map (and the Lab's "sends" lines) missed requests
a method makes through a second domain object, so ``receive_and_keep_in_department``,
which receives an item and then scans it in, was listed under the receive address only."""

import json

import pytest

from almaapitk import Acquisitions
from almaapitk.lab.catalog import sent_requests
from scripts.build_endpoint_map import JSON_OUT, MARKDOWN_OUT

RECEIVE = ("POST", "/almaws/v1/acq/po-lines/{}/items/{}")
SCAN_IN = ("POST", "/almaws/v1/bibs/{}/holdings/{}/items/{}")
SCAN_IN_PATH = "/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}"
METHOD = "Acquisitions.receive_and_keep_in_department"


class BibliographicRecords:
    """Never called: shares a domain's name so the fakes below read like the library."""


class _Fake:
    """Source the reader reads (never called)."""

    def through_a_variable(self, mms_id):
        bibs = BibliographicRecords(self.client)
        return bibs.get_record(mms_id)

    def directly(self, mms_id):
        return BibliographicRecords(self.client).get_record(mms_id)

    def through_the_client(self, mms_id):
        return self.client.bibs.get_record(mms_id)

    def in_a_helper(self, mms_id):
        return self.directly(mms_id)

    def reused_name(self, mms_id, other):
        bibs = BibliographicRecords(self.client)
        bibs = other
        return bibs.get_record(mms_id)

    def not_a_domain(self, mms_id):
        return Unknown(self.client).get_record(mms_id)  # noqa: F821


def _sent(cls, method):
    return {(r.verb, r.template) for r in sent_requests(cls, method)}


def test_receive_and_keep_shows_both_writes():
    assert {RECEIVE, SCAN_IN} <= _sent(Acquisitions, "receive_and_keep_in_department")


@pytest.mark.parametrize(
    "method", ["through_a_variable", "directly", "through_the_client", "in_a_helper"])
def test_calls_through_a_second_domain_are_followed(method):
    assert ("GET", "/almaws/v1/bibs/{}") in _sent(_Fake, method)


@pytest.mark.parametrize("method", ["reused_name", "not_a_domain"])
def test_what_cannot_be_read_is_left_out(method):
    assert _sent(_Fake, method) == set()


def test_committed_map_lists_the_scan_in():
    ops = json.loads(JSON_OUT.read_text(encoding="utf-8"))["operations"]
    (row,) = [o for o in ops if o["verb"] == "POST" and o["path"] == SCAN_IN_PATH]
    assert METHOD in row["methods"]
    (line,) = [x for x in MARKDOWN_OUT.read_text(encoding="utf-8").splitlines()
               if x.startswith(f"| POST | `{SCAN_IN_PATH}` |")]
    assert f"`{METHOD}`" in line
