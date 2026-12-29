"""Regression for #366: the async client promised to encode query parameters the way
``requests`` does, but handled only dicts whose repeated values were a list or tuple.
A list of pairs raised ``AttributeError``; a set or bytes value was sent as its repr.

Each case is sent to a local server and the query that arrives is compared, byte for
byte, with the one ``requests`` builds."""

import asyncio

import pytest
import requests

from almaapitk import AsyncAlmaAPIClient


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", "fake-key-0000")
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)


def _target_received(endpoint, params):
    """Path and query of the request line the async client puts on the wire."""
    targets = []

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        targets.append(head.split(b" ", 2)[1].decode("ascii"))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                     b"Content-Length: 2\r\nConnection: close\r\n\r\n{}")
        await writer.drain()
        writer.close()

    async def go():
        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        async with server, AsyncAlmaAPIClient(
                "SANDBOX", host=f"http://127.0.0.1:{port}") as client:
            await client.get(endpoint, params=params)

    asyncio.run(go())
    (target,) = targets
    return target


def _target_of_requests(endpoint, params):
    return requests.Request("GET", f"http://127.0.0.1/{endpoint}", params=params).prepare().path_url


@pytest.mark.parametrize("params", [
    [("view", "brief"), ("expand", "p_avail")],
    (("view", "brief"), ("view", "full")),
    [("mms_id", ["<mms_id_1>", "<mms_id_2>"]), ("expand", None)],
    {"mms_id": {"<mms_id_1>", "<mms_id_2>"}},
    {"mms_id": frozenset(["<mms_id_1>"])},
    {"mms_id": {"<mms_id_1>": 1, "<mms_id_2>": 2}.keys()},
    {"q": b"title~\xd7\x90"},
    {b"q": "title~x"},
    # Bytes that are not UTF-8 travel as they are.
    {"q": b"\xff"},
    {b"\xfe": b"a\xff b"},
    {"q": [b"\xff", "\u05d0", b"b", 3, None]},
    [("q", b"\xff"), (b"q", "x")],
    # Values that already look percent-encoded are data, not encoding.
    {"q": "%FF"},
    {"q": b"%FF"},
    {"q": ["100%", "%20", "%2B", b"%25"]},
    {"q": "a+b c&d=e#f/g?h;i:j,k"},
    # Already right before the fix; must stay so.
    {"view": "full", "expand": None, "flag": True, "limit": 10, "empty": ""},
    {"status": ["ACTIVE", "INACTIVE"], "none": []},
    {"none": None},
    {},
    None,
])
def test_same_query_on_the_wire_as_requests(params):
    assert _target_received("x", params) == _target_of_requests("x", params)


@pytest.mark.parametrize("endpoint", ["x?op=paid", "x?op=a%20b", "a b/\u05d0", "a%2Fb/c"])
@pytest.mark.parametrize("params", [{"q": b"\xff"}, None])
def test_the_endpoints_own_path_and_query_are_kept(endpoint, params):
    assert _target_received(endpoint, params) == _target_of_requests(endpoint, params)


def test_a_one_shot_iterable_is_repeated_too():
    assert _target_received("x", {"id": (i for i in ("1", "2"))}) == "/x?id=1&id=2"
