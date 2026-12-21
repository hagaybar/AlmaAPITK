"""Tests for the async client, ``almaapitk.aio.AsyncAlmaAPIClient`` (issue #282).

HTTP is mocked with ``aioresponses`` and the retry sleep is patched, so no
network or real waiting is used. Each test drives its coroutine with
``asyncio.run`` (the project does not use pytest-asyncio).
"""
import asyncio
import re
import subprocess
import sys
import textwrap
from unittest.mock import patch

import pytest
from aioresponses import aioresponses

from almaapitk import (
    AlmaAPIError,
    AlmaAuthenticationError,
    AlmaRateLimitError,
    AlmaResourceNotFoundError,
    AlmaResponse,
    AlmaServerError,
    AlmaTimeoutError,
    AlmaValidationError,
    AsyncAlmaAPIClient,
    CredentialError,
)
from almaapitk.client.AlmaAPIClient import REGION_HOSTS

_FAKE_KEY = "fake-async-key-0000"
_BASE = REGION_HOSTS["EU"]
_BIB = "almaws/v1/bibs/mms_id_placeholder"
_BIB_URL = re.compile(re.escape(f"{_BASE}/{_BIB}") + r"(\?.*)?$")
_JSON = {"content-type": "application/json"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", _FAKE_KEY)
    monkeypatch.delenv("ALMA_PROD_API_KEY", raising=False)


@pytest.fixture
def sleeps():
    """Record retry waits instead of sleeping."""
    recorded = []

    async def fake_sleep(seconds):
        recorded.append(seconds)

    with patch("almaapitk.aio._async_sleep", fake_sleep):
        yield recorded


def _run(coro_fn, **client_kwargs):
    async def runner():
        async with AsyncAlmaAPIClient("SANDBOX", **client_kwargs) as client:
            return await coro_fn(client)
    return asyncio.run(runner())


def _error_body(code="402203", message="Something failed", tracking="E01-TRACK"):
    return {"errorsExist": True, "errorList": {"error": [
        {"errorCode": code, "errorMessage": message, "trackingId": tracking}]}}


def _calls(m, method="GET"):
    return [call for (verb, _url), calls in m.requests.items()
            if verb == method for call in calls]


# --- settings shared with the sync client ---------------------------------

def test_uses_env_key_region_and_headers():
    with aioresponses() as m:
        m.get(_BIB_URL, payload={"mms_id": "1"}, headers=_JSON)
        resp = _run(lambda c: c.get(_BIB))
        (call,) = _calls(m)
    assert isinstance(resp, AlmaResponse)
    assert resp.success and resp.status_code == 200
    assert resp.data == {"mms_id": "1"}
    assert call.kwargs["headers"]["Authorization"] == f"apikey {_FAKE_KEY}"
    assert call.kwargs["headers"]["Accept"] == "application/json"


def test_missing_key_raises_credential_error(monkeypatch):
    monkeypatch.delenv("ALMA_SB_API_KEY")
    with pytest.raises(CredentialError):
        AsyncAlmaAPIClient("SANDBOX")


def test_region_and_host():
    assert AsyncAlmaAPIClient("SANDBOX", region="NA").get_base_url() == REGION_HOSTS["NA"]
    assert AsyncAlmaAPIClient("SANDBOX", host="https://proxy.example").base_url == \
        "https://proxy.example"
    with pytest.raises(AlmaValidationError):
        AsyncAlmaAPIClient("SANDBOX", region="XX")


@pytest.mark.parametrize("kwargs", [
    {"max_retries": -1}, {"backoff_factor": -1}, {"timeout": 0},
])
def test_bad_settings_rejected(kwargs):
    with pytest.raises(AlmaValidationError):
        AsyncAlmaAPIClient("SANDBOX", **kwargs)


def test_repr_hides_key():
    assert _FAKE_KEY not in repr(AsyncAlmaAPIClient("SANDBOX"))


def test_params_encoded_like_requests():
    with aioresponses() as m:
        m.get(_BIB_URL, payload={}, headers=_JSON)
        _run(lambda c: c.get(_BIB, params={"view": "full", "expand": None,
                                            "flag": True, "limit": 10}))
        (url,) = [u for (_v, u) in m.requests]
    assert url.query == {"view": "full", "flag": "True", "limit": "10"}


def test_post_put_delete_send_body_and_verb():
    async def calls(c):
        await c.post(_BIB, data={"a": 1})
        await c.put(_BIB, data="<bib/>", content_type="application/xml")
        await c.delete(_BIB)

    with aioresponses() as m:
        m.post(_BIB_URL, payload={}, headers=_JSON)
        m.put(_BIB_URL, body="<bib/>", headers={"content-type": "application/xml"})
        m.delete(_BIB_URL, status=204)
        _run(calls)
        (post,) = _calls(m, "POST")
        (put,) = _calls(m, "PUT")
        assert len(_calls(m, "DELETE")) == 1
    assert post.kwargs["json"] == {"a": 1}
    assert put.kwargs["data"] == "<bib/>"
    assert put.kwargs["headers"]["Content-Type"] == "application/xml"


def test_many_calls_run_concurrently():
    async def calls(c):
        return await asyncio.gather(*(c.get(_BIB) for _ in range(5)))

    with aioresponses() as m:
        for i in range(5):
            m.get(_BIB_URL, payload={"n": i}, headers=_JSON)
        results = _run(calls)
    assert sorted(r.data["n"] for r in results) == [0, 1, 2, 3, 4]


# --- errors -----------------------------------------------------------------

@pytest.mark.parametrize("status,code,exc", [
    (400, "402203", AlmaAPIError),
    (401, "", AlmaAuthenticationError),
    (404, "", AlmaResourceNotFoundError),
])
def test_error_status_raises_typed_error(status, code, exc):
    with aioresponses() as m:
        m.get(_BIB_URL, status=status, payload=_error_body(code=code), headers=_JSON)
        with pytest.raises(exc) as info:
            _run(lambda c: c.get(_BIB))
    assert info.value.status_code == status
    assert info.value.tracking_id == "E01-TRACK"


def test_closed_client_refuses():
    async def go():
        client = AsyncAlmaAPIClient("SANDBOX")
        await client.close()
        await client.close()  # idempotent
        await client.get(_BIB)

    with pytest.raises(AlmaAPIError, match="closed"):
        asyncio.run(go())


def test_timeout_raises_alma_timeout_error(sleeps):
    with aioresponses() as m:
        m.get(_BIB_URL, exception=asyncio.TimeoutError())
        with pytest.raises(AlmaTimeoutError) as info:
            _run(lambda c: c.get(_BIB))
    assert info.value.request_sent is True
    assert sleeps == []


# --- retry rules --------------------------------------------------------------

def test_429_then_success_honours_retry_after(sleeps):
    with aioresponses() as m:
        m.get(_BIB_URL, status=429, payload=_error_body(), headers={**_JSON, "Retry-After": "3"})
        m.get(_BIB_URL, payload={"ok": True}, headers=_JSON)
        resp = _run(lambda c: c.get(_BIB))
        assert len(_calls(m)) == 2
    assert resp.data == {"ok": True}
    assert sleeps == [3.0]


def test_retry_after_is_capped(sleeps):
    with aioresponses() as m:
        m.get(_BIB_URL, status=429, headers={"Retry-After": "99999"})
        m.get(_BIB_URL, payload={}, headers=_JSON)
        _run(lambda c: c.get(_BIB))
    assert sleeps == [120]


def test_429_without_hint_backs_off_then_raises(sleeps):
    with aioresponses() as m:
        for _ in range(4):
            m.get(_BIB_URL, status=429, payload=_error_body(), headers=_JSON)
        with pytest.raises(AlmaRateLimitError):
            _run(lambda c: c.get(_BIB))
        assert len(_calls(m)) == 4  # first try + 3 retries
    assert sleeps == [1.0, 2.0, 4.0]


def test_server_error_on_get_retried_then_raises(sleeps):
    with aioresponses() as m:
        for _ in range(3):
            m.get(_BIB_URL, status=500, payload=_error_body(), headers=_JSON)
        with pytest.raises(AlmaServerError):
            _run(lambda c: c.get(_BIB), max_retries=2, backoff_factor=0.5)
        assert len(_calls(m)) == 3
    assert sleeps == [0.5, 1.0]


def test_server_error_then_success(sleeps):
    with aioresponses() as m:
        m.get(_BIB_URL, status=503)
        m.get(_BIB_URL, payload={"ok": 1}, headers=_JSON)
        assert _run(lambda c: c.get(_BIB)).data == {"ok": 1}


def test_analytics_500_not_retried(sleeps):
    url = re.compile(re.escape(f"{_BASE}/almaws/v1/analytics/reports") + r".*")
    with aioresponses() as m:
        m.get(url, status=500, payload=_error_body(), headers=_JSON)
        with pytest.raises(AlmaServerError):
            _run(lambda c: c.get("almaws/v1/analytics/reports", params={"path": "/x"}))
        assert len(_calls(m)) == 1
    assert sleeps == []


@pytest.mark.parametrize("verb", ["post", "put", "delete"])
def test_writes_not_retried_by_default(verb, sleeps):
    with aioresponses() as m:
        getattr(m, verb)(_BIB_URL, status=429, payload=_error_body(), headers=_JSON)
        with pytest.raises(AlmaRateLimitError):
            _run(lambda c: getattr(c, verb)(_BIB))
        assert len(_calls(m, verb.upper())) == 1
    assert sleeps == []


def test_write_retry_opt_in_per_call(sleeps):
    with aioresponses() as m:
        m.post(_BIB_URL, status=503)
        m.post(_BIB_URL, payload={"id": "new"}, headers=_JSON)
        resp = _run(lambda c: c.post(_BIB, data={}, retry_writes=True))
    assert resp.data == {"id": "new"}
    assert sleeps == [1.0]


def test_write_retry_opt_in_on_client(sleeps):
    with aioresponses() as m:
        m.put(_BIB_URL, status=429)
        m.put(_BIB_URL, payload={}, headers=_JSON)
        _run(lambda c: c.put(_BIB, data={}), retry_writes=True)
    assert sleeps == [1.0]


def test_connection_failure_retried_for_get_then_raises(sleeps):
    import aiohttp
    from aiohttp.client_reqrep import ConnectionKey

    key = ConnectionKey("api-eu.example", 443, True, None, None, None, None)
    err = aiohttp.ClientConnectorError(key, OSError("refused"))
    with aioresponses() as m:
        for _ in range(2):
            m.get(_BIB_URL, exception=err)
        with pytest.raises(AlmaAPIError, match="could not connect"):
            _run(lambda c: c.get(_BIB), max_retries=1)
    assert sleeps == [1.0]


# --- optional dependency -------------------------------------------------------

def test_library_imports_without_aiohttp():
    """With aiohttp absent, ``import almaapitk`` works; the client names the extra."""
    code = textwrap.dedent("""
        import sys
        sys.modules["aiohttp"] = None  # makes "import aiohttp" fail
        import almaapitk
        from almaapitk import AlmaAPIClient, AsyncAlmaAPIClient
        try:
            AsyncAlmaAPIClient("SANDBOX", api_key="k")
        except ImportError as e:
            assert "almaapitk[async]" in str(e), e
            print("OK")
    """)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "OK"


# --- review fixes: no hidden write repeats, no send after close ---------------

class _DroppingServer:
    """A real TCP server that reads each request and hangs up without
    answering, counting the requests it received. Exercises aiohttp's real
    transport (aioresponses replaces it)."""

    def __init__(self):
        self.requests = []

    async def handle(self, reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        self.requests.append(head.split(b" ", 1)[0].decode())
        writer.close()


def _run_against_dropping_server(verb, **client_kwargs):
    server_state = _DroppingServer()

    async def go():
        server = await asyncio.start_server(server_state.handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            async with AsyncAlmaAPIClient(
                "SANDBOX", host=f"http://127.0.0.1:{port}", **client_kwargs
            ) as client:
                await getattr(client, verb)(_BIB)
        finally:
            server.close()
            await server.wait_closed()

    with pytest.raises(AlmaAPIError, match="dropped") as info:
        asyncio.run(go())
    return server_state.requests, info.value


@pytest.fixture
def no_proxy(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                 "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")


@pytest.mark.parametrize("verb", ["put", "delete"])
def test_dropped_connection_does_not_resend_write(verb, no_proxy, sleeps):
    """aiohttp would resend PUT/DELETE once on its own; it must not."""
    requests_seen, error = _run_against_dropping_server(verb)
    assert requests_seen == [verb.upper()]
    assert "outcome unknown" in str(error)
    assert sleeps == []


def test_dropped_connection_retries_get_by_our_rules(no_proxy, sleeps):
    requests_seen, _ = _run_against_dropping_server("get", max_retries=2)
    assert requests_seen == ["GET", "GET", "GET"]  # first try + 2 of ours, none of aiohttp's
    assert sleeps == [1.0, 2.0]


def test_close_during_backoff_stops_the_retry():
    """A call waiting to retry after a 429 must not send again once closed."""
    async def go():
        client = AsyncAlmaAPIClient("SANDBOX")

        async def close_while_waiting(_seconds):
            await client.close()

        with patch("almaapitk.aio._async_sleep", close_while_waiting):
            try:
                await client.get(_BIB)
            finally:
                assert client._session is None  # no session left behind

    with aioresponses() as m:
        m.get(_BIB_URL, status=429, payload=_error_body(), headers=_JSON)
        m.get(_BIB_URL, payload={}, headers=_JSON)
        with pytest.raises(AlmaAPIError, match="closed"):
            asyncio.run(go())
        assert len(_calls(m)) == 1


class _TruncatingServer(_DroppingServer):
    """Sends a 429's headers promising a body, then hangs up part way."""

    async def handle(self, reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        self.requests.append(head.split(b" ", 1)[0].decode())
        writer.write(b"HTTP/1.1 429 Too Many Requests\r\n"
                     b"Content-Type: application/json\r\n"
                     b"Retry-After: 60\r\n"
                     b"Content-Length: 100\r\n\r\n{\"errorList\":")
        await writer.drain()
        writer.close()


def _run_against_truncating_server(verb, **client_kwargs):
    server_state = _TruncatingServer()

    async def go():
        server = await asyncio.start_server(server_state.handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            async with AsyncAlmaAPIClient(
                "SANDBOX", host=f"http://127.0.0.1:{port}", **client_kwargs
            ) as client:
                await getattr(client, verb)(_BIB)
        finally:
            server.close()
            await server.wait_closed()

    with pytest.raises(AlmaAPIError, match="dropped") as info:
        asyncio.run(go())
    return server_state.requests, info.value


def test_cut_off_body_on_get_is_retried_then_raises_alma_error(no_proxy, sleeps):
    requests_seen, error = _run_against_truncating_server("get", max_retries=1)
    assert requests_seen == ["GET", "GET"]
    assert sleeps == [60.0]  # the cut-off 429's Retry-After, not the 1s backoff
    assert "outcome unknown" in str(error)


def test_cut_off_body_on_write_is_not_resent(no_proxy, sleeps):
    requests_seen, _ = _run_against_truncating_server("post")
    assert requests_seen == ["POST"]
    assert sleeps == []


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_retry_after_honoured_on_every_retried_server_error(status, sleeps):
    with aioresponses() as m:
        m.get(_BIB_URL, status=status, headers={"Retry-After": "60"})
        m.get(_BIB_URL, payload={"ok": 1}, headers=_JSON)
        assert _run(lambda c: c.get(_BIB)).data == {"ok": 1}
    assert sleeps == [60.0]
