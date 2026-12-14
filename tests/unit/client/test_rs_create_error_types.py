"""Typed exceptions for resource-sharing create outcomes (issue #198).

A borrowing-request create (``POST /almaws/v1/users/{user_id}/
resource-sharing-requests``) fails with a small set of Alma error codes that
a caller needs to tell apart. Each is mapped to its own ``AlmaAPIError``
subclass, under the common parent ``AlmaRSRequestError``, so callers branch
on type instead of parsing ``alma_code`` or message strings.

The codes are only published (or observed) on that surface, so the mapping
is scoped to it: the same code on any other endpoint stays a plain
``AlmaAPIError``.
"""

import os
import unittest
from unittest.mock import MagicMock, patch

import requests

import almaapitk
from almaapitk import AlmaAPIClient
from almaapitk.client.AlmaAPIClient import (
    AlmaAPIError,
    AlmaAuthenticationError,
    AlmaRateLimitError,
    AlmaServerError,
)

RS_URL = (
    "https://api-eu.hosted.exlibrisgroup.com/almaws/v1/users/"
    "tau000000/resource-sharing-requests"
)
OTHER_URL = "https://api-eu.hosted.exlibrisgroup.com/almaws/v1/acq/invoices"

# code -> public class name
EXPECTED = {
    "402362": "AlmaRSDuplicateRequestError",
    "401604": "AlmaRSAvailabilityWarningError",
    "401929": "AlmaRSInvalidPickupLocationError",
    "401930": "AlmaRSMissingArticleFieldsError",
    "401768": "AlmaRSPatronNotAffiliatedError",
}


def _payload(code: str, message: str = "synthetic error") -> dict:
    return {
        "errorsExist": True,
        "errorList": {
            "error": [
                {
                    "errorCode": code,
                    "errorMessage": message,
                    "trackingId": "test-tracking-id",
                }
            ]
        },
    }


def _response(status_code: int, body: dict) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.ok = status_code < 400
    resp.headers = {"content-type": "application/json"}
    resp.text = ""
    resp.json.return_value = body
    return resp


class _Base(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(
            os.environ, {"ALMA_SB_API_KEY": "test-sandbox-key"}, clear=False
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = AlmaAPIClient("SANDBOX")


class TestPublicSurface(unittest.TestCase):
    def test_classes_exported_and_subclass_alma_api_error(self):
        parent = getattr(almaapitk, "AlmaRSRequestError")
        self.assertIn("AlmaRSRequestError", almaapitk.__all__)
        self.assertTrue(issubclass(parent, AlmaAPIError))
        for name in EXPECTED.values():
            with self.subTest(name=name):
                self.assertIn(name, almaapitk.__all__)
                cls = getattr(almaapitk, name)
                self.assertTrue(issubclass(cls, parent))
                self.assertTrue(issubclass(cls, AlmaAPIError))

    def test_each_code_has_a_distinct_class(self):
        classes = {getattr(almaapitk, n) for n in EXPECTED.values()}
        self.assertEqual(len(classes), len(EXPECTED))


class TestClassifyOnRsSurface(_Base):
    def test_each_code_maps_to_its_class(self):
        for code, name in EXPECTED.items():
            with self.subTest(code=code):
                self.assertIs(
                    self.client._classify_error(400, code, RS_URL),
                    getattr(almaapitk, name),
                )

    def test_url_less_call_still_maps(self):
        # Legacy callers of _classify_error pass no URL.
        for code, name in EXPECTED.items():
            with self.subTest(code=code):
                self.assertIs(
                    self.client._classify_error(400, code),
                    getattr(almaapitk, name),
                )

    def test_other_surface_gets_base_class(self):
        for code in EXPECTED:
            with self.subTest(code=code):
                self.assertIs(
                    self.client._classify_error(400, code, OTHER_URL),
                    AlmaAPIError,
                )

    def test_operational_statuses_still_win(self):
        # Issue #205 precedence: 401/429/5xx outrank a body code.
        for code in EXPECTED:
            with self.subTest(code=code):
                self.assertIs(
                    self.client._classify_error(401, code, RS_URL),
                    AlmaAuthenticationError,
                )
                self.assertIs(
                    self.client._classify_error(429, code, RS_URL),
                    AlmaRateLimitError,
                )
                self.assertIs(
                    self.client._classify_error(503, code, RS_URL),
                    AlmaServerError,
                )


class TestRaisedThroughClient(_Base):
    def test_post_to_rs_surface_raises_typed_error(self):
        for code, name in EXPECTED.items():
            with self.subTest(code=code):
                resp = _response(400, _payload(code, f"error {code}"))
                resp.url = RS_URL
                with patch.object(
                    self.client._session, "request", return_value=resp
                ):
                    with self.assertRaises(getattr(almaapitk, name)) as ctx:
                        self.client.post(
                            "almaws/v1/users/tau000000/resource-sharing-requests",
                            data={"title": "x"},
                        )
                exc = ctx.exception
                self.assertIsInstance(exc, almaapitk.AlmaRSRequestError)
                self.assertEqual(exc.alma_code, code)
                self.assertEqual(exc.status_code, 400)
                self.assertEqual(exc.tracking_id, "test-tracking-id")


if __name__ == "__main__":
    unittest.main()
