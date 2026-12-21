"""Unit tests for ResourceSharing partner operations (issue #74).

Covers list_partners / get_partner / create_partner / update_partner /
delete_partner against a mocked AlmaAPIClient: the URL, verb, params and
body sent, the return shape, input validation (including the
partner-type-specific mandatory fields), and that Alma errors propagate.

No real Alma calls. R9: every value is a synthetic placeholder.
"""

from __future__ import annotations

import copy
from typing import Any, Dict
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAPIError, AlmaValidationError, ResourceSharing
from almaapitk.client.AlmaAPIClient import AlmaResponse
from almaapitk.domains.resource_sharing import PARTNER_PROFILE_REQUIREMENTS

_CODE = "EXAMPLE_PARTNER"


def _response(body: Dict[str, Any], status: int = 200) -> MagicMock:
    resp = MagicMock(spec=AlmaResponse)
    resp.data = body
    resp.json.return_value = body
    resp.status_code = status
    resp.success = 200 <= status < 300
    return resp


@pytest.fixture
def client() -> MagicMock:
    c = MagicMock()
    c.get_environment.return_value = "SANDBOX"
    return c


@pytest.fixture
def rs(client) -> ResourceSharing:
    return ResourceSharing(client)


def _partner(profile_type: str = "EMAIL", **details_overrides) -> Dict[str, Any]:
    profiles = {
        "EMAIL": {"email_details": {"email": "ill@example.org"}},
        "ISO_18626": {"iso_18626_details": {"ill_server": "ill.example.org",
                                            "iso_symbol": "XX-EXAMPLE"}},
        "ISO": {"iso_details": {"ill_server": "ill.example.org", "ill_port": 0,
                                "iso_symbol": "XX-EXAMPLE"}},
        "SLNP": {},
    }
    details = {
        "code": _CODE,
        "name": "Example partner library",
        "status": "ACTIVE",
        "system_type": {"value": "ALMA", "desc": "Alma"},
        "avg_supply_time": 4,
        "profile_details": {"profile_type": profile_type, **profiles.get(profile_type, {})},
    }
    details.update(details_overrides)
    return {"partner_details": details, "contact_info": {}}


# ---------------------------------------------------------------- list


class TestListPartners:
    def test_default_paging_no_status(self, rs, client):
        client.get.return_value = _response(
            {"partner": [{"partner_details": {"code": "A"}}], "total_record_count": 1})
        result = rs.list_partners()
        client.get.assert_called_once_with(
            "almaws/v1/partners", params={"limit": 10, "offset": 0})
        assert result == [{"partner_details": {"code": "A"}}]

    def test_status_is_normalised_and_sent(self, rs, client):
        client.get.return_value = _response({"partner": [], "total_record_count": 0})
        rs.list_partners(status=" inactive ", limit=100, offset=20)
        client.get.assert_called_once_with(
            "almaws/v1/partners",
            params={"status": "INACTIVE", "limit": 100, "offset": 20})

    def test_empty_answer_gives_empty_list(self, rs, client):
        client.get.return_value = _response({"total_record_count": 0})
        assert rs.list_partners() == []

    def test_single_partner_dict_is_wrapped(self, rs, client):
        client.get.return_value = _response({"partner": {"partner_details": {"code": "A"}}})
        assert rs.list_partners() == [{"partner_details": {"code": "A"}}]

    def test_no_free_text_or_type_filter(self):
        import inspect
        params = set(inspect.signature(ResourceSharing.list_partners).parameters)
        assert params == {"self", "status", "limit", "offset"}

    @pytest.mark.parametrize("kwargs", [
        {"status": "PENDING"}, {"status": ""}, {"status": 1},
        {"limit": 101}, {"limit": -1}, {"limit": "10"}, {"limit": True},
        {"offset": -1}, {"offset": 1.5},
    ])
    def test_bad_input_raises_before_call(self, rs, client, kwargs):
        with pytest.raises(AlmaValidationError):
            rs.list_partners(**kwargs)
        client.get.assert_not_called()

    def test_alma_error_propagates(self, rs, client):
        client.get.side_effect = AlmaAPIError("General error", status_code=400)
        with pytest.raises(AlmaAPIError):
            rs.list_partners()


