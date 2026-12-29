"""Async Alma client: ``AsyncAlmaAPIClient`` (issue #282).

An ``aiohttp``-backed sibling of :class:`almaapitk.AlmaAPIClient` for
running many Alma calls at once from one event loop::

    import asyncio
    from almaapitk import AsyncAlmaAPIClient

    async def main():
        async with AsyncAlmaAPIClient("SANDBOX") as client:
            responses = await asyncio.gather(
                *(client.get(f"almaws/v1/bibs/{mms_id}") for mms_id in mms_ids)
            )

    asyncio.run(main())

Install the extra first: ``pip install almaapitk[async]``. Without it this
module still imports (so ``import almaapitk`` never breaks); constructing the
client raises an ``ImportError`` that names the extra.

What it shares with the sync client, by reusing the sync client's own code so
the two cannot drift: the environment variables (``ALMA_SB_API_KEY`` /
``ALMA_PROD_API_KEY``) and ``api_key=`` override, ``region`` / ``host``,
headers, ``timeout`` validation, the response wrapper (:class:`AlmaResponse`)
and the typed error classes with their ``alma_code`` and ``tracking_id``.

Retry rules (read this before sending writes concurrently):

* A **GET** that gets 429 (too many requests) or a server error (500, 502,
  503, 504) is retried up to ``max_retries`` times, as in the sync client.
  On the analytics surface a 500 is not retried (it means "no such report").
  A connection that could not be opened, or that dropped before the answer
  came, is retried the same way. aiohttp's own silent resend after a dropped
  connection is switched off, so no write is ever repeated behind your back.
* The wait honours Alma's ``Retry-After`` hint when present (capped at
  ``DEFAULT_RETRY_AFTER_MAX`` seconds); otherwise it backs off
  exponentially: ``backoff_factor * 2**attempt`` seconds (1s, 2s, 4s by
  default), capped at 120s.
* **Writes (POST, PUT, DELETE) are never retried automatically.** A retried
  write after a server error that had already committed can create a record
  twice. This is stricter than the sync client, which retries PUT and DELETE.
  Opt in with ``retry_writes=True`` on the constructor or per call, only for
  writes you know are safe to repeat.

The client on its own does not pace: it sends as fast as the caller awaits.
Keep concurrency under Alma's limits (production 50 requests/sec, Sandbox
10 requests/sec) yourself, or use :func:`bulk_call` (issue #283), which runs
one operation over many items with a concurrency cap and a pace limit::

    from almaapitk import AsyncAlmaAPIClient, bulk_call

    async def fetch(client, mms_id):
        return (await client.get(f"almaws/v1/bibs/{mms_id}")).data

    result = bulk_call(AsyncAlmaAPIClient("SANDBOX"), mms_ids, fetch)
    for error in result.errors:
        print(error.index, error.item, error.tracking_id)
"""
from __future__ import annotations

import asyncio
import collections
import email.utils
import inspect
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlencode

import requests.structures
import requests.utils

from almaapitk.alma_logging import get_logger
from almaapitk.client.AlmaAPIClient import (
    ANALYTICS_ENDPOINT_PREFIX,
    ANALYTICS_RETRY_STATUS_FORCELIST,
    DEFAULT_REGION,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_RETRY_AFTER_MAX,
    DEFAULT_RETRY_BACKOFF_FACTOR,
    DEFAULT_RETRY_STATUS_FORCELIST,
    DEFAULT_RETRY_TOTAL,
    AlmaAPIClient,
    AlmaAPIError,
    AlmaResponse,
    AlmaTimeoutError,
    AlmaValidationError,
)
from almaapitk.redaction import masked_exception

try:  # The ``async`` extra; optional so the core install stays small.
    import aiohttp
    import yarl  # aiohttp's own URL type; always installed with it
except ImportError:  # pragma: no cover - exercised in a subprocess test
    aiohttp = None  # type: ignore[assignment]
    yarl = None  # type: ignore[assignment]

__all__ = [
    "AsyncAlmaAPIClient",
    "BACKOFF_MAX",
    "bulk_call",
    "bulk_call_async",
    "BulkResult",
    "BulkSuccess",
    "BulkError",
    "BulkCallError",
    "DEFAULT_BULK_RPS",
    "ALMA_RPS_LIMITS",
    "ALMA_PER_MINUTE_LIMITS",
]

#: Longest exponential-backoff wait between retries, in seconds (urllib3's own cap).
BACKOFF_MAX = 120.0

