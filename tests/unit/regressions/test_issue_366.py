"""Regression for #366: the async client promised to encode query parameters the way
``requests`` does, but handled only dicts whose repeated values were a list or tuple.
A list of pairs raised ``AttributeError``; a set or bytes value was sent as its repr."""

from urllib.parse import parse_qsl, urlsplit

import pytest
import requests

from almaapitk.aio import _normalise_params


def _as_requests_sends(params):
    url = requests.Request("GET", "https://alma.example/x", params=params).prepare().url
    return parse_qsl(urlsplit(url).query, keep_blank_values=True)


@pytest.mark.parametrize("params", [
    [("view", "brief"), ("expand", "p_avail")],
    (("view", "brief"), ("view", "full")),
    [("mms_id", ["<mms_id_1>", "<mms_id_2>"]), ("expand", None)],
    {"mms_id": {"<mms_id_1>", "<mms_id_2>"}},
    {"mms_id": frozenset(["<mms_id_1>"])},
    {"mms_id": {"<mms_id_1>": 1, "<mms_id_2>": 2}.keys()},
    {"q": b"title~\xd7\x90"},
    {b"q": "title~x"},
    {"q": [b"a", "b", 3, None]},
    # Already right before the fix; must stay so.
    {"view": "full", "expand": None, "flag": True, "limit": 10, "empty": ""},
    {"status": ["ACTIVE", "INACTIVE"], "none": []},
])
def test_same_pairs_as_requests(params):
    assert _normalise_params(params) == _as_requests_sends(params)


def test_a_one_shot_iterable_is_repeated_too():
    assert _normalise_params({"id": (i for i in ("1", "2"))}) == [("id", "1"), ("id", "2")]


@pytest.mark.parametrize("params", [None, {}, []])
def test_no_params(params):
    assert not _normalise_params(params)
