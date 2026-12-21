"""Regression for #342: the Lab's code reader missed Alma addresses built by a
helper method (``ResourceSharing._partner_endpoint``), so the partner methods
showed no endpoint."""

import pytest

from almaapitk.domains.resource_sharing import ResourceSharing
from almaapitk.lab.catalog import sent_requests

PARTNER = "/almaws/v1/partners/{}"


@pytest.mark.parametrize(
    "method, verb",
    [("get_partner", "GET"), ("update_partner", "PUT"), ("delete_partner", "DELETE")],
)
def test_partner_methods_show_their_address(method, verb):
    sent = {(r.verb, r.template) for r in sent_requests(ResourceSharing, method)}
    assert (verb, PARTNER) in sent