# Sleep used between retries and by the pacer. Module-level so tests can patch it.
_async_sleep = asyncio.sleep
# Clock used by the pacer. Module-level so tests can patch it.
_monotonic = time.monotonic


def _strict_retry_writes(value: Any, *, allow_none: bool) -> Optional[bool]:
    """Accept only a real ``True`` / ``False`` (or ``None`` per call).

    A write retry can repeat a POST, so it must be a deliberate opt-in:
    a string such as ``"false"`` from a config file is refused, not read
    as true.
    """
    if value is True or value is False or (allow_none and value is None):
        return value
    allowed = "True, False or None" if allow_none else "True or False"
    raise AlmaValidationError(
        f"retry_writes must be {allowed}, got {type(value).__name__} {value!r}")


_MISSING_EXTRA = (
    "AsyncAlmaAPIClient needs aiohttp. Install the async extra: "
    "pip install 'almaapitk[async]'"
)


class _BufferedResponse:
    """A fully read aiohttp response, shaped like ``requests.Response``.

    :class:`AlmaResponse` and the sync client's error parsing read
    ``status_code``, ``headers``, ``url``, ``text`` and ``json()``. Reading
    the body before the connection is released lets them run unchanged.
    """

    def __init__(self, status: int, headers: Any, url: str, content: bytes,
                 encoding: Optional[str]):
        self.status_code = status
        self.headers = requests.structures.CaseInsensitiveDict(headers)
        self.url = url
        self.content = content
        self.encoding = encoding or "utf-8"

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding, errors="replace")

    def json(self) -> Any:
        import json
        return json.loads(self.text)

    def __repr__(self) -> str:
        return f"<_BufferedResponse [{self.status_code}]>"


def _encode_query(params: Any) -> str:
    """The query string ``requests`` would build for ``params`` (issue #366).

    ``params`` is a dict or an iterable of ``(key, value)`` pairs. ``None``
    values are dropped, any iterable value but ``str`` / ``bytes`` (list,
    tuple, set, generator, ...) repeats the key, ``bytes`` are
    percent-encoded as they are (they need not be UTF-8), and every other
    value is sent as ``str(value)``.
    """
    if not params:
        return ""
    pairs: List[Tuple[Any, Any]] = []
    for key, value in requests.utils.to_key_val_list(params):
        single = isinstance(value, (str, bytes)) or not hasattr(value, "__iter__")
        values: Iterable[Any] = [value] if single else value
        pairs.extend((key, item) for item in values if item is not None)
    return urlencode(pairs, doseq=True)


def _with_query(url: str, params: Any) -> "yarl.URL":
    """``url`` with ``params`` added to its query.

    The query is already encoded, so it is marked as such: given text,
    aiohttp would decode and re-encode it, and raw bytes would be lost.
    """
    base = yarl.URL(url).with_fragment(None)
    query = _encode_query(params)
    if not query:
        return base
    joiner = "&" if base.raw_query_string else "?"
    return yarl.URL(f"{base}{joiner}{query}", encoded=True)


def _retry_after_seconds(headers: Any) -> Optional[float]:
    """Seconds asked for by a ``Retry-After`` header, or ``None``.

    Accepts both forms the header allows: a number of seconds, or an HTTP
    date. Alma does not document the header, so it is a hint: a missing or
    unreadable value falls back to backoff.
    """
    raw = headers.get("Retry-After") if headers is not None else None
    if raw is None:
        return None
    raw = str(raw).strip()
    try:
        seconds = float(raw)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
    return max(0.0, seconds)


