"""Area accessors on ``AlmaAPIClient``: ``client.acq``, ``client.users``, … (issue #15)."""

from unittest.mock import patch

import pytest

from almaapitk import (
    Acquisitions,
    AlmaAPIClient,
    Analytics,
    BibliographicRecords,
    Configuration,
    CredentialError,
    Users,
)

ACCESSORS = {
    "acq": Acquisitions,
    "bibs": BibliographicRecords,
    "users": Users,
    "analytics": Analytics,
    "conf": Configuration,
}

# One read per area: accessor, method, arguments, Alma's JSON answer.
READS = [
    ("acq", "get_invoice", ("<invoice_id>",), {"id": "<invoice_id>"}),
    ("bibs", "get_record", ("990000000000000000",), {"mms_id": "990000000000000000"}),
    ("users", "get_user", ("<user_primary_id>",), {"primary_id": "<user_primary_id>"}),
    ("conf", "list_libraries", (), {"library": [{"code": "<library_code>"}]}),
]


class _FakeHTTPResponse:
    """The parts of ``requests.Response`` the client reads."""

    status_code = 200
    ok = True
    headers = {"content-type": "application/json"}
    text = ""
    content = b""

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", "sandbox-test-key")
    monkeypatch.setenv("ALMA_PROD_API_KEY", "production-test-key")
    with AlmaAPIClient("SANDBOX") as alma:
        yield alma


@pytest.mark.parametrize("name, domain_class", ACCESSORS.items())
def test_accessor_gives_the_area_object_bound_to_this_client(client, name, domain_class):
    area = getattr(client, name)

    assert type(area) is domain_class
    assert area.client is client


@pytest.mark.parametrize("name", ACCESSORS)
def test_repeated_access_returns_the_same_object(client, name):
    assert getattr(client, name) is getattr(client, name)


def test_area_object_is_created_only_on_first_use(client):
    with patch("almaapitk.domains.users.Users.__init__", return_value=None) as init:
        client.acq
        init.assert_not_called()
        client.users
        client.users
        init.assert_called_once_with(client)


def test_two_clients_do_not_share_area_objects(client):
    with AlmaAPIClient("SANDBOX") as other:
        assert other.users is not client.users
        assert other.users.client is other


@pytest.mark.parametrize("name, method, args, body", READS)
def test_both_styles_send_the_same_request_and_return_the_same_data(
    client, name, method, args, body
):
    def call(area):
        with patch.object(
            client._session, "request", return_value=_FakeHTTPResponse(body)
        ) as request:
            result = getattr(area, method)(*args)
        return getattr(result, "data", result), request.call_args_list

    new_data, new_requests = call(getattr(client, name))
    old_data, old_requests = call(ACCESSORS[name](client))

    assert new_data == old_data
    assert new_requests == old_requests
    assert len(new_requests) == 1


def test_both_styles_return_the_same_analytics_headers(client):
    xml = (
        '<report><QueryResult><ResultXml><rowset><xsd:schema '
        'xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
        'xmlns:saw-sql="urn:saw-sql"><xsd:element name="Column0" '
        'saw-sql:columnHeading="Title"/></xsd:schema></rowset></ResultXml>'
        "</QueryResult></report>"
    )
    response = _FakeHTTPResponse({"anies": [xml]})
    with patch.object(client._session, "request", return_value=response):
        new = client.analytics.get_report_headers("/shared/<report>")
        old = Analytics(client).get_report_headers("/shared/<report>")

    assert new == old == ["Title"]


def test_switching_environment_gives_area_objects_for_the_new_one(client):
    """Area objects copy the environment (log labels) when created, so one kept
    across a switch would log production work as SANDBOX."""
    assert client.users.environment == "SANDBOX"

    client.switch_environment("PRODUCTION")

    assert client.users.environment == "PRODUCTION"
    assert client.users is client.users


def test_failed_environment_switch_keeps_the_area_objects(client, monkeypatch):
    users = client.users
    monkeypatch.delenv("ALMA_PROD_API_KEY")

    with pytest.raises(CredentialError):
        client.switch_environment("PRODUCTION")

    assert client.users is users
