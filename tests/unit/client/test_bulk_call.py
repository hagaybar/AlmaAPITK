"""Tests for ``almaapitk.aio.bulk_call`` (issue #283).

HTTP is mocked with ``aioresponses``; the sleep and clock used by the retry
wait and the pacer are patched, so nothing waits for real.
"""
import asyncio
import collections
import re
from unittest.mock import patch

import pytest
from aioresponses import aioresponses

from almaapitk import (
    AlmaAPIError,
    AlmaServerError,
    AlmaValidationError,
    AsyncAlmaAPIClient,
    BulkCallError,
    BulkError,
    BulkResult,
    bulk_call,
    bulk_call_async,
)
from almaapitk.aio import _Pacer
from almaapitk.client.AlmaAPIClient import REGION_HOSTS

_FAKE_KEY = "fake-bulk-key-0000"
_BASE = REGION_HOSTS["EU"]
_JSON = {"content-type": "application/json"}


def _bib_url(n):
    return re.compile(re.escape(f"{_BASE}/almaws/v1/bibs/bib_{n}") + r"(\?.*)?$")


def _error_body(tracking):
    return {"errorsExist": True, "errorList": {"error": [
        {"errorCode": "402203", "errorMessage": "failed", "trackingId": tracking}]}}


async def _fetch(client, n):
    return (await client.get(f"almaws/v1/bibs/bib_{n}")).data


async def _create(client, n):
    return (await client.post(f"almaws/v1/bibs/bib_{n}", data={"n": n})).data


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", _FAKE_KEY)
    monkeypatch.setenv("ALMA_PROD_API_KEY", _FAKE_KEY)


@pytest.fixture
def clock():
    """A fake clock that advances only when the code sleeps."""
    state = {"now": 1000.0, "sleeps": []}

    async def fake_sleep(seconds):
        state["sleeps"].append(seconds)
        state["now"] += seconds

    with patch("almaapitk.aio._async_sleep", fake_sleep), \
            patch("almaapitk.aio._monotonic", lambda: state["now"]):
        yield state


def _client(env="SANDBOX", **kwargs):
    return AsyncAlmaAPIClient(env, **kwargs)


# --- the four cases the issue names ----------------------------------------

def test_all_succeed_in_input_order(clock):
    with aioresponses() as m:
        for n in range(5):
            m.get(_bib_url(n), payload={"n": n}, headers=_JSON)
        result = bulk_call(_client(), range(5), _fetch)
    successes, errors = result
    assert errors == []
    assert [s.index for s in successes] == [0, 1, 2, 3, 4]
    assert [s.item for s in successes] == [0, 1, 2, 3, 4]
    assert [s.result for s in successes] == [{"n": n} for n in range(5)]


def test_mixed_results_collect_each_failure_with_tracking_id(clock):
    with aioresponses() as m:
        m.get(_bib_url(0), payload={"n": 0}, headers=_JSON)
        m.get(_bib_url(1), status=400, payload=_error_body("TRACK-1"), headers=_JSON)
        m.get(_bib_url(2), payload={"n": 2}, headers=_JSON)
        m.get(_bib_url(3), status=404, payload=_error_body("TRACK-3"), headers=_JSON)
        result = bulk_call(_client(), [0, 1, 2, 3], _fetch)
    assert [s.index for s in result.successes] == [0, 2]
    assert [(e.index, e.item, e.tracking_id) for e in result.errors] == [
        (1, 1, "TRACK-1"), (3, 3, "TRACK-3")]
    assert all(isinstance(e.exception, AlmaAPIError) for e in result.errors)
    assert result.errors[0].exception.status_code == 400


def test_429_then_success_is_retried_for_reads(clock):
    with aioresponses() as m:
        m.get(_bib_url(0), status=429, payload=_error_body("T429"), headers=_JSON)
        m.get(_bib_url(0), payload={"n": 0}, headers=_JSON)
        result = bulk_call(_client(), [0], _fetch)
    assert result.errors == []
    assert result.successes[0].result == {"n": 0}
    assert 1.0 in clock["sleeps"]  # the client's first backoff wait


def test_whole_batch_fails(clock):
    with aioresponses() as m:
        for n in range(4):
            m.get(_bib_url(n), status=400, payload=_error_body(f"T{n}"), headers=_JSON)
        result = bulk_call(_client(), range(4), _fetch)
    assert result.successes == []
    assert [e.index for e in result.errors] == [0, 1, 2, 3]
    assert [e.tracking_id for e in result.errors] == ["T0", "T1", "T2", "T3"]


# --- error modes ------------------------------------------------------------