class AsyncAlmaAPIClient:
    """Async Alma client for GET, POST, PUT and DELETE (issue #282).

    Same settings as :class:`AlmaAPIClient` (environment, ``api_key``,
    ``region``, ``host``, ``timeout``, ``max_retries``, ``backoff_factor``)
    and the same response and error types. Use it as an async context
    manager, or call :meth:`close` when done.

    Not covered here: async versions of the domain classes, pacing
    (``rate_limit``), ``iter_paged`` and ``raw_request``.
    """

    # Shared with the sync client so configuration, headers, error
    # classification and the response check cannot drift between the two.
    _validate_timeout = staticmethod(AlmaAPIClient._validate_timeout)
    _validate_retry_kwargs = staticmethod(AlmaAPIClient._validate_retry_kwargs)
    _extract_alma_error_fields = staticmethod(AlmaAPIClient._extract_alma_error_fields)
    _load_configuration = AlmaAPIClient._load_configuration
    _setup_headers = AlmaAPIClient._setup_headers
    _build_url = AlmaAPIClient._build_url
    _prepare_headers = AlmaAPIClient._prepare_headers
    _classify_error = AlmaAPIClient._classify_error
    _handle_response = AlmaAPIClient._handle_response

    def __init__(
        self,
        environment: str = "SANDBOX",
        *,
        api_key: Optional[str] = None,
        max_retries: int = DEFAULT_RETRY_TOTAL,
        backoff_factor: float = DEFAULT_RETRY_BACKOFF_FACTOR,
        timeout: Optional[float] = None,
        region: str = DEFAULT_REGION,
        host: Optional[str] = None,
        retry_writes: bool = False,
    ):
        """Configure the client. No connection is opened until the first call.

        Args:
            environment: ``'SANDBOX'`` or ``'PRODUCTION'``.
            api_key: Explicit API key; when ``None`` it is read from
                ``ALMA_SB_API_KEY`` / ``ALMA_PROD_API_KEY``.
            max_retries: Retries for a retryable failure (an ``int >= 0``).
            backoff_factor: Exponential backoff multiplier (``>= 0``); waits
                are ``backoff_factor * 2**attempt`` seconds.
            timeout: Default per-request timeout in seconds; ``None`` means
                ``DEFAULT_REQUEST_TIMEOUT`` (60s).
            region: Alma hosting region (``EU``, ``NA``, ``AP``, ``APS``,
                ``CA``, ``CN``); ignored when ``host`` is given.
            host: Full base URL, overriding ``region``.
            retry_writes: Also retry POST, PUT and DELETE on 429 and server
                errors. Off by default: a retried write can act twice. Must
                be ``True`` or ``False``; anything else (e.g. the string
                ``"false"``) is refused.

        Raises:
            ImportError: If aiohttp is not installed (the ``async`` extra).
            AlmaValidationError: For a bad ``max_retries``,
                ``backoff_factor``, ``timeout``, ``region`` or
                ``retry_writes``.
            CredentialError: If no API key is found.
            ValueError: If ``environment`` is not SANDBOX or PRODUCTION.
        """
        if aiohttp is None:
            raise ImportError(_MISSING_EXTRA)
        self.environment = environment.upper()
        self._api_key_arg = api_key
        self._validate_timeout(timeout)
        self.timeout = timeout if timeout is not None else DEFAULT_REQUEST_TIMEOUT
        self._validate_retry_kwargs(max_retries, backoff_factor)
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.retry_writes = _strict_retry_writes(retry_writes, allow_none=False)
        self._region = region
        self._host_override = host
        self.logger = get_logger("api_client", environment=self.environment)
        self._load_configuration()
        self._setup_headers()
        self._session: Optional["aiohttp.ClientSession"] = None
        self._closed = False
        # Set by ``bulk_call`` for the length of a run: awaited before every
        # attempt, retries included, so the pace counts real requests.
        self._pacer: Optional["_Pacer"] = None
        # Start times of this client's paced requests, kept across bulk_call
        # runs so back-to-back batches still respect the per-minute limit.
        self._pace_history: "collections.deque[float]" = collections.deque(
            maxlen=ALMA_PER_MINUTE_LIMITS[self.environment])

    def __repr__(self) -> str:
        """Environment only: never the key or headers (issue #256)."""
        return f"AsyncAlmaAPIClient(environment={self.environment!r})"

    async def __aenter__(self) -> "AsyncAlmaAPIClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the HTTP session. Safe to call more than once."""
        self._closed = True
        session, self._session = self._session, None
        if session is not None and not session.closed:
            await session.close()

    async def _release_session(self) -> None:
        """Close the HTTP session but keep the client usable.

        ``bulk_call`` runs each batch in its own event loop; an aiohttp
        session belongs to the loop it was opened in, so it is closed before
        that loop ends and a new one is opened by the next call.
        """
        session, self._session = self._session, None
        if session is not None and not session.closed:
            await session.close()

    def _raise_if_closed(self) -> None:
        """Refuse to send after ``close()``, including a call that was
        waiting to retry when the client was closed."""
        if self._closed:
            raise AlmaAPIError(
                "AsyncAlmaAPIClient has been closed; construct a new client "
                "instance to make further API calls."
            )

    def _get_session(self) -> "aiohttp.ClientSession":
        """The pooled session, created on first use inside the running loop."""
        self._raise_if_closed()
        if self._session is None or self._session.closed:
            # trust_env: honour HTTP(S)_PROXY / NO_PROXY like requests does.
            session = aiohttp.ClientSession(trust_env=True)
            # aiohttp resends GET, PUT and DELETE once on its own when the
            # server drops the connection (``IDEMPOTENT_METHODS``). That
            # would repeat a write that may already have been committed,
            # behind ``retry_writes=False``. Every retry is decided by
            # ``_request`` instead. aiohttp's own test client does the same.
            session._retry_connection = False
            self._session = session
        return self._session

    def _status_forcelist(self, url: str) -> Tuple[int, ...]:
        """Retryable statuses for ``url``; analytics does not retry 500 (#208)."""
        if url.startswith(f"{self.base_url}/{ANALYTICS_ENDPOINT_PREFIX}"):
            return ANALYTICS_RETRY_STATUS_FORCELIST
        return DEFAULT_RETRY_STATUS_FORCELIST

    def _retry_wait(self, attempt: int, headers: Any = None,
                    status: Optional[int] = None) -> float:
        """Seconds to wait before retry number ``attempt + 1``.

        A ``Retry-After`` header is followed on every retried status (429,
        500, 502, 503, 504), not only urllib3's 413/429/503: when Alma asks
        for a wait, the async client never comes back sooner.
        """
        hinted = _retry_after_seconds(headers)
        if hinted is not None:
            return min(hinted, DEFAULT_RETRY_AFTER_MAX)
        return min(self.backoff_factor * (2 ** attempt), BACKOFF_MAX)

    async def _send(self, method: str, url: "yarl.URL", kwargs: Dict[str, Any]) -> _BufferedResponse:
        """Send once and read the whole body."""
        if self._pacer is not None:
            await self._pacer.wait()
            self._raise_if_closed()
        session = self._get_session()
        async with session.request(method, url, **kwargs) as response:
            try:
                content = await response.read()
            except aiohttp.ClientPayloadError as e:
                # The status line and headers did arrive: keep them, so the
                # retry wait can still follow a 429's Retry-After.
                e.almaapitk_status = response.status
                e.almaapitk_headers = response.headers.copy()
                raise
            return _BufferedResponse(
                response.status, response.headers, str(response.url),
                content, response.get_encoding() if content else None,
            )

    async def _request(self, method: str, endpoint: str, *,
                       params: Optional[Dict] = None,
                       data: Any = None,
                       content_type: Optional[str] = None,
                       custom_headers: Optional[Dict] = None,
                       timeout: Optional[float] = None,
                       retry_writes: Optional[bool] = None) -> AlmaResponse:
        """The single place every async call goes through."""
        self._raise_if_closed()
        self._validate_timeout(timeout)
        url = self._build_url(endpoint)
        headers = self._prepare_headers(content_type)
        if custom_headers:
            headers.update(custom_headers)
        self.logger.log_request(method, endpoint, params=params, headers=headers, body=data)
        if isinstance(data, dict) and not content_type:
            self.logger.log_request_body(method, endpoint, data)

        effective_timeout = timeout if timeout is not None else self.timeout
        kwargs: Dict[str, Any] = {
            "headers": headers,
            "timeout": aiohttp.ClientTimeout(total=effective_timeout),
            # A followed redirect would send the request again, unpaced and,
            # for a write, without the caller's consent. Alma's API does not
            # redirect; a 3xx is reported as an error below.
            "allow_redirects": False,
        }
        if isinstance(data, dict) and not content_type:
            kwargs["json"] = data
        elif data is not None:
            kwargs["data"] = data

        _strict_retry_writes(retry_writes, allow_none=True)
        writes_ok = self.retry_writes if retry_writes is None else retry_writes
        retryable = method == "GET" or writes_ok
        forcelist = self._status_forcelist(url)
        target = _with_query(url, params)
        attempt = 0
        start_time = time.time()
        while True:
            try:
                response = await self._send(method, target, kwargs)
            except aiohttp.ClientConnectorError as e:
                # The connection was never opened, so nothing reached Alma.
                if retryable and attempt < self.max_retries:
                    await self._wait_before_retry(method, endpoint, attempt, None, None)
                    attempt += 1
                    continue
                self.logger.error("Could not connect to Alma", method=method, endpoint=endpoint)
                raise AlmaAPIError(
                    f"{method} {endpoint}: could not connect to Alma "
                    "(request was not sent)"
                ) from masked_exception(e)
            except (aiohttp.ServerDisconnectedError, aiohttp.ClientOSError,
                    aiohttp.ClientPayloadError) as e:
                # The connection dropped after the request may have been
                # sent (``ClientPayloadError``: the headers came, the body
                # was cut off): Alma may have acted on it. Only retried when
                # the caller allows repeats (GET, or ``retry_writes``).
                if retryable and attempt < self.max_retries:
                    await self._wait_before_retry(
                        method, endpoint, attempt,
                        getattr(e, "almaapitk_headers", None),
                        getattr(e, "almaapitk_status", None),
                    )
                    attempt += 1
                    continue
                self.logger.error("Alma connection dropped", method=method, endpoint=endpoint)
                raise AlmaAPIError(
                    f"{method} {endpoint}: the connection to Alma dropped "
                    "(outcome unknown)"
                ) from masked_exception(e)
            except asyncio.TimeoutError as e:
                # aiohttp cannot say whether Alma got the request, so a
                # write's outcome is unknown: report it as sent.
                self.logger.error("Alma request timed out", method=method,
                                  endpoint=endpoint, timeout=effective_timeout)
                raise AlmaTimeoutError(
                    f"{method} {endpoint} timed out after {effective_timeout}s "
                    "(outcome unknown)",
                    method=method, endpoint=endpoint,
                    timeout=effective_timeout, request_sent=True,
                ) from masked_exception(e)
            if (retryable and response.status_code in forcelist
                    and attempt < self.max_retries):
                await self._wait_before_retry(method, endpoint, attempt,
                                              response.headers, response.status_code)
                attempt += 1
                continue
            break

        self.logger.log_response(response, duration_ms=(time.time() - start_time) * 1000)
        if 300 <= response.status_code < 400:
            self.logger.error("Alma answered with a redirect", method=method,
                              endpoint=endpoint, status_code=response.status_code)
            raise AlmaAPIError(
                f"{method} {endpoint}: Alma answered {response.status_code} "
                "(a redirect); the async client does not follow redirects",
                response.status_code, response,
            )
        alma_response = AlmaResponse(response)
        if self.logger.should_log_bodies():
            body = alma_response._safe_body()
            if body:
                self.logger.log_response_body(method, endpoint, response.status_code, body)
        return self._handle_response(alma_response)

    async def _wait_before_retry(self, method: str, endpoint: str, attempt: int,
                                 headers: Any, status: Optional[int]) -> None:
        wait = self._retry_wait(attempt, headers, status)
        self.logger.warning(
            "Retrying Alma request",
            method=method, endpoint=endpoint, status_code=status,
            attempt=attempt + 1, max_retries=self.max_retries, sleep_seconds=wait,
        )
        await _async_sleep(wait)

    async def get(self, endpoint: str, params: Optional[Dict] = None,
                  custom_headers: Optional[Dict] = None,
                  timeout: Optional[float] = None) -> AlmaResponse:
        """GET ``endpoint``. Retried on 429 and server errors.

        Returns:
            AlmaResponse. Raises the typed ``AlmaAPIError`` subclass on an
            error status, as the sync client does.
        """
        return await self._request("GET", endpoint, params=params,
                                   custom_headers=custom_headers, timeout=timeout)

    async def post(self, endpoint: str, data: Any = None, params: Optional[Dict] = None,
                   content_type: Optional[str] = None,
                   custom_headers: Optional[Dict] = None,
                   timeout: Optional[float] = None,
                   retry_writes: Optional[bool] = None) -> AlmaResponse:
        """POST ``data`` (dict as JSON, str with ``content_type``).

        Not retried unless ``retry_writes`` (here or on the client) is true:
        a retried create can create twice.
        """
        return await self._request("POST", endpoint, params=params, data=data,
                                   content_type=content_type, custom_headers=custom_headers,
                                   timeout=timeout, retry_writes=retry_writes)

    async def put(self, endpoint: str, data: Any = None, params: Optional[Dict] = None,
                  content_type: Optional[str] = None,
                  custom_headers: Optional[Dict] = None,
                  timeout: Optional[float] = None,
                  retry_writes: Optional[bool] = None) -> AlmaResponse:
        """PUT ``data``. Not retried unless ``retry_writes`` is true."""
        return await self._request("PUT", endpoint, params=params, data=data,
                                   content_type=content_type, custom_headers=custom_headers,
                                   timeout=timeout, retry_writes=retry_writes)

    async def delete(self, endpoint: str, params: Optional[Dict] = None,
                     custom_headers: Optional[Dict] = None,
                     timeout: Optional[float] = None,
                     retry_writes: Optional[bool] = None) -> AlmaResponse:
        """DELETE ``endpoint``. Not retried unless ``retry_writes`` is true."""
        return await self._request("DELETE", endpoint, params=params,
                                   custom_headers=custom_headers, timeout=timeout,
                                   retry_writes=retry_writes)

    def get_environment(self) -> str:
        """Current environment (``'SANDBOX'`` or ``'PRODUCTION'``)."""
        return self.environment

    def get_base_url(self) -> str:
        """Resolved base URL."""
        return self.base_url