# ---------------------------------------------------------------- get


class TestGetPartner:
    def test_returns_partner_dict(self, rs, client):
        body = _partner()
        client.get.return_value = _response(body)
        assert rs.get_partner(_CODE) == body
        client.get.assert_called_once_with(f"almaws/v1/partners/{_CODE}")

    def test_code_is_stripped(self, rs, client):
        client.get.return_value = _response({})
        rs.get_partner(f"  {_CODE} ")
        client.get.assert_called_once_with(f"almaws/v1/partners/{_CODE}")

    @pytest.mark.parametrize("bad", ["", "   ", None, 5])
    def test_empty_code_raises(self, rs, client, bad):
        with pytest.raises(AlmaValidationError):
            rs.get_partner(bad)
        client.get.assert_not_called()

    def test_not_found_propagates(self, rs, client):
        client.get.side_effect = AlmaAPIError("Partner not found.", status_code=400)
        with pytest.raises(AlmaAPIError):
            rs.get_partner(_CODE)


# ---------------------------------------------------------------- create


class TestCreatePartner:
    @pytest.mark.parametrize("profile_type", ["EMAIL", "ISO_18626", "ISO", "SLNP"])
    def test_posts_body_and_returns_response(self, rs, client, profile_type):
        body = _partner(profile_type)
        resp = _response(body)
        client.post.return_value = resp
        assert rs.create_partner(body) is resp
        client.post.assert_called_once_with("almaws/v1/partners", data=body)

    def test_wrapped_codes_are_accepted(self, rs, client):
        body = _partner(status={"value": "INACTIVE"})
        body["partner_details"]["profile_details"]["profile_type"] = {"value": "EMAIL"}
        client.post.return_value = _response(body)
        rs.create_partner(body)
        client.post.assert_called_once()

    @pytest.mark.parametrize("bad", [None, {}, [], "x", {"contact_info": {}},
                                     {"partner_details": {}}])
    def test_not_a_partner_object(self, rs, client, bad):
        with pytest.raises(AlmaValidationError):
            rs.create_partner(bad)
        client.post.assert_not_called()

    @pytest.mark.parametrize("field", ["code", "name", "status", "system_type",
                                       "avg_supply_time"])
    def test_common_field_missing(self, rs, client, field):
        body = _partner()
        del body["partner_details"][field]
        with pytest.raises(AlmaValidationError, match=f"partner_details.{field}"):
            rs.create_partner(body)
        client.post.assert_not_called()

    def test_blank_code_and_wrapper_without_value(self, rs, client):
        body = _partner(code="  ", system_type={"desc": "Alma"})
        with pytest.raises(AlmaValidationError) as exc:
            rs.create_partner(body)
        assert "partner_details.code" in str(exc.value)
        assert "partner_details.system_type" in str(exc.value)

    def test_bad_status_and_supply_time(self, rs, client):
        body = _partner(status="PENDING", avg_supply_time="soon")
        with pytest.raises(AlmaValidationError) as exc:
            rs.create_partner(body)
        assert "status must be one of" in str(exc.value)
        assert "avg_supply_time" in str(exc.value)

    def test_profile_type_missing_or_unknown(self, rs, client):
        body = _partner()
        del body["partner_details"]["profile_details"]
        with pytest.raises(AlmaValidationError, match="profile_type is mandatory"):
            rs.create_partner(body)
        body = _partner("CARRIER_PIGEON")
        with pytest.raises(AlmaValidationError, match="profile_type must be one of"):
            rs.create_partner(body)
        client.post.assert_not_called()

    def test_type_specific_block_missing(self, rs, client):
        body = _partner("ISO_18626")
        del body["partner_details"]["profile_details"]["iso_18626_details"]
        with pytest.raises(AlmaValidationError,
                           match="iso_18626_details is mandatory for profile_type ISO_18626"):
            rs.create_partner(body)
        client.post.assert_not_called()

    def test_type_specific_field_missing(self, rs, client):
        body = _partner("ISO_18626")
        del body["partner_details"]["profile_details"]["iso_18626_details"]["iso_symbol"]
        with pytest.raises(AlmaValidationError,
                           match="iso_18626_details.iso_symbol is mandatory"):
            rs.create_partner(body)
        client.post.assert_not_called()

    def test_email_partner_needs_email(self, rs, client):
        body = _partner("EMAIL")
        body["partner_details"]["profile_details"]["email_details"] = {"email": ""}
        with pytest.raises(AlmaValidationError, match="email_details.email"):
            rs.create_partner(body)

    def test_every_profile_type_with_block_requires_it(self, rs, client):
        for profile_type, (block, _fields) in PARTNER_PROFILE_REQUIREMENTS.items():
            body = _partner("SLNP")
            body["partner_details"]["profile_details"] = {"profile_type": profile_type}
            if block is None:
                client.post.return_value = _response(body)
                rs.create_partner(body)
            else:
                with pytest.raises(AlmaValidationError, match=block):
                    rs.create_partner(body)

    def test_all_errors_reported_together(self, rs, client):
        body = {"partner_details": {"code": _CODE}}
        with pytest.raises(AlmaValidationError) as exc:
            rs.create_partner(body)
        msg = str(exc.value)
        for field in ("name", "status", "system_type", "avg_supply_time", "profile_type"):
            assert field in msg

    def test_alma_error_propagates(self, rs, client):
        client.post.side_effect = AlmaAPIError("Partner already exists.", status_code=400)
        with pytest.raises(AlmaAPIError):
            rs.create_partner(_partner())


