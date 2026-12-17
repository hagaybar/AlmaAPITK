"""Tests for the client-side pace limit (issue #8).

``AlmaAPIClient(rate_limit=N)`` keeps a rolling 60-second window of request
times and waits before a request that would exceed N per minute. Off by
default (owner decision, 2026-12-15). ``requests.Session.request`` and the
module's clock and sleep are patched, so no network or real waiting is used.
"""
import logging
from unittest.mock import MagicMock, patch

import pytest
import requests

from almaapitk import AlmaAPIClient, AlmaValidationError

_FAKE_KEY = "fake-rate-limit-key-0000"
_SESSION_REQUEST = "requests.Session.request"
_MODULE = "almaapitk.client.AlmaAPIClient"


def _response():
    resp = MagicMock(spec=requests.Response)
    resp.status_code = 200
    resp.ok = True
    resp.headers = {"content-type": "application/json"}
    resp.text = ""
    resp.json.return_value = {}
    return resp


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", _FAKE_KEY)
    monkeypatch.delenv("ALMA_PROD_API_KEY", raising=False)


class _Clock:
    """A fake monotonic clock that only moves when ``sleep`` is called."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    c = _Clock()
    with patch(f"{_MODULE}._monotonic", c.monotonic), \
            patch(f"{_MODULE}._sleep", c.sleep):
        yield c


def test_off_by_default(clock):
    with AlmaAPIClient("SANDBOX") as client, \
            patch(_SESSION_REQUEST, return_value=_response()):
        assert client.rate_limit is None
        for _ in range(10):
            client.get("almaws/v1/courses")
    assert clock.sleeps == []


def test_limit_of_two_waits_once_on_third_call_and_warns(clock, caplog):
    with AlmaAPIClient("SANDBOX", rate_limit=2) as client, \
            patch(_SESSION_REQUEST, return_value=_response()) as req:
        # The toolkit logger does not propagate to root; listen on it directly.
        client.logger.logger.addHandler(caplog.handler)
        client.get("almaws/v1/courses")
        clock.now += 1.0
        client.get("almaws/v1/courses")
        clock.now += 1.0
        client.get("almaws/v1/courses")
    client.logger.logger.removeHandler(caplog.handler)
    assert req.call_count == 3
    assert len(clock.sleeps) == 1
    # The oldest request was 2s ago, so the window frees up in 58s.
    assert clock.sleeps[0] == pytest.approx(58.0)
    warnings = [r for r in caplog.records
                if r.levelno == logging.WARNING and "Rate limit" in r.getMessage()]
    assert len(warnings) == 1
    record = warnings[0]
    assert record.sleep_seconds == pytest.approx(58.0)
    assert record.rate_limit_per_min == 2
    assert record.window_requests == 2


def test_requests_older_than_a_minute_drop_out_of_window(clock):
    with AlmaAPIClient("SANDBOX", rate_limit=2) as client, \
            patch(_SESSION_REQUEST, return_value=_response()):
        client.get("almaws/v1/courses")
        client.get("almaws/v1/courses")
        clock.now += 60.0
        client.get("almaws/v1/courses")
    assert clock.sleeps == []


def test_value_above_alma_caps_is_not_capped(clock):
    with AlmaAPIClient("SANDBOX", rate_limit=100_000) as client:
        assert client.rate_limit == 100_000


@pytest.mark.parametrize("bad", [0, -1, 1.5, "100", True])
def test_invalid_rate_limit_rejected(bad):
    with pytest.raises(AlmaValidationError):
        AlmaAPIClient("SANDBOX", rate_limit=bad)