# --- bulk_call: one operation over many items (issue #283) ----------------

#: Alma's published per-second thresholds, per institution.
ALMA_RPS_LIMITS: Dict[str, float] = {"PRODUCTION": 50.0, "SANDBOX": 10.0}
#: Alma's published per-minute thresholds, per institution.
ALMA_PER_MINUTE_LIMITS: Dict[str, int] = {"PRODUCTION": 1500, "SANDBOX": 300}
#: ``bulk_call``'s default pace: half of production's limit, under Sandbox's.
DEFAULT_BULK_RPS: Dict[str, float] = {"PRODUCTION": 25.0, "SANDBOX": 8.0}
#: Default number of operations in flight at once.
DEFAULT_BULK_CONCURRENCY = 10

_ON_ERROR_MODES = ("collect", "raise", "skip")

Operation = Callable[["AsyncAlmaAPIClient", Any], Awaitable[Any]]


class _Pacer:
    """Spaces requests out to ``rps`` per second and ``per_minute`` per minute.

    Each request starts at least ``1/rps`` after the one before, and never
    less than 60 seconds after the request ``per_minute`` places earlier, so
    no 60-second window holds more than ``per_minute``. Requests are let
    through one at a time: the lock is held through the wait, and the time
    recorded is the actual start, read after waking. A stalled event loop
    therefore cannot release several overdue requests together; they still
    leave ``1/rps`` apart.

    ``history`` holds past start times (its ``maxlen`` is the per-minute
    limit). ``bulk_call`` passes the client's own, so a new run on the same
    client continues from where the last one left off.
    """

    def __init__(self, rps: float, history: "collections.deque[float]"):
        self.interval = 1.0 / rps
        self._recent = history
        self._next = history[-1] + self.interval if history else 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = _monotonic()
            slot = max(now, self._next)
            if len(self._recent) == self._recent.maxlen:
                slot = max(slot, self._recent[0] + 60.0)
            if slot > now:
                await _async_sleep(slot - now)
            started = _monotonic()
            self._recent.append(started)
            self._next = started + self.interval