def test_failure_outside_alma_has_no_tracking_id(clock):
    async def broken(client, n):
        raise KeyError("primary_id")

    result = bulk_call(_client(), [7], broken)
    (error,) = result.errors
    assert isinstance(error, BulkError)
    assert isinstance(error.exception, KeyError)
    assert error.tracking_id is None and error.item == 7


def test_skip_mode_drops_failures_but_counts_them(clock):
    with aioresponses() as m:
        m.get(_bib_url(0), status=400, payload=_error_body("T0"), headers=_JSON)
        m.get(_bib_url(1), payload={"n": 1}, headers=_JSON)
        result = bulk_call(_client(), [0, 1], _fetch, on_error="skip")
    assert result.errors == [] and result.skipped == 1
    assert [s.index for s in result.successes] == [1]


def test_raise_mode_stops_new_items_and_carries_partial_result(clock):
    calls = []

    async def op(client, n):
        calls.append(n)
        if n == 1:
            raise ValueError("bad row")
        return n

    with pytest.raises(BulkCallError) as info:
        bulk_call(_client(), list(range(6)), op, on_error="raise", max_concurrency=1)
    err = info.value
    assert calls == [0, 1]
    assert err.error.index == 1 and isinstance(err.__cause__, ValueError)
    assert [s.index for s in err.result.successes] == [0]
    assert err.result.not_started == 4


# --- pacing, concurrency and retry rules -------------------------------------

def test_concurrency_is_capped(clock):
    in_flight = {"now": 0, "max": 0}

    async def op(client, n):
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        in_flight["now"] -= 1
        return n

    result = bulk_call(_client(), range(20), op, max_concurrency=3)
    assert len(result.successes) == 20
    assert in_flight["max"] == 3


def test_default_pace_spaces_requests_by_environment(clock):
    with aioresponses() as m:
        for n in range(4):
            m.get(_bib_url(n), payload={"n": n}, headers=_JSON)
        bulk_call(_client("SANDBOX"), range(4), _fetch)
    assert clock["sleeps"] == pytest.approx([1 / 8] * 3)

    clock["sleeps"].clear()
    with aioresponses() as m:
        for n in range(3):
            m.get(_bib_url(n), payload={"n": n}, headers=_JSON)
        bulk_call(_client("PRODUCTION"), range(3), _fetch)
    assert clock["sleeps"] == pytest.approx([1 / 25] * 2)


def test_pacer_never_exceeds_the_per_minute_limit(clock):
    async def run():
        pacer = _Pacer(rps=10, history=collections.deque(maxlen=5))
        starts = []
        for _ in range(7):
            await pacer.wait()
            starts.append(clock["now"])
        return starts

    starts = asyncio.run(run())
    assert starts[:5] == pytest.approx([1000.0, 1000.1, 1000.2, 1000.3, 1000.4])
    assert starts[5] == pytest.approx(1060.0)  # 60s after the 1st
    assert starts[6] == pytest.approx(1060.1)


@pytest.mark.parametrize("env,rps", [("SANDBOX", 10.5), ("PRODUCTION", 51), ("SANDBOX", 0)])
def test_pace_above_alma_limit_is_refused(env, rps):
    with pytest.raises(AlmaValidationError):
        bulk_call(_client(env), [1], _fetch, throttle_rps=rps)


@pytest.mark.parametrize("kwargs", [{"on_error": "ignore"}, {"max_concurrency": 0}])
def test_bad_arguments_are_refused(kwargs):
    with pytest.raises(AlmaValidationError):
        bulk_call(_client(), [1], _fetch, **kwargs)


def test_writes_are_not_retried_unless_opted_in(clock):
    with aioresponses() as m:
        m.post(_bib_url(0), status=503, payload=_error_body("T503"), headers=_JSON)
        m.post(_bib_url(0), payload={"n": 0}, headers=_JSON)
        result = bulk_call(_client(), [0], _create)
    assert isinstance(result.errors[0].exception, AlmaServerError)

    with aioresponses() as m:
        m.post(_bib_url(0), status=503, payload=_error_body("T503"), headers=_JSON)
        m.post(_bib_url(0), payload={"n": 0}, headers=_JSON)
        client = _client()
        result = bulk_call(client, [0], _create, retry_writes=True)
    assert result.errors == [] and result.successes[0].result == {"n": 0}
    assert client.retry_writes is False  # restored after the run


def test_client_stays_usable_for_a_second_run(clock):
    client = _client()
    for _ in range(2):
        with aioresponses() as m:
            m.get(_bib_url(0), payload={"n": 0}, headers=_JSON)
            assert len(bulk_call(client, [0], _fetch).successes) == 1
    assert client._session is None and client._pacer is None


