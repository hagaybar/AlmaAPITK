"""R10 regression tests for issue #323.

POST is left out of the retried methods so that a create is never sent twice
(#166). urllib3 checks that list for read errors and retried statuses only,
not for its "other" errors: a TLS error while the answer was coming back made
it send the POST again, up to four times in all.

The tests run against a local server and count what really arrives there.
"""
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests
import urllib3.connection
from urllib3.util.retry import Retry

from almaapitk import AlmaAPIClient, AlmaAPIError

_ATTEMPTS = 4  # the first one plus DEFAULT_RETRY_TOTAL
_FAILURES = (AlmaAPIError, requests.exceptions.RequestException)


class _Server(HTTPServer):
    """Records each connection and each request; can hang up unanswered."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.connections = 0
        self.received = []
        self.hang_up = False

    def verify_request(self, request, client_address):
        self.connections += 1
        return True


class _Handler(BaseHTTPRequestHandler):
    def _answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.received.append(self.command)
        if self.server.hang_up:
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST = do_PUT = do_DELETE = _answer

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    srv = _Server()
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()
    thread.join()


@pytest.fixture
def make_client():
    clients = []

    def make(host, **kwargs):
        client = AlmaAPIClient("SANDBOX", api_key="test", backoff_factor=0,
                               host=host, **kwargs)
        client._session.trust_env = False  # no proxy from the environment
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()


@pytest.fixture
def tls_breaks_on_the_answer(monkeypatch):
    real = urllib3.connection.HTTPConnection.getresponse

    def broken(self):
        real(self)  # the server has received and handled the request
        raise ssl.SSLError("bad record mac")

    monkeypatch.setattr(urllib3.connection.HTTPConnection, "getresponse", broken)


def _url(server, scheme="http"):
    return f"{scheme}://127.0.0.1:{server.server_port}"


@pytest.mark.parametrize("endpoint", ["almaws/v1/things", "almaws/v1/analytics/x"])
def test_post_is_not_resent_after_a_tls_error_on_the_answer(
        server, make_client, tls_breaks_on_the_answer, endpoint):
    with pytest.raises(_FAILURES):
        make_client(_url(server)).post(endpoint, data={"n": 1})

    assert server.received == ["POST"]


def test_post_is_not_resent_when_a_proxy_drops_the_answer(server, make_client):
    # urllib3 reports this as a ProxyError, also one of its "other" errors.
    server.hang_up = True
    client = make_client("http://alma.invalid")
    client._session.proxies = {"http": _url(server)}

    with pytest.raises(_FAILURES):
        client.post("almaws/v1/things", data={"n": 1})

    assert server.received == ["POST"]


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_other_methods_are_still_retried_after_the_same_error(
        server, make_client, tls_breaks_on_the_answer, method):
    with pytest.raises(_FAILURES):
        getattr(make_client(_url(server)), method)("almaws/v1/things")

    assert server.received == [method.upper()] * _ATTEMPTS


def test_post_is_still_retried_when_the_connection_is_refused(
        make_client, monkeypatch):
    attempts = []

    def refused(*args, **kwargs):
        attempts.append(1)
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(urllib3.connection.connection, "create_connection", refused)

    with pytest.raises(_FAILURES):
        make_client("http://127.0.0.1:9").post("almaws/v1/things", data={"n": 1})

    assert len(attempts) == _ATTEMPTS


def test_post_is_still_retried_when_the_tls_handshake_fails(server, make_client):
    # The server speaks plain HTTP, so the handshake fails: nothing was sent.
    with pytest.raises(_FAILURES):
        make_client(_url(server, "https")).post("almaws/v1/things", data={"n": 1})

    assert server.received == []
    assert server.connections == _ATTEMPTS


def test_callers_own_retry_object_keeps_its_behaviour(
        server, make_client, tls_breaks_on_the_answer):
    own = Retry(total=2, backoff_factor=0, allowed_methods=frozenset({"GET"}))

    with pytest.raises(_FAILURES):
        make_client(_url(server), retry=own).post("almaws/v1/things", data={"n": 1})

    assert server.received == ["POST"] * 3
