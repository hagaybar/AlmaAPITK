"""R10 regression tests for issue #316.

``AlmaAPIClient.iter_paged`` advanced ``offset`` by ``page_size`` whatever
the page held, so:

1. a ``page_size`` above the server's per-page cap skipped records
   (500 asked, 100 served: 200 of 1,000 returned);
2. an empty page midway ended the walk short without a word;
3. a mistyped ``record_key`` returned nothing, silently.

Owner decision (2026-12-21, option C): advance by the records received; a
walk that ends short with some records logs a WARNING; a walk that gets no
record although the reported total is above zero raises ``AlmaAPIError``.
"""
from unittest.mock import MagicMock

import pytest

from almaapitk import AlmaAPIClient
from almaapitk.client.AlmaAPIClient import AlmaAPIError


def _client(serve):
    client = AlmaAPIClient("SANDBOX", api_key="test")
    client.logger = MagicMock()
    client.get = MagicMock(
        side_effect=lambda endpoint, params: MagicMock(json=lambda: serve(params)))
    return client


def test_page_size_above_the_server_cap_loses_nothing():
    def serve(params):  # the server never gives more than 100 per page
        start = params["offset"]
        return {"thing": [{"id": i} for i in range(start, min(start + 100, 1000))],
                "total_record_count": 1000}
    got = list(_client(serve).iter_paged("x", record_key="thing", page_size=500))
    assert [r["id"] for r in got] == list(range(1000))


def test_wrong_record_key_is_reported():
    client = _client(lambda p: {"thing": [{"id": 1}], "total_record_count": 1})
    with pytest.raises(AlmaAPIError) as exc:
        list(client.iter_paged("x", record_key="thingz"))
    assert "1" in str(exc.value)
    assert "x" in str(exc.value)


def test_empty_first_page_with_a_total_raises():
    client = _client(lambda p: {"total_record_count": 5})
    with pytest.raises(AlmaAPIError):
        list(client.iter_paged("almaws/v1/acq/invoices", record_key="invoice"))


def test_empty_page_midway_warns_and_returns_what_came():
    def serve(params):  # page 3 of 10 comes back empty
        start = params["offset"]
        if start >= 200:
            return {"total_record_count": 1000}
        return {"thing": [{"id": i} for i in range(start, start + 100)],
                "total_record_count": 1000}
    client = _client(serve)
    got = list(client.iter_paged("x", record_key="thing"))
    assert len(got) == 200
    client.logger.warning.assert_called_once()
    kwargs = client.logger.warning.call_args.kwargs
    assert kwargs["received"] == 200
    assert kwargs["total_record_count"] == 1000
    assert kwargs["endpoint"] == "x"


def test_record_key_none_probe_does_not_raise():
    client = _client(lambda p: {"total_record_count": 5})
    assert list(client.iter_paged("x")) == []
    client.logger.warning.assert_not_called()


def test_normal_walk_makes_the_same_requests():
    def serve(params):
        start = params["offset"]
        return {"thing": [{"id": i} for i in range(start, min(start + 100, 250))],
                "total_record_count": 250}
    client = _client(serve)
    got = list(client.iter_paged("x", record_key="thing"))
    assert len(got) == 250
    offsets = [c.kwargs["params"]["offset"] for c in client.get.call_args_list]
    assert offsets == [0, 100, 200]
    client.logger.warning.assert_not_called()


def test_later_page_without_a_total_still_warns():
    def serve(params):  # page 2 is empty and omits total_record_count
        if params["offset"] == 0:
            return {"thing": [{"id": i} for i in range(100)],
                    "total_record_count": 1000}
        return {}
    client = _client(serve)
    got = list(client.iter_paged("x", record_key="thing"))
    assert len(got) == 100
    client.logger.warning.assert_called_once()
    assert client.logger.warning.call_args.kwargs["total_record_count"] == 1000


def test_empty_string_record_key_raises():
    client = _client(lambda p: {"thing": [{"id": 1}], "total_record_count": 1})
    with pytest.raises(AlmaAPIError):
        list(client.iter_paged("x", record_key=""))


def test_short_later_page_without_a_total_does_not_end_the_walk():
    def serve(params):  # only page 1 reports the total; later pages give 50
        start = params["offset"]
        if start == 0:
            return {"thing": [{"id": i} for i in range(100)],
                    "total_record_count": 1000}
        return {"thing": [{"id": i} for i in range(start, min(start + 50, 1000))]}
    client = _client(serve)
    got = list(client.iter_paged("x", record_key="thing"))
    assert [r["id"] for r in got] == list(range(1000))
    client.logger.warning.assert_not_called()