def test_sync_operation_is_refused():
    with pytest.raises(TypeError, match="async"):
        bulk_call(_client(), [1], lambda client, n: n)


def test_non_async_client_is_refused():
    with pytest.raises(TypeError, match="AsyncAlmaAPIClient"):
        bulk_call(object(), [1], _fetch)


def test_bulk_call_inside_a_loop_points_to_the_async_form(clock):
    async def run():
        client = _client()
        with pytest.raises(RuntimeError, match="bulk_call_async"):
            bulk_call(client, [0], _fetch)
        with aioresponses() as m:
            m.get(_bib_url(0), payload={"n": 0}, headers=_JSON)
            result = await bulk_call_async(client, [0], _fetch)
        await client.close()
        return result

    result = asyncio.run(run())
    assert isinstance(result, BulkResult) and len(result.successes) == 1


# --- review findings on PR #337 -------------------------------------------

def test_operation_raising_before_its_await_is_an_item_failure(clock):
    """A lambda that builds the coroutine can fail on a bad item; that is a
    row error, not the end of the batch."""
    with aioresponses() as m:
        m.get(_bib_url(1), payload={"n": 1}, headers=_JSON)
        result = bulk_call(
            _client(), [{}, {"id": 1}],
            lambda c, row: c.get(f"almaws/v1/bibs/bib_{row['id']}"),
        )
    assert [e.index for e in result.errors] == [0]
    assert isinstance(result.errors[0].exception, KeyError)
    assert [s.index for s in result.successes] == [1]


def test_sync_operation_lets_items_in_flight_finish(clock):
    finished = []
    release = {}

    async def slow_async(client, n):
        await release["event"].wait()
        finished.append(n)
        return n

    def op(client, n):
        if n == 0:
            return slow_async(client, n)
        # Item 0 is still in flight; it ends a moment after this misuse.
        asyncio.get_running_loop().call_later(0.01, release["event"].set)
        return n  # not awaitable: the caller passed a sync function

    async def run():
        release["event"] = asyncio.Event()
        with pytest.raises(TypeError, match="async"):
            await bulk_call_async(_client(), [0, 1, 2], op, max_concurrency=2)

    asyncio.run(run())
    assert finished == [0]  # the in-flight item was not cancelled


def _client_with_session_in(loop):
    client = _client()

    async def open_session():
        return client._get_session()

    return client, loop.run_until_complete(open_session())


def test_session_from_another_loop_is_refused_not_leaked(clock):
    """Codex review on PR #337: a pool from another event loop is neither
    reused nor silently dropped (which would leak it)."""
    loop = asyncio.new_event_loop()
    try:
        client, session = _client_with_session_in(loop)

        with pytest.raises(RuntimeError, match="another event loop"):
            bulk_call(client, [0], _fetch)

        async def in_new_loop():
            with pytest.raises(RuntimeError, match="another event loop"):
                await bulk_call_async(client, [0], _fetch)

        asyncio.run(in_new_loop())
        assert client._session is session and not session.closed
        assert client._pacer is None
        loop.run_until_complete(client.close())
        assert session.closed
    finally:
        loop.close()


def test_bulk_call_async_reuses_the_session_of_its_own_loop(clock):
    async def run():
        client = _client()
        own = client._get_session()
        with aioresponses() as m:
            m.get(_bib_url(0), payload={"n": 0}, headers=_JSON)
            result = await bulk_call_async(client, [0], _fetch)
        assert client._session is own
        await client.close()
        return result

    assert len(asyncio.run(run()).successes) == 1


def test_run_retry_writes_does_not_leak_to_other_callers(clock):
    async def run():
        client = _client()
        outside = {}

        async def other_caller():
            try:
                await client.post("almaws/v1/bibs/bib_9", data={})
            except AlmaServerError as exc:
                outside["error"] = exc

        with aioresponses() as m:
            m.post(_bib_url(9), status=503, payload=_error_body("T503"), headers=_JSON)
            m.post(_bib_url(9), payload={}, headers=_JSON)
            other = asyncio.create_task(other_caller())
            await bulk_call_async(client, [0], lambda c, n: asyncio.sleep(0, n),
                                  retry_writes=True)
            await other
        await client.close()
        return outside

    outside = asyncio.run(run())
    assert isinstance(outside.get("error"), AlmaServerError)  # not retried