# ---------------------------------------------------------------- update


class TestUpdatePartner:
    def test_puts_body_and_returns_response(self, rs, client):
        body = _partner("ISO_18626")
        resp = _response(body)
        client.put.return_value = resp
        assert rs.update_partner(_CODE, body) is resp
        client.put.assert_called_once_with(f"almaws/v1/partners/{_CODE}", data=body)

    def test_body_is_not_mutated(self, rs, client):
        body = _partner()
        before = copy.deepcopy(body)
        client.put.return_value = _response(body)
        rs.update_partner(_CODE, body)
        assert body == before

    def test_code_mismatch_raises(self, rs, client):
        body = _partner(code="OTHER_PARTNER")
        with pytest.raises(AlmaValidationError, match="must match the partner_code"):
            rs.update_partner(_CODE, body)
        client.put.assert_not_called()

    @pytest.mark.parametrize("bad", ["", " ", None])
    def test_empty_code_raises(self, rs, client, bad):
        with pytest.raises(AlmaValidationError, match="partner_code"):
            rs.update_partner(bad, _partner())
        client.put.assert_not_called()

    def test_type_specific_field_missing(self, rs, client):
        body = _partner("ISO")
        body["partner_details"]["profile_details"]["iso_details"]["ill_port"] = None
        with pytest.raises(AlmaValidationError, match="iso_details.ill_port"):
            rs.update_partner(_CODE, body)
        client.put.assert_not_called()

    def test_alma_error_propagates(self, rs, client):
        client.put.side_effect = AlmaAPIError("Partner not found.", status_code=400)
        with pytest.raises(AlmaAPIError):
            rs.update_partner(_CODE, _partner())


# ---------------------------------------------------------------- delete


class TestDeletePartner:
    def test_deletes_and_returns_response(self, rs, client):
        resp = _response({}, status=204)
        client.delete.return_value = resp
        assert rs.delete_partner(_CODE) is resp
        client.delete.assert_called_once_with(f"almaws/v1/partners/{_CODE}")

    @pytest.mark.parametrize("bad", ["", "  ", None, 0])
    def test_empty_code_raises(self, rs, client, bad):
        with pytest.raises(AlmaValidationError):
            rs.delete_partner(bad)
        client.delete.assert_not_called()

    def test_alma_error_propagates(self, rs, client):
        client.delete.side_effect = AlmaAPIError("Identifier not found.", status_code=400)
        with pytest.raises(AlmaAPIError):
            rs.delete_partner(_CODE)