@dataclass(frozen=True)
class BulkSuccess:
    """One item that worked: its position in ``items``, the item and the
    value the operation returned."""

    index: int
    item: Any
    result: Any


@dataclass(frozen=True)
class BulkError:
    """One item that failed: its position in ``items``, the item, the
    exception and Alma's tracking ID (``None`` when the failure did not come
    from Alma, e.g. a bug in the operation)."""

    index: int
    item: Any
    exception: BaseException
    tracking_id: Optional[str] = None


@dataclass
class BulkResult:
    """What a ``bulk_call`` run did, each list in input order.

    Unpacks as ``successes, errors = bulk_call(...)``. ``skipped`` counts
    failures dropped by ``on_error="skip"``; ``not_started`` counts items
    never sent because ``on_error="raise"`` stopped the run (known only when
    ``items`` has a length, e.g. a list; else 0).
    """

    successes: List[BulkSuccess] = field(default_factory=list)
    errors: List[BulkError] = field(default_factory=list)
    skipped: int = 0
    not_started: int = 0

    def __iter__(self):
        return iter((self.successes, self.errors))


class BulkCallError(Exception):
    """Raised by ``bulk_call(..., on_error="raise")`` at the first failure.

    Items already in flight are allowed to finish (stopping a write half way
    would leave its outcome unknown); no new item is started. ``error`` is
    the first failure, ``result`` everything that ran, and the original
    exception is chained as ``__cause__``.
    """

    def __init__(self, error: BulkError, result: BulkResult):
        self.error = error
        self.result = result
        super().__init__(
            f"bulk_call stopped at item {error.index}: "
            f"{type(error.exception).__name__}: {error.exception}"
            + (f" (tracking ID {error.tracking_id})" if error.tracking_id else "")
        )


