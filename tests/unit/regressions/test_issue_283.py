"""Regression for issue #283 (Codex review on PR #337).

``retry_writes="false"`` from a config file used to be read as true
(``bool("false")``), so a POST could be repeated without a deliberate
opt-in. Only a real ``True`` / ``False`` (or ``None`` per call) is accepted.
"""
import asyncio

import pytest

from almaapitk import AlmaValidationError, AsyncAlmaAPIClient


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("ALMA_SB_API_KEY", "fake-key-0000")


@pytest.mark.parametrize("value", ["false", "true", "", 0, 1, "0"])
def test_constructor_refuses_non_bool_retry_writes(value):
    with pytest.raises(AlmaValidationError, match="retry_writes"):
        AsyncAlmaAPIClient("SANDBOX", retry_writes=value)


@pytest.mark.parametrize("value", [True, False])
def test_constructor_accepts_real_bools(value):
    assert AsyncAlmaAPIClient("SANDBOX", retry_writes=value).retry_writes is value


@pytest.mark.parametrize("value", ["false", 1])
def test_per_call_refuses_non_bool_retry_writes(value):
    async def run():
        client = AsyncAlmaAPIClient("SANDBOX")
        try:
            await client.post("almaws/v1/bibs/bib_0", data={}, retry_writes=value)
        finally:
            await client.close()

    with pytest.raises(AlmaValidationError, match="retry_writes"):
        asyncio.run(run())


class _ShrinkingRows:
    """A sized iterator whose length is what is left, like a queue."""

    def __init__(self, n):
        self._rows = list(range(n))

    def __len__(self):
        return len(self._rows)

    def __iter__(self):
        return self

    def __next__(self):
        if not self._rows:
            raise StopIteration
        return self._rows.pop(0)


def test_not_started_uses_the_length_before_the_run():
    """Codex review on PR #337: a sized iterator whose length drops as rows
    are read gave a wrong (even negative) ``not_started``."""
    from almaapitk import BulkCallError, bulk_call

    async def op(client, n):
        if n == 3:
            raise ValueError("bad row")
        return n

    with pytest.raises(BulkCallError) as caught:
        bulk_call(AsyncAlmaAPIClient("SANDBOX"), _ShrinkingRows(10), op,
                  on_error="raise", max_concurrency=1)
    assert caught.value.result.not_started == 6  # rows 4..9 never started
