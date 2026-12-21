"""R10 regressions for issue #74 partner operations (found in PR #334 review).

1. Partner codes were put into URLs unencoded: deleting ``ABC#1`` sent
   ``DELETE .../partners/ABC#1``, which reaches Alma as ``ABC`` (the ``#``
   starts a URL fragment). Codes must be encoded as one path segment.
2. A numeric or boolean ``partner_details.code`` passed the mandatory check
   and skipped the update's code-match check. The code must be a non-empty
   string.
3. A list as ``profile_type`` raised ``TypeError`` (unhashable) instead of
   ``AlmaValidationError``.

No real Alma calls; values are synthetic placeholders (R9).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaValidationError, ResourceSharing


@pytest.fixture
def client() -> MagicMock:
    c = MagicMock()
    c.get_environment.return_value = "SANDBOX"
    return c


@pytest.fixture
def rs(client) -> ResourceSharing:
    return ResourceSharing(client)


def _partner(code="ABC#1", **overrides):
    details = {
        "code": code,
        "name": "Example partner library",
        "status": "ACTIVE",
        "system_type": {"value": "ALMA"},
        "avg_supply_time": 4,
        "profile_details": {"profile_type": "SLNP"},
    }
    details.update(overrides)
    return {"partner_details": details}


@pytest.mark.parametrize("code, encoded", [
    ("ABC#1", "ABC%231"),
    ("A/B", "A%2FB"),
    ("A?x=1", "A%3Fx%3D1"),
    ("A B", "A%20B"),
])
def test_codes_are_encoded_as_one_path_segment(rs, client, code, encoded):
    url = f"almaws/v1/partners/{encoded}"
    rs.get_partner(code)
    client.get.assert_called_once_with(url)
    rs.update_partner(code, _partner(code=code))
    assert client.put.call_args.args[0] == url
    rs.delete_partner(code)
    client.delete.assert_called_once_with(url)


@pytest.mark.parametrize("bad_code", [123, 0, True, False, ["ABC"], {"value": "ABC"}])
def test_non_string_body_code_rejected_on_create(rs, client, bad_code):
    with pytest.raises(AlmaValidationError, match="partner_details.code"):
        rs.create_partner(_partner(code=bad_code))
    client.post.assert_not_called()


@pytest.mark.parametrize("bad_code", [123, True, ["ABC"]])
def test_non_string_body_code_rejected_on_update(rs, client, bad_code):
    with pytest.raises(AlmaValidationError, match="partner_details.code"):
        rs.update_partner("ABC", _partner(code=bad_code))
    client.put.assert_not_called()


@pytest.mark.parametrize("bad_type", [["EMAIL"], {"value": ["EMAIL"]}, 7, True])
def test_malformed_profile_type_raises_validation_error(rs, client, bad_type):
    body = _partner(code="ABC")
    body["partner_details"]["profile_details"]["profile_type"] = bad_type
    with pytest.raises(AlmaValidationError, match="profile_type"):
        rs.create_partner(body)
    with pytest.raises(AlmaValidationError, match="profile_type"):
        rs.update_partner("ABC", body)
    client.post.assert_not_called()
    client.put.assert_not_called()


@pytest.mark.parametrize("value", ["ABC#1", "A/B?x=1&y", "plain-CODE_1.~", "קוד שותף", "%41"])
def test_path_segment_matches_urllib_quote(value):
    from urllib.parse import quote

    from almaapitk.domains.resource_sharing import _path_segment

    assert _path_segment(value) == quote(value, safe="")


# --- PR #334 second review -------------------------------------------------
# 4. Codes "." and ".." survived validation and encoding unchanged, so path
#    normalisation could turn DELETE .../partners/.. into a call on the
#    partners collection or its parent.
# 5. update_partner("ABC", body with code " ABC ") passed the stripped
#    comparison but sent the padded code to Alma.


@pytest.mark.parametrize("dot_code", [".", "..", " .. ", " . "])
def test_dot_codes_rejected_before_any_call(rs, client, dot_code):
    with pytest.raises(AlmaValidationError, match="partner_code"):
        rs.get_partner(dot_code)
    with pytest.raises(AlmaValidationError, match="partner_code"):
        rs.delete_partner(dot_code)
    with pytest.raises(AlmaValidationError, match="partner_code"):
        rs.update_partner(dot_code, _partner(code=dot_code.strip()))
    client.get.assert_not_called()
    client.put.assert_not_called()
    client.delete.assert_not_called()


@pytest.mark.parametrize("dot_code", [".", ".."])
def test_dot_codes_rejected_in_create_body(rs, client, dot_code):
    with pytest.raises(AlmaValidationError, match="partner_details.code"):
        rs.create_partner(_partner(code=dot_code))
    client.post.assert_not_called()


@pytest.mark.parametrize("padded", [" ABC ", "ABC ", " ABC", "ABC\n"])
def test_padded_body_code_rejected_on_update(rs, client, padded):
    with pytest.raises(AlmaValidationError, match="partner_details.code"):
        rs.update_partner("ABC", _partner(code=padded))
    client.put.assert_not_called()


@pytest.mark.parametrize("padded", [" ABC ", "ABC\t"])
def test_padded_body_code_rejected_on_create(rs, client, padded):
    with pytest.raises(AlmaValidationError, match="partner_details.code"):
        rs.create_partner(_partner(code=padded))
    client.post.assert_not_called()


def test_update_sends_exactly_the_matching_code(rs, client):
    body = _partner(code="ABC")
    rs.update_partner(" ABC ", body)
    client.put.assert_called_once_with("almaws/v1/partners/ABC", data=body)
    assert body["partner_details"]["code"] == "ABC"