def _refuse_foreign_session(client: "AsyncAlmaAPIClient",
                            loop: Optional[asyncio.AbstractEventLoop]) -> None:
    """Refuse a client whose connection pool belongs to another event loop.

    An aiohttp session can be used and closed only from the loop that opened
    it. Dropping it would leak its connections; closing it from here is not
    possible. ``loop`` is the loop the run will use (``None`` for
    ``bulk_call``, which opens a new one).
    """
    session = client._session
    if session is None or session.closed:
        return
    if loop is not None and getattr(session, "_loop", None) is loop:
        return
    raise RuntimeError(
        "this AsyncAlmaAPIClient still has a connection pool open from another "
        "event loop; close it there (await client.close()) and use a new "
        "client, or give bulk_call a client that has not been used elsewhere"
    )


def _validate_bulk_args(client: Any, on_error: str, max_concurrency: Any,
                        throttle_rps: Any) -> float:
    """Check ``bulk_call``'s arguments; return the pace to use."""
    if not isinstance(client, AsyncAlmaAPIClient):
        raise TypeError(
            "bulk_call needs an AsyncAlmaAPIClient; got "
            f"{type(client).__name__}"
        )
    client._raise_if_closed()
    if on_error not in _ON_ERROR_MODES:
        raise AlmaValidationError(
            f"on_error must be one of {', '.join(_ON_ERROR_MODES)}; got {on_error!r}"
        )
    if (not isinstance(max_concurrency, int) or isinstance(max_concurrency, bool)
            or max_concurrency < 1):
        raise AlmaValidationError(
            f"max_concurrency must be an int >= 1; got {max_concurrency!r}"
        )
    env = client.environment
    limit = ALMA_RPS_LIMITS[env]
    if throttle_rps is None:
        return DEFAULT_BULK_RPS[env]
    if (not isinstance(throttle_rps, (int, float)) or isinstance(throttle_rps, bool)
            or not 0 < throttle_rps <= limit):
        raise AlmaValidationError(
            f"throttle_rps must be a number above 0 and at most {limit:g} "
            f"(Alma's published limit for {env}); got {throttle_rps!r}"
        )
    return float(throttle_rps)