def test_pacer_spaces_requests_after_an_event_loop_stall(clock):
    """Codex review on PR #337: overdue reservations must not send together."""
    gate = {}

    async def stalled_sleep(seconds):
        target = clock["now"] + seconds
        await gate["open"].wait()
        clock["now"] = max(clock["now"], target)

    async def run():
        gate["open"] = asyncio.Event()
        pacer = _Pacer(rps=10, history=collections.deque(maxlen=300))
        starts = []

        async def one():
            await pacer.wait()
            starts.append(clock["now"])

        tasks = [asyncio.create_task(one()) for _ in range(3)]
        for _ in range(5):
            await asyncio.sleep(0)
        clock["now"] += 5.0  # the loop stalled for 5 seconds
        gate["open"].set()
        await asyncio.gather(*tasks)
        return starts

    with patch("almaapitk.aio._async_sleep", stalled_sleep):
        starts = asyncio.run(run())
    assert starts[0] == pytest.approx(1000.0)
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(gap >= 0.1 - 1e-9 for gap in gaps), starts


def test_raise_mode_leaves_unread_rows_in_the_iterator(clock):
    """Codex review on PR #337: a stopped run must not swallow the next row."""
    async def op(client, n):
        if n == 1:
            raise ValueError("bad row")
        return n

    rows = iter(range(6))
    with pytest.raises(BulkCallError):
        bulk_call(_client(), rows, op, on_error="raise", max_concurrency=1)
    assert list(rows) == [2, 3, 4, 5]


def test_back_to_back_runs_share_the_per_minute_limit(clock):
    """Codex review on PR #337: two 200-item Sandbox runs on one client must
    not send 400 requests within a minute (Sandbox allows 300)."""
    client = _client("SANDBOX")
    any_bib = re.compile(re.escape(f"{_BASE}/almaws/v1/bibs/") + r".*")
    for start in (0, 200):
        with aioresponses() as m:
            m.get(any_bib, payload={}, headers=_JSON, repeat=True)
            result = bulk_call(client, range(start, start + 200), _fetch)
        assert len(result.successes) == 200
    assert len(client._pace_history) == 300
    # Request 1 started at 1000.0; request 301 had to wait until 1060.0.
    assert clock["now"] >= 1060.0 - 1e-9


def test_run_retry_writes_does_not_reach_another_client(clock):
    """Codex review on PR #337: a second client used inside the operation
    keeps its own retry_writes=False."""
    async def run():
        batch_client = _client()
        other_client = _client(retry_writes=False)

        async def op(c, n):
            return await other_client.post("almaws/v1/bibs/bib_0", data={})

        with aioresponses() as m:
            m.post(_bib_url(0), status=503, payload=_error_body("T503"), headers=_JSON)
            m.post(_bib_url(0), payload={}, headers=_JSON)
            result = await bulk_call_async(batch_client, [0], op, retry_writes=True)
        await batch_client.close()
        await other_client.close()
        return result

    result = asyncio.run(run())
    assert isinstance(result.errors[0].exception, AlmaServerError)


@pytest.mark.parametrize("status", [301, 307, 308])
def test_redirect_is_not_followed(clock, status):
    """Codex review on PR #337: a followed 307/308 would resend a write
    without pacing; the client reports the redirect instead."""
    other = re.compile(re.escape(f"{_BASE}/almaws/v1/elsewhere") + r".*")
    with aioresponses() as m:
        m.post(_bib_url(0), status=status,
               headers={"Location": f"{_BASE}/almaws/v1/elsewhere"})
        m.post(other, payload={}, headers=_JSON)
        result = bulk_call(_client(), [0], _create)
        sent = [key for key, calls in m.requests.items() for _ in calls]
    (error,) = result.errors
    assert isinstance(error.exception, AlmaAPIError)
    assert error.exception.status_code == status
    assert "redirect" in str(error.exception)
    assert len(sent) == 1


def test_background_task_does_not_keep_the_run_retry_override(clock):
    """Codex review on PR #337: a task spawned by an operation keeps a copy
    of the context; once the run has returned, its POST must not retry."""
    async def run():
        client = _client()
        release = asyncio.Event()
        outcome = {}

        async def late_post():
            await release.wait()
            try:
                await client.post("almaws/v1/bibs/bib_0", data={})
            except AlmaServerError as exc:
                outcome["error"] = exc

        background = []

        async def op(c, n):
            background.append(asyncio.create_task(late_post()))
            return n

        with aioresponses() as m:
            m.post(_bib_url(0), status=503, payload=_error_body("T503"), headers=_JSON)
            m.post(_bib_url(0), payload={}, headers=_JSON)
            await bulk_call_async(client, [0], op, retry_writes=True)
            release.set()  # the run has returned; now the POST goes out
            await background[0]
        await client.close()
        return outcome

    outcome = asyncio.run(run())
    assert isinstance(outcome.get("error"), AlmaServerError)  # not retried
