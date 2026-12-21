"""R10 regression tests for issue #318.

Automatic retries happen inside urllib3, below ``AlmaAPIClient._request``,
which logged and paced each call once. A call that succeeded on its fourth
attempt logged one request and counted one toward ``rate_limit``.

Covered here, against a local HTTP server (no Alma):

* three retries give three WARNING lines and four counted requests;
* each line names the method, endpoint, attempt, reason and wait, and
  carries neither the key nor the query string;
* the pace limit waits before a retry when the window is full;
* a caller's own ``retry=`` object still works as before.
"""
import importlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock, patch

import pytest
from urllib3.util.retry import Retry

from almaapitk import AlmaAPIClient

client_module = importlib.import_module("almaapitk.client.AlmaAPIClient")

_PLACEHOLDER_KEY = "<placeholder>"


def _serve(statuses):
    """Start a server answering ``statuses`` in turn, then 200."""

    class Handler(BaseHTTPRequestHandler):
        calls = 0

        def _answer(self):
            status = statuses[Handler.calls] if Handler.calls < len(statuses) else 200
            Handler.calls += 1
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = _answer
        do_PUT = _answer

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, Handler


@pytest.fixture
def flaky_server():
    """Answers 503 three times, then 200."""
    server, handler = _serve([503, 503, 503])
    yield f"http://127.0.0.1:{server.server_port}", handler
    server.shutdown()


def _client(host, **kwargs):
    if "retry" not in kwargs:
        kwargs.setdefault("backoff_factor", 0)
    client = AlmaAPIClient("SANDBOX", api_key=_PLACEHOLDER_KEY, host=host, **kwargs)
    client.logger = MagicMock()
    return client


def test_retries_are_logged_and_counted(flaky_server):
    host, _ = flaky_server
    client = _client(host, rate_limit=1000)
    client.get("almaws/v1/conf/libraries")
    assert client.logger.warning.call_count == 3
    assert len(client._request_times) == 4


def test_retry_log_line_names_the_attempt_without_key_or_query(flaky_server):
    host, _ = flaky_server
    client = _client(host)
    client.get("almaws/v1/users/someone", params={"user_id_type": "x"})

    calls = client.logger.warning.call_args_list
    assert [c.kwargs["attempt"] for c in calls] == [2, 3, 4]
    for call in calls:
        assert call.kwargs["method"] == "GET"
        assert call.kwargs["endpoint"] == "almaws/v1/users/someone"
        assert call.kwargs["reason"] == "HTTP 503"
        assert call.kwargs["wait_seconds"] == 0
        text = repr(call)
        assert _PLACEHOLDER_KEY not in text
        assert "user_id_type" not in text


def test_pace_limit_waits_before_a_retry(flaky_server):
    host, _ = flaky_server
    client = _client(host, rate_limit=2)
    sleeps = []
    clock = [1000.0]
    with patch.object(client_module, "_monotonic", lambda: clock[0]), \
            patch.object(client_module, "_sleep", sleeps.append):
        client.get("almaws/v1/conf/libraries")
    # The window of 2 is full after the first retry: retries 2 and 3 wait.
    assert len(sleeps) == 2
    assert all(s == pytest.approx(60.0) for s in sleeps)


def test_callers_own_retry_object_still_works(flaky_server):
    host, handler = flaky_server
    retry = Retry(total=3, status_forcelist=[503], backoff_factor=0,
                  allowed_methods=frozenset({"GET"}), raise_on_status=False)
    client = _client(host, retry=retry)
    response = client.get("almaws/v1/conf/libraries")
    assert response.status_code == 200
    assert handler.calls == 4
    assert client._session.get_adapter(host + "/").max_retries is retry


def test_shared_policy_keeps_reporting_to_its_own_client(flaky_server):
    """A policy taken from one client and passed as ``retry=`` to another
    must not be rewired: the first client keeps logging and counting."""
    host, _ = flaky_server
    first = _client(host, rate_limit=1000)
    shared = first._session.get_adapter(host + "/").max_retries
    second = _client(host, retry=shared, rate_limit=1000)

    first.get("almaws/v1/conf/libraries")

    assert first.logger.warning.call_count == 3
    assert len(first._request_times) == 4
    assert second.logger.warning.call_count == 0
    assert len(second._request_times) == 0


def test_shared_policy_does_not_report_second_clients_retries_to_first(flaky_server):
    """Retries the second client makes through a policy taken from the first
    must not log or count on the first, and the original stays unchanged."""
    host, handler = flaky_server
    first = _client(host, rate_limit=1000)
    shared = first._session.get_adapter(host + "/").max_retries
    hooks_before = (shared.on_retry, shared.before_retry)
    second = _client(host, retry=shared, rate_limit=1000)

    response = second.get("almaws/v1/conf/libraries")

    assert response.status_code == 200
    assert handler.calls == 4
    assert first.logger.warning.call_count == 0
    assert len(first._request_times) == 0
    assert (shared.on_retry, shared.before_retry) == hooks_before


def test_logged_wait_matches_the_sleep_for_an_http_date_retry_after():
    """An HTTP-date ``Retry-After`` shrinks while urllib3 drains the body.
    The logged wait must be the one actually slept, worked out at sleep time."""
    from email.utils import formatdate
    from urllib3.response import HTTPResponse

    logged, slept = [], []
    retry = AlmaAPIClient._build_retry(3, 0)
    retry.on_retry = lambda *args: logged.append(args[-1])
    response = HTTPResponse(
        status=503, headers={"Retry-After": formatdate(1030, usegmt=True)},
        preload_content=False,
    )
    clock = [1000.0]
    with patch("time.time", lambda: clock[0]), patch("time.sleep", slept.append):
        new_retry = retry.increment("GET", "/almaws/v1/x", response=response)
        clock[0] = 1010.0  # the body took ten seconds to drain
        new_retry.sleep(response)

    assert slept == [20.0]
    assert logged == [20.0]