async def bulk_call_async(
    client: "AsyncAlmaAPIClient",
    items: Iterable[Any],
    operation: Operation,
    *,
    throttle_rps: Optional[float] = None,
    max_concurrency: int = DEFAULT_BULK_CONCURRENCY,
    on_error: str = "collect",
) -> BulkResult:
    """Awaitable form of :func:`bulk_call`, for code already inside an
    event loop. Same arguments and result; the caller keeps owning the
    client (it is not closed here)."""
    rps = _validate_bulk_args(client, on_error, max_concurrency, throttle_rps)
    if client._pacer is not None:
        raise RuntimeError("this client is already running a bulk_call; "
                           "run one at a time per client")
    logger = get_logger("bulk_call", environment=client.environment)
    result = BulkResult()
    # Taken before any row is read: a sized iterator may report only what
    # is left, so its length later would undercount (or go negative).
    total = len(items) if hasattr(items, "__len__") else None  # type: ignore[arg-type]
    source = enumerate(items)
    stop = False
    started = 0
    first_error: Optional[BulkError] = None
    misuse: Optional[TypeError] = None

    async def worker() -> None:
        nonlocal stop, started, first_error, misuse
        # ``stop`` is checked before taking the next item, so a stopped run
        # never pulls (and drops) a row from a resumable iterator.
        while not stop:
            try:
                index, item = next(source)
            except StopIteration:
                return
            started += 1
            try:
                awaitable = operation(client, item)
                if not inspect.isawaitable(awaitable):
                    # A programming error, not a bad item: start nothing new,
                    # let the items in flight finish (their writes may be on
                    # the wire), then raise.
                    stop = True
                    misuse = misuse or TypeError(
                        "bulk_call's operation must be an async function "
                        "(async def op(client, item)); it returned "
                        f"{type(awaitable).__name__}"
                    )
                    return
                value = await awaitable
            except Exception as exc:  # one item failing never stops the batch
                error = BulkError(index, item, exc, getattr(exc, "tracking_id", None))
                logger.warning(
                    "bulk_call item failed", index=index,
                    error_type=type(exc).__name__,
                    status_code=getattr(exc, "status_code", None),
                    tracking_id=error.tracking_id,
                )
                if on_error == "skip":
                    result.skipped += 1
                else:
                    result.errors.append(error)
                if on_error == "raise" and first_error is None:
                    first_error = error
                    stop = True
                continue
            result.successes.append(BulkSuccess(index, item, value))

    _refuse_foreign_session(client, asyncio.get_running_loop())
    client._pacer = _Pacer(rps, client._pace_history)
    logger.info("bulk_call started", throttle_rps=rps,
                max_concurrency=max_concurrency, on_error=on_error)
    start_time = time.time()
    try:
        tasks = [asyncio.create_task(worker()) for _ in range(max_concurrency)]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
    finally:
        client._pacer = None

    if misuse is not None:
        raise misuse
    if first_error is not None and total is not None:
        result.not_started = max(total - started, 0)
    result.successes.sort(key=lambda s: s.index)
    result.errors.sort(key=lambda e: e.index)
    logger.info(
        "bulk_call finished", items=started, succeeded=len(result.successes),
        failed=len(result.errors), skipped=result.skipped,
        not_started=result.not_started,
        duration_ms=(time.time() - start_time) * 1000,
    )
    if first_error is not None:
        raise BulkCallError(first_error, result) from first_error.exception
    return result


