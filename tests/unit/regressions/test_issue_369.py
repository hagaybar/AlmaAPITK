"""Regression for #369: a ``bulk_call`` refused because the client is already running
one closed the running call's connection pool on its way out."""

import asyncio
import threading

import pytest

from almaapitk import AsyncAlmaAPIClient, bulk_call


def test_refused_second_run_leaves_the_first_runs_session_open(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", "fake-key-0000")
    client = AsyncAlmaAPIClient("SANDBOX")
    first_running, second_at_the_door = threading.Event(), threading.Event()
    session_open, second_done = threading.Event(), threading.Event()
    seen = {}

    async def first_op(c, _item):
        first_running.set()
        # The second run has passed bulk_call's own check: no pool is open yet.
        assert await asyncio.to_thread(second_at_the_door.wait, 10)
        session = c._get_session()
        session_open.set()
        assert await asyncio.to_thread(second_done.wait, 10)
        seen["closed"] = session.closed
        seen["same"] = c._session is session
        return "ok"

    real_run = asyncio.run

    def run_after_the_first_opened_its_pool(coro):
        if threading.current_thread() is not first:
            second_at_the_door.set()
            assert session_open.wait(10)
        return real_run(coro)

    monkeypatch.setattr("almaapitk.aio.asyncio.run", run_after_the_first_opened_its_pool)
    results = []
    first = threading.Thread(target=lambda: results.append(bulk_call(client, [1], first_op)))
    first.start()
    try:
        assert first_running.wait(10)
        with pytest.raises(RuntimeError, match="already running a bulk_call"):
            bulk_call(client, [2], first_op)
    finally:
        second_at_the_door.set()
        second_done.set()
        first.join(10)

    assert seen == {"closed": False, "same": True}
    assert [s.result for s in results[0].successes] == ["ok"]
    assert client._session is None  # the first run still releases its own pool
