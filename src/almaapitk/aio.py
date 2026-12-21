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

There is no pacing here: the client sends as fast as the caller awaits.
Keep concurrency under Alma's limits (production 50 requests/sec, Sandbox
10 requests/sec) yourself, e.g. with an ``asyncio.Semaphore``.
"""
from __future__ import annotations

import asyncio
import email.utils
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests.structures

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
)
from almaapitk.redaction import masked_exception

try:  # The ``async`` extra; optional so the core install stays small.
    import aiohttp
except ImportError:  # pragma: no cover - exercised in a subprocess test
    aiohttp = None  # type: ignore[assignment]

__all__ = ["AsyncAlmaAPIClient", "BACKOFF_MAX"]

#: Longest exponential-backoff wait between retries, in seconds (urllib3's own cap).
BACKOFF_MAX = 120.0

# Sleep used between retries. Module-level so tests can patch it.
_async_sleep = asyncio.sleep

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


def _normalise_params(params: Optional[Dict[str, Any]]) -> Optional[List[Tuple[str, str]]]:
    """Encode query parameters the way ``requests`` does.

    ``None`` values are dropped, a list or tuple repeats the key, and every
    other value is sent as ``str(value)``. aiohttp on its own rejects
    ``bool`` and ``None`` values.
    """
    if not params:
        return None
    pairs: List[Tuple[str, str]] = []
    for key, value in params.items():
        values: Iterable[Any] = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            if item is not None:
                pairs.append((str(key), str(item)))
    return pairs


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
                errors. Off by default: a retried write can act twice.

        Raises:
            ImportError: If aiohttp is not installed (the ``async`` extra).
            AlmaValidationError: For a bad ``max_retries``,
                ``backoff_factor``, ``timeout`` or ``region``.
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
        self.retry_writes = bool(retry_writes)
        self._region = region
        self._host_override = host
        self.logger = get_logger("api_client", environment=self.environment)
        self._load_configuration()
        self._setup_headers()
        self._session: Optional["aiohttp.ClientSession"] = None
        self._closed = False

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

    async def _send(self, method: str, url: str, kwargs: Dict[str, Any]) -> _BufferedResponse:
        """Send once and read the whole body."""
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
            "params": _normalise_params(params),
            "timeout": aiohttp.ClientTimeout(total=effective_timeout),
        }
        if isinstance(data, dict) and not content_type:
            kwargs["json"] = data
        elif data is not None:
            kwargs["data"] = data

        writes_ok = self.retry_writes if retry_writes is None else retry_writes
        retryable = method == "GET" or writes_ok
        forcelist = self._status_forcelist(url)
        attempt = 0
        start_time = time.time()
        while True:
            try:
                response = await self._send(method, url, kwargs)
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