def bulk_call(
    client: "AsyncAlmaAPIClient",
    items: Iterable[Any],
    operation: Operation,
    *,
    throttle_rps: Optional[float] = None,
    max_concurrency: int = DEFAULT_BULK_CONCURRENCY,
    on_error: str = "collect",
) -> BulkResult:
    """Run ``operation`` over every item, several at once, from plain sync code.

    ::

        from almaapitk import AsyncAlmaAPIClient, bulk_call

        async def fetch_user(client, user_id):
            return (await client.get(f"almaws/v1/users/{user_id}")).data

        successes, errors = bulk_call(AsyncAlmaAPIClient("SANDBOX"),
                                      user_ids, fetch_user)

    Pacing: every HTTP request the operations send, retries included, is
    spaced to at most ``throttle_rps`` per second and Alma's per-minute
    threshold (1500 production, 300 Sandbox). The client remembers its last
    minute of requests, so back-to-back runs on it share that limit. Alma's
    limits are per institution, so other jobs running at the same time
    share them.

    Retries come from the client: a GET is retried on 429 and server errors;
    POST, PUT and DELETE are not, unless the client was built with
    ``retry_writes=True`` or the operation passes ``retry_writes=True`` on its
    own call. ``bulk_call`` has no switch of its own. A retried write can act
    twice.

    Args:
        client: An :class:`AsyncAlmaAPIClient`. Its HTTP session is opened
            and closed inside this call; the client stays usable afterwards.
        items: Any iterable; read lazily, one item per started operation.
        operation: ``async def op(client, item)``; its return value is kept
            as ``BulkSuccess.result``. A plain (non-async) function raises
            ``TypeError``.
        throttle_rps: Requests per second. Default 25 in production, 8 in
            Sandbox; above Alma's published limit (50 / 10) is refused.
        max_concurrency: Operations in flight at once (default 10).
        on_error: ``"collect"`` (default) keeps every failure in
            ``result.errors`` and goes on; ``"skip"`` logs and drops it
            (counted in ``result.skipped``); ``"raise"`` starts no new item
            after the first failure, lets those in flight finish, then raises
            :class:`BulkCallError` carrying the partial result.

    Returns:
        BulkResult: ``successes`` and ``errors`` in input order. Each error
        has ``index``, ``item``, ``exception`` and ``tracking_id``.

    Raises:
        BulkCallError: With ``on_error="raise"``, at the first failure.
        AlmaValidationError: For a bad ``on_error``, ``max_concurrency`` or
            ``throttle_rps``.
        TypeError: If ``client`` is not an ``AsyncAlmaAPIClient``, or
            ``operation`` does not return an awaitable (no new item is
            started; those in flight finish first). An exception the
            operation raises before returning its awaitable is an item
            failure like any other.
        RuntimeError: If called from inside a running event loop (use
            ``await bulk_call_async(...)`` there), or if the client still
            has a connection pool open from another event loop.
    """
    _validate_bulk_args(client, on_error, max_concurrency, throttle_rps)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("bulk_call cannot run inside an event loop; "
                           "use 'await bulk_call_async(...)' instead")
    _refuse_foreign_session(client, None)

    async def run() -> BulkResult:
        try:
            return await bulk_call_async(
                client, items, operation, throttle_rps=throttle_rps,
                max_concurrency=max_concurrency, on_error=on_error,
            )
        finally:
            # Release only a pool this run's own loop opened: a run refused
            # because the client is busy must leave the other run's open (#369).
            if (client._session is not None
                    and getattr(client._session, "_loop", None) is asyncio.get_running_loop()):
                await client._release_session()

    return asyncio.run(run())
