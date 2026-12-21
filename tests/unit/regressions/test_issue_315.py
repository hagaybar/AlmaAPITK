"""R10 regression tests for issue #315.

Some Alma lists ignore ``limit``/``offset`` and send the same records on every
request. ``AlmaAPIClient.iter_paged`` then looped forever (no total reported)
or handed the same records back many times (total reported), so a script
could repeat its work on each of them.
"""
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAPIClient, AlmaAPIError


def _client(*bodies):
    client = AlmaAPIClient("SANDBOX", api_key="test")
    client.get = MagicMock(side_effect=[MagicMock(json=lambda b=b: b) for b in bodies])
    return client


@pytest.mark.parametrize("total", [None, 1000])
def test_repeated_page_stops_the_walk(total):
    body = {"thing": [{"id": i} for i in range(100)]}
    if total:
        body["total_record_count"] = total
    client = _client(*([body] * 50))
    with pytest.raises(AlmaAPIError) as exc:
        list(client.iter_paged("almaws/v1/things", record_key="thing"))
    assert client.get.call_count == 2
    assert "almaws/v1/things" in str(exc.value)
    assert "offset 100" in str(exc.value)


@pytest.mark.parametrize("total", [None, 1000])
def test_no_record_from_the_repeated_page_is_yielded(total):
    body = {"thing": [{"id": i} for i in range(100)]}
    if total:
        body["total_record_count"] = total
    client = _client(*([body] * 50))
    seen = []
    with pytest.raises(AlmaAPIError):
        for record in client.iter_paged("almaws/v1/things", record_key="thing"):
            seen.append(record)
    assert seen == body["thing"]


def test_repeated_short_page_with_total_stops_the_walk():
    # An endpoint that ignores ``limit`` too can send fewer records than
    # asked; with a total the short page does not end the walk on its own.
    body = {"thing": [{"id": i} for i in range(30)], "total_record_count": 1000}
    client = _client(*([body] * 50))
    with pytest.raises(AlmaAPIError):
        list(client.iter_paged("almaws/v1/things", record_key="thing"))
    assert client.get.call_count == 2


def test_distinct_pages_walk_normally():
    pages = [
        {"thing": [{"id": p * 100 + i} for i in range(100)], "total_record_count": 250}
        for p in range(2)
    ] + [{"thing": [{"id": 200 + i} for i in range(50)], "total_record_count": 250}]
    client = _client(*pages)
    got = list(client.iter_paged("almaws/v1/things", record_key="thing"))
    assert [r["id"] for r in got] == list(range(250))
    assert client.get.call_count == 3


@pytest.mark.parametrize("total", [None, 1000])
def test_caller_changing_records_does_not_hide_the_repeat(total):
    # Each response is decoded afresh, as real JSON is. A caller that adds a
    # field to every record must not make the repeated page look new.
    def fresh_page(*_args, **_kwargs):
        body = {"thing": [{"id": i} for i in range(100)]}
        if total:
            body["total_record_count"] = total
        return MagicMock(json=lambda: body)

    client = AlmaAPIClient("SANDBOX", api_key="test")
    client.get = MagicMock(side_effect=[fresh_page() for _ in range(50)])
    with pytest.raises(AlmaAPIError):
        for record in client.iter_paged("almaws/v1/things", record_key="thing"):
            record["handled"] = True
    assert client.get.call_count == 2
