"""
AlmaAPIClient - General Abstract Gateway to Alma API
A foundational class that serves as the base for all Alma API interactions.
This is designed to be 'pluggable' - other classes will use this as their foundation.
"""
import os
import sys
import traceback
import requests
import urllib3.exceptions
import copy
import json
from functools import cached_property
from typing import Optional, Dict, Any, Callable, Iterator, Tuple, TYPE_CHECKING
from urllib.parse import urlsplit
import time
from collections import deque
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from almaapitk.alma_logging import get_logger
from almaapitk.redaction import masked_exception, redact_text

if TYPE_CHECKING:
    from almaapitk.domains.acquisition import Acquisitions
    from almaapitk.domains.analytics import Analytics
    from almaapitk.domains.bibs import BibliographicRecords
    from almaapitk.domains.configuration import Configuration
    from almaapitk.domains.users import Users

# Clock and sleep used by the pace limit (issue #8). Module-level aliases so
# tests can patch them without touching ``time`` globally.
_monotonic = time.monotonic
_sleep = time.sleep

# Length of the pace-limit window, in seconds (the limit is per minute).
RATE_LIMIT_WINDOW_SECONDS = 60.0


# Default per-request timeout (seconds) for Alma API calls. Lowered from
# the previous 300s in issue #6: a 5-minute hang on a single request would
# stall scripts and CI runs long after the underlying call had clearly
# stopped making progress. 60s is a safer default for the typical Alma
# verb; long-running endpoints (paged jobs, exports) can opt back into a
# higher value via the ``timeout=`` constructor kwarg or the per-call
# ``_request(..., timeout=...)`` override.
DEFAULT_REQUEST_TIMEOUT = 60

# Default retry configuration for the urllib3-backed HTTPAdapter mounted
# on the persistent session (issue #5). The status forcelist covers Alma's
# rate-limit response (429) and the transient-server-error band (5xx).
# POST is deliberately excluded from the allowed methods (issue #166): it is
# non-idempotent, so an automatic retry after a 5xx that may already have
# committed a create would risk a duplicate (e.g. a duplicate invoice). Only
# the idempotent verbs are retried, mirroring urllib3's own default which
# also omits POST.
DEFAULT_RETRY_STATUS_FORCELIST = (429, 500, 502, 503, 504)
DEFAULT_RETRY_TOTAL = 3
DEFAULT_RETRY_BACKOFF_FACTOR = 1.0
DEFAULT_RETRY_ALLOWED_METHODS = frozenset({"GET", "PUT", "DELETE"})

# Issue #208: Alma Analytics answers a nonexistent report path (a permanent
# error) with HTTP 500, so on the analytics surface a 500 is not retried.
# The other transient statuses still are. Mounted as a second adapter on
# the analytics URL prefix; requests picks the longest matching prefix.
ANALYTICS_ENDPOINT_PREFIX = "almaws/v1/analytics/"
ANALYTICS_RETRY_STATUS_FORCELIST = (429, 502, 503, 504)

# Issue #229: urllib3 honours a Retry-After header for up to 6 hours per
# retry by default, so one throttled call could block a scheduled job for
# most of a day. The default policy caps each wait at this many seconds.
DEFAULT_RETRY_AFTER_MAX = 120


# urllib3's functions that set up a connection (TLS handshake, proxy tunnel)
# before any of the request is written to it.
_CONNECTION_SETUP_FUNCTIONS = frozenset({"_validate_conn", "_prepare_proxy"})


def _failed_before_sending(error: Exception) -> bool:
    """Tell whether a urllib3 error arose while setting up the connection.

    urllib3 reports a failed TLS handshake and a TLS error on the answer as
    the same ``SSLError``, so the traceback of the original error is checked
    for a connection-setup function. If urllib3 ever renames those, the
    answer is ``False``: the request counts as sent and is not repeated.
    """
    if isinstance(error, urllib3.exceptions.ProxyError):
        error = error.original_error
    if isinstance(error, urllib3.exceptions.SSLError) and error.args:
        error = error.args[0]
    return any(
        frame.f_code.co_name in _CONNECTION_SETUP_FUNCTIONS
        for frame, _ in traceback.walk_tb(getattr(error, "__traceback__", None))
    )


class _BoundedRetry(Retry):
    """``Retry`` with two limits urllib3 lacks.

    It caps how long a ``Retry-After`` header can make us wait, and it never
    repeats a request whose method is not in ``allowed_methods`` once that
    request may have reached the server (issue #323).

    Implemented as a subclass rather than urllib3's own ``retry_after_max``
    argument, which only exists in recent urllib3 releases. ``new()`` is
    overridden so the cap survives the copy urllib3 makes on every attempt.
    """

    def __init__(self, *args: Any, retry_after_max: float = DEFAULT_RETRY_AFTER_MAX,
                 **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.retry_after_max = retry_after_max
        # Issue #318: hooks the client sets so a retry is logged and paced.
        # ``on_retry(method, url, reason, attempt, wait)`` runs at sleep
        # time, once the wait is known; ``before_retry()`` runs after the
        # wait, just before the repeated request is sent.
        self.on_retry: Optional[Callable[..., None]] = None
        self.before_retry: Optional[Callable[[], None]] = None
        self._pending_retry: Optional[Tuple[Any, ...]] = None

    def new(self, **kw: Any) -> "_BoundedRetry":
        retry = super().new(**kw)
        retry.retry_after_max = self.retry_after_max
        retry.on_retry = self.on_retry
        retry.before_retry = self.before_retry
        return retry

    def get_retry_after(self, response: Any) -> Optional[float]:
        seconds = super().get_retry_after(response)
        if seconds is None:
            return None
        return min(seconds, self.retry_after_max)

    def increment(self, method: Optional[str] = None, url: Optional[str] = None,
                  response: Any = None, error: Optional[Exception] = None,
                  _pool: Any = None, _stacktrace: Any = None) -> "_BoundedRetry":
        """Re-raise ``error`` instead of repeating a non-retryable method.

        urllib3 checks ``allowed_methods`` for read errors and retried
        statuses, but not for its "other" errors (``SSLError``,
        ``ProxyError``), which can also strike after the request was sent.
        """
        if (
            error is not None
            and not (method and self._is_method_retryable(method))
            and not self._is_connection_error(error)
            and not _failed_before_sending(error)
        ):
            raise error.with_traceback(_stacktrace)
        new_retry = super().increment(method, url, response, error, _pool, _stacktrace)
        if self.on_retry is not None:
            if error is not None:
                reason = type(error).__name__
            else:
                reason = f"HTTP {getattr(response, 'status', None)}"
            # Logged in ``sleep``: an HTTP-date Retry-After shrinks while
            # urllib3 drains the answer, so the wait is worked out there.
            new_retry._pending_retry = (method, url, reason,
                                        len(new_retry.history) + 1)
        return new_retry

    def sleep(self, response: Any = None) -> None:
        """Wait as urllib3 does, log the retry, then let the client pace it.

        The wait is worked out once, here, and that same figure is logged
        and slept, as urllib3 would: a truthy ``Retry-After`` (capped), else
        the backoff. Without hooks it is urllib3's own ``sleep``.
        """
        pending = getattr(self, "_pending_retry", None)
        if self.on_retry is None or pending is None:
            super().sleep(response)
        else:
            wait = None
            if self.respect_retry_after_header and response:
                wait = self.get_retry_after(response)
            if not wait:
                wait = self.get_backoff_time()
            self.on_retry(*pending, wait)
            if wait > 0:
                time.sleep(wait)
        if self.before_retry is not None:
            self.before_retry()


# Mapping of Alma hosting regions to their public API base URLs.
#
# Historically the client hardcoded the EU host, which silently broke
# every non-European Alma tenant. Issue #7 lifts the host into a kwarg,
# defaulting to ``"EU"`` so existing callers see no behavioural change.
#
# Notes:
# - Asia Pacific is split between Singapore (``AP``) and Australia
#   (``APS``); Ex Libris exposes them as separate hostnames.
# - China uses the ``.com.cn`` TLD (NOT ``.com``). The original issue
#   body had a typo here; the audit-fixed mapping below is the
#   ground-truth one tested in ``test_cn_uses_com_cn_tld``.
# - Advanced callers can sidestep this dict entirely by passing the
#   ``host=`` kwarg with an arbitrary base URL (useful for staging/proxy
#   deployments and on-prem mirrors).
REGION_HOSTS: Dict[str, str] = {
    "EU":  "https://api-eu.hosted.exlibrisgroup.com",
    "NA":  "https://api-na.hosted.exlibrisgroup.com",
    "AP":  "https://api-ap.hosted.exlibrisgroup.com",       # Asia Pacific (Singapore)
    "APS": "https://api-aps.hosted.exlibrisgroup.com",      # Asia Pacific (Australia)
    "CA":  "https://api-ca.hosted.exlibrisgroup.com",
    "CN":  "https://api-cn.hosted.exlibrisgroup.com.cn",    # China -- note .com.cn TLD
}
DEFAULT_REGION = "EU"

# Environment -> the env var consulted as the api_key fallback when no
# explicit ``api_key=`` is passed to ``AlmaAPIClient`` (issue #143).
DEFAULT_API_KEY_ENV_VAR: Dict[str, str] = {
    "SANDBOX": "ALMA_SB_API_KEY",
    "PRODUCTION": "ALMA_PROD_API_KEY",
}


def _safe_response_body(response):
    """Best-effort JSON body extraction from a ``requests.Response``.

    Returns the parsed JSON body when the response advertises a JSON
    content-type and decodes cleanly, otherwise ``None``. This replaces
    the four near-identical ``try: response.json() except: None`` blocks
    that previously lived in each verb method (issue #4).

    Args:
        response: A ``requests.Response`` (or compatible test double).

    Returns:
        Parsed JSON body, or ``None`` if no JSON body is available.
    """
    content_type = ''
    try:
        content_type = response.headers.get('content-type', '') or ''
    except AttributeError:
        # Defensive: some test doubles may omit ``headers``.
        return None
    if 'application/json' not in content_type:
        return None
    try:
        return response.json()
    except (ValueError, requests.exceptions.JSONDecodeError):
        return None


_UNSET = object()  # Sentinel for "body not yet parsed" (issue #16).


class AlmaResponse:
    """Response wrapper to maintain compatibility with existing domain classes.

    The parsed JSON body is cached on first access (issue #16): ``.data``
    and ``.json()`` and the client's debug-body-logging path all share a
    single ``response.json()`` call. Repeated access — common in idioms
    like ``if r.data and r.data.get("foo"):`` — no longer re-parses the
    body on every read, which is measurable on large analytics payloads.
    """

    def __init__(self, response):
        self._response = response
        self.status_code = response.status_code
        self.success = response.status_code < 400
        # Sentinel-based cache: ``None`` is a legitimate parsed body
        # value (e.g. content-type is non-JSON, or the body is empty), so
        # we cannot use ``None`` itself as the "not yet parsed" marker.
        self._cached_body: Any = _UNSET

    def _safe_body(self) -> Any:
        """Best-effort cached body access for non-raising callers.

        Returns the cached parsed body if one is already populated.
        Otherwise attempts to parse the body via ``self._response.json``
        and caches the result; on any decode failure returns ``None``
        without populating the cache, so a later strict ``.json()``
        call still surfaces the malformed-JSON exception.

        Used by the client's debug-body-logging path (where a malformed
        body should never crash the request) and by error-field
        extraction. ``data`` and ``json()`` share the same
        ``_cached_body`` slot so that on a successful parse all three
        paths reuse one parsed object (issue #16).

        Returns:
            Parsed JSON body, or ``None`` when the response is not JSON
            or cannot be decoded.
        """
        if self._cached_body is not _UNSET:
            return self._cached_body
        # Reuse the module-level helper so the content-type / decode
        # logic lives in exactly one place. The helper never raises and
        # never calls ``response.json()`` for non-JSON content-types,
        # which keeps this safe for the debug-logging caller.
        body = _safe_response_body(self._response)
        # Only cache successful parses. A ``None`` result either means
        # "not JSON content-type" (cheap to recompute) or "malformed
        # JSON" (we want a later ``.json()`` to still raise rather than
        # silently return ``None`` from cache).
        if body is not None:
            self._cached_body = body
        return body

    def json(self) -> Dict[str, Any]:
        """Return the parsed JSON body of the response.

        Cached on first successful parse; subsequent calls return the
        cached value without touching ``self._response.json()`` again
        (issue #16). Exception behaviour matches the pre-#16 contract
        -- callers that previously got a ``ValueError`` on a malformed
        body still do.

        Returns:
            Parsed JSON body of the response.

        Raises:
            ValueError: When the response body is not valid JSON.
        """
        if self._cached_body is _UNSET:
            # ``self._response.json()`` raises ``ValueError`` (or its
            # ``requests.exceptions.JSONDecodeError`` subclass) on
            # malformed bodies; let that propagate so existing callers
            # see the same exception shape they used to.
            self._cached_body = self._response.json()
        return self._cached_body

    def text(self) -> str:
        """Return text data from response."""
        return self._response.text

    @property
    def data(self) -> Dict[str, Any]:
        """Cached parsed JSON body (alias for ``json()``).

        First access parses; subsequent accesses return the cached
        object, so idioms like ``if r.data and r.data.get('x'):`` only
        pay the parse cost once (issue #16). Shares its cache with
        ``json()`` and the internal ``_safe_body()`` debug-logging
        path -- ``self._response.json()`` is called at most once per
        response across all three.

        Returns:
            Parsed JSON body of the response.

        Raises:
            ValueError: When the response body is not valid JSON.
        """
        return self.json()

    def __repr__(self) -> str:
        """Status only: the body may hold personal data (issue #256)."""
        return f"AlmaResponse(status_code={self.status_code}, success={self.success})"


class _MaskedMessage:
    """Mixin: ``str()`` / ``repr()`` of an error mask personal data (issue #256).

    The message is built from request paths and Alma's own error text, which
    can carry a user ID or an email. What is *shown* (a traceback, a log
    line, ``print(exc)``) goes through :func:`almaapitk.redact_text`;
    ``exc.args`` keep the raw message for code that needs it.
    """

    def __str__(self) -> str:
        return redact_text(super().__str__())

    def __repr__(self) -> str:
        return f"{type(self).__name__}({str(self)!r})"


class AlmaAPIError(_MaskedMessage, Exception):
    """General Alma API error.

    Carries the HTTP status, the underlying ``requests.Response``, and --
    when the failing response body included an Alma ``errorList`` payload --
    the per-error ``trackingId`` and ``errorCode`` Ex Libris support uses
    to investigate cases (issue #10). Both fields default to safe
    sentinels (``None`` / ``""``) so call sites that construct exceptions
    without a parsed body (tests, the typed-subclass constructors, the
    legacy ``(message, status_code, response)`` positional path used
    pre-#10) keep working unchanged.

    Attributes:
        status_code: HTTP status code of the failing response, or ``None``
            for synthetic errors raised outside the response handler.
        response: The underlying ``requests.Response`` (or test double).
        tracking_id: The ``trackingId`` field from
            ``errorList.error[0]``. ``None`` when the body had no
            ``errorList`` or no trackingId entry.
        alma_code: The ``errorCode`` field from ``errorList.error[0]``,
            normalised to ``str``. Empty string when no code was present
            -- chosen over ``None`` so log formatters can interpolate it
            without a falsy guard.
    """

    def __init__(
        self,
        message: str,
        status_code: int = None,
        response=None,
        tracking_id: Optional[str] = None,
        alma_code: str = "",
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response = response
        self.tracking_id = tracking_id
        self.alma_code = alma_code

class AlmaValidationError(_MaskedMessage, ValueError):
    """Validation error for Alma API requests."""
    pass


# -----------------------------------------------------------------------------
# Typed AlmaAPIError subclasses (issue #9)
#
# These specialise ``AlmaAPIError`` so domain code can branch on exception
# *type* instead of inspecting error message strings or status codes inline.
# Every subclass keeps the same ``(message, status_code, response)``
# constructor signature as ``AlmaAPIError`` so existing
# ``except AlmaAPIError:`` blocks continue to catch them transparently.
# -----------------------------------------------------------------------------

class AlmaAuthenticationError(AlmaAPIError):
    """API authentication failed (HTTP 401)."""
    pass


class AlmaRateLimitError(AlmaAPIError):
    """Alma API rate limit exceeded (HTTP 429)."""
    pass


class AlmaServerError(AlmaAPIError):
    """Alma server-side error (HTTP 5xx)."""
    pass


class AlmaResourceNotFoundError(AlmaAPIError):
    """Requested Alma resource was not found (HTTP 404)."""
    pass


class AlmaDuplicateInvoiceError(AlmaAPIError):
    """Invoice already exists for the given vendor (Alma error code 402459)."""
    pass


class AlmaInvalidPolModeError(AlmaAPIError):
    """POL is not in the right mode for the requested operation (Alma error code 40166411)."""
    pass


# -----------------------------------------------------------------------------
# Resource-sharing (borrowing) create outcomes (issue #198)
#
# ``POST /almaws/v1/users/{user_id}/resource-sharing-requests`` fails with a
# small set of Alma codes a caller needs to tell apart. Each gets its own
# type under ``AlmaRSRequestError`` (catch that for "any of these"). They are
# mapped only on that surface; see ``_RS_CREATE_ERROR_CODES``.
# -----------------------------------------------------------------------------

class AlmaRSRequestError(AlmaAPIError):
    """Base for the typed resource-sharing create outcomes (issue #198).

    Never raised itself; catch it to handle every subclass below at once.
    """
    pass


class AlmaRSDuplicateRequestError(AlmaRSRequestError):
    """Patron already has this request (Alma error code 402362).

    May be an earlier attempt of the same request that timed out; see
    ``Users.create_user_rs_request(..., reconcile=True)``.
    """
    pass


class AlmaRSAvailabilityWarningError(AlmaRSRequestError):
    """The institution's own inventory has services for the title (Alma error code 401604).

    A warning that blocks the create (HTTP 400). Retrying with
    ``override_blocks=True`` sends the request anyway; do that only as a
    deliberate decision.
    """
    pass


class AlmaRSInvalidPickupLocationError(AlmaRSRequestError):
    """The selected pickup location is not valid (Alma error code 401929)."""
    pass


class AlmaRSMissingArticleFieldsError(AlmaRSRequestError):
    """Mandatory article fields are missing (Alma error code 401930).

    Alma asks for ``journal_title``, ``year`` and ``author`` on an article
    request.
    """
    pass


class AlmaRSPatronNotAffiliatedError(AlmaRSRequestError):
    """Patron is not affiliated with a resource sharing library (Alma error code 401768)."""
    pass


class AlmaAnalyticsStalledError(AlmaAPIError):
    """An Analytics report stopped making progress (issue #229).

    Raised by ``Analytics.fetch_report_rows()`` when Alma keeps answering
    ``IsFinished=false`` without new rows for too many pages or too long,
    or when the caller's ``max_pages`` cap is exceeded.
    """
    pass


class AlmaOperationCancelled(AlmaAPIError):
    """The caller's ``should_stop`` callback asked to stop (issue #229)."""
    pass


class AlmaTimeoutError(AlmaAPIError, requests.exceptions.Timeout):
    """The HTTP request to Alma timed out (issue #196).

    Wraps ``requests`` connect / read timeouts. It also subclasses
    ``requests.exceptions.Timeout`` so handlers written for the raw
    ``requests`` exception, raised before this type existed, still catch it.

    Attributes:
        method: HTTP verb of the request that timed out.
        endpoint: Endpoint of the request that timed out.
        timeout: The timeout in seconds that was exceeded.
        request_sent: ``False`` for a connect timeout (the request never
            reached Alma, so retrying is safe). ``True`` for a read timeout:
            Alma received the request and may still have acted on it, so a
            write may have succeeded.
    """

    def __init__(
        self,
        message: str,
        *,
        method: str = "",
        endpoint: str = "",
        timeout: Optional[float] = None,
        request_sent: bool = True,
    ):
        super().__init__(message)
        self.method = method
        self.endpoint = endpoint
        self.timeout = timeout
        self.request_sent = request_sent


class CredentialError(AlmaValidationError):
    """No API key could be resolved for the client (issue #143).

    Raised by ``AlmaAPIClient`` when neither an explicit ``api_key=``
    argument nor the environment-variable fallback supplies a key.

    Subclasses ``AlmaValidationError`` (and therefore ``ValueError``) so
    that callers who caught the old bare ``ValueError`` on a missing key
    continue to work unchanged.
    """
    pass


def _timeout_request_sent(
    error: requests.exceptions.RequestException,
) -> Optional[bool]:
    """Classify a ``requests`` error as a timeout (issue #196).

    Returns ``False`` for a connect timeout (the request never reached
    Alma), ``True`` for a read timeout (it did), and ``None`` when the error
    is not a timeout. Retried methods (GET/PUT/DELETE) that time out on
    every attempt surface as ``ConnectionError`` wrapping urllib3's
    ``MaxRetryError``, so the retry's ``reason`` is inspected too.
    """
    if isinstance(error, requests.exceptions.ConnectTimeout):
        return False
    if isinstance(error, requests.exceptions.Timeout):
        return True
    cause = error.args[0] if error.args else None
    reason = getattr(cause, "reason", None)
    if isinstance(reason, urllib3.exceptions.NewConnectionError):
        return None  # Refused / DNS failure; subclasses ConnectTimeoutError.
    if isinstance(reason, urllib3.exceptions.ConnectTimeoutError):
        return False
    if isinstance(reason, urllib3.exceptions.ReadTimeoutError):
        return True
    return None


# Mapping of Alma-specific error codes to typed exception subclasses.
# When the Alma response payload carries an ``errorList.error[].errorCode``
# entry that lives in this registry, ``_classify_error`` routes the raised
# exception to the mapped class. HTTP-status fallbacks (401, 404, 429, 5xx)
# are handled separately in ``_classify_error`` itself.
#
# Precedence (issue #205, decided 2026-11-10): the *operational* statuses
# 401, 429 and 5xx always outrank a body code. They tell the caller what to
# do next (fix credentials, back off and retry, treat as a server fault), and
# a mapped code must not turn a 429 into "not found" and defeat retry logic.
# For every other status (in practice 400/404) the code is the more specific
# signal, so a mapping here wins. Adding a code therefore only ever affects
# non-operational statuses.
#
# Pattern source: GitHub issue #9 (errors: map Alma error codes to
# specific exception subclasses).
ERROR_CODE_REGISTRY: Dict[str, type] = {
    "402459":   AlmaDuplicateInvoiceError,
    # NOTE (issues #194, #209): ``40166411`` is a *collision*. Five domain
    # swaggers (acq, bibs, conf, partners, users) publish it as the generic
    # "Param(eter) value is invalid"; the "PO Line is not in the right mode"
    # meaning is the acq-observed exception. The registry is keyed by code
    # alone, so ``_classify_error`` carries an endpoint-scoped override:
    # this POL mapping applies only on the acq surface (or when no URL is
    # available); every other surface gets the base ``AlmaAPIError``.
    "40166411": AlmaInvalidPolModeError,
    # Alma returns HTTP 400 + errorCode 401861 ("User with identifier ... was not
    # found") for a missing user_primary_id — NOT HTTP 404 — so status-fallback
    # never fires. Map the code explicitly. Discovered via SANDBOX smoke test
    # t-9-1 (chunk errors-mapping, 2026-05-04).
    "401861":   AlmaResourceNotFoundError,
    # Issue #90 swagger backfill (users domain). Alma returns HTTP 400 +
    # errorCode 60224 ("Organization institution not found") for GET/POST
    # /almaws/v1/users when the requested organization institution does not
    # exist. Documented in the Ex Libris users.json swagger; mapped here as
    # the proof-of-concept that swagger-driven harvesting (issue #90) can
    # replace ad-hoc registry growth.
    "60224":    AlmaResourceNotFoundError,
    # Issue #194 swagger cross-check (users domain). ``401890`` ("User with
    # identifier X of type Y was not found", HTTP 400) is the near-twin of the
    # already-mapped ``401861`` and is published on 18 users endpoints —
    # including ``POST /almaws/v1/users/{user_id}/resource-sharing-requests``.
    # Like ``401861`` it arrives as HTTP 400, so the 404 status-fallback never
    # fires; map it explicitly.
    "401890":   AlmaResourceNotFoundError,
    # Issue #198: resource-sharing (borrowing) create outcomes. Scoped to
    # that surface in ``_classify_error``; see ``_RS_CREATE_ERROR_CODES``.
    "402362":   AlmaRSDuplicateRequestError,
    "401604":   AlmaRSAvailabilityWarningError,
    "401929":   AlmaRSInvalidPickupLocationError,
    "401930":   AlmaRSMissingArticleFieldsError,
    "401768":   AlmaRSPatronNotAffiliatedError,
}

#: Codes mapped only on the user resource-sharing requests surface (issue
#: #198). 402362, 401604 and 401768 are published in the users swagger for
#: ``POST /users/{user_id}/resource-sharing-requests`` alone; 401929 and
#: 401930 were observed there and are in no swagger. Six-digit Alma codes are
#: not guaranteed unique across domains, so on any other surface they stay a
#: plain ``AlmaAPIError``. URL-less calls keep the mapping.
_RS_CREATE_ERROR_CODES = frozenset(
    {"402362", "401604", "401929", "401930", "401768"}
)


# --------------------------------------------------------------------------
# Code-table error surfacing (issue #194)
#
# Alma rejects a value that does not belong to the code table of the field it
# was sent for with a message whose own template rendering has failed::
#
#     Invalid field value. Field: [Ljava.lang.Object;@2f3cde3, Value: {1}
#
# ``[Ljava.lang.Object;@…`` is a Java array's ``toString()`` and ``{1}`` is an
# unsubstituted message-template placeholder — so Alma never names the
# offending field and the caller is left with a dead-end error. The client
# cannot recover the field name (it is not in the payload), but it *can* append
# the shortlist of likely culprits for the endpoint that was called.
#
# This is purely additive: it only ever runs on the error path, only when the
# mangled shape is detected, and it changes the exception *message* only — the
# exception class is still chosen by ``_classify_error``.
# --------------------------------------------------------------------------

#: Path fragment identifying the user resource-sharing (borrowing) surface.
_RS_REQUEST_PATH_MARKER = "/resource-sharing-requests"

#: Substrings that mark Alma's failed message-template rendering. Requiring one
#: of these (on top of the "Invalid field value" prefix) keeps the hint off
#: errors that *did* name their field and are therefore already actionable.
_MANGLED_FIELD_VALUE_MARKERS = ("[ljava.lang.object;", "{1}")

_CODE_TABLE_HINT_GENERIC = (
    " [almaapitk hint: Alma rejected a field value but failed to render which "
    "field (the '[Ljava.lang.Object;' / '{1}' fragments are an Alma "
    "message-template bug, not your data). Check every code-table value in the "
    "request body against the code table for *this* endpoint — the same "
    "conceptual field often uses different codes on different Alma surfaces.]"
)

_CODE_TABLE_HINT_RS_BORROWING = (
    " [almaapitk hint: Alma rejected a field value but failed to render which "
    "field. On the resource-sharing borrowing surface the usual culprits are "
    "'format', which expects PHYSICAL/DIGITAL (P/E are the purchase-request "
    "codes), and 'citation_type', which expects BK/CR/E_BK/E_CR (BOOK/"
    "JOURNAL are lending/purchase-side codes that now fail). The same error "
    "appears when a plain-string field ('owner', 'pickup_location_type') is "
    "wrapped in {'value': ...} or a code-table field is not — see "
    "almaapitk.build_user_rs_request, or pass validate=True to "
    "Users.create_user_rs_request to catch bad codes before the call.]"
)


def _is_rs_request_url(url: Optional[str]) -> bool:
    """Report whether a request URL targets the user RS-request surface.

    Args:
        url: Full request URL, or ``None`` / a non-string when unavailable
            (e.g. a mocked response object).

    Returns:
        ``True`` when the URL path contains the user resource-sharing
        requests fragment.
    """
    return isinstance(url, str) and _RS_REQUEST_PATH_MARKER in url


def _augment_code_table_error_message(
    error_msg: str, url: Optional[str] = None
) -> str:
    """Append an actionable hint to Alma's mangled "Invalid field value" error.

    Args:
        error_msg: Error message extracted from the Alma ``errorList`` payload.
        url: Full request URL, used to pick the endpoint-specific hint. May be
            ``None`` when the URL is unavailable.

    Returns:
        ``error_msg`` unchanged unless it matches the mangled
        "Invalid field value … [Ljava.lang.Object; … {1}" shape, in which case
        a bracketed ``[almaapitk hint: …]`` suffix naming the likely culprits
        is appended.

    Pattern source: GitHub issue #194, option 1 (better error surfacing).
    """
    if not isinstance(error_msg, str):
        return error_msg
    lowered = error_msg.lower()
    if "invalid field value" not in lowered:
        return error_msg
    if not any(marker in lowered for marker in _MANGLED_FIELD_VALUE_MARKERS):
        return error_msg
    if _is_rs_request_url(url):
        return error_msg + _CODE_TABLE_HINT_RS_BORROWING
    return error_msg + _CODE_TABLE_HINT_GENERIC


class AlmaAPIClient:
    """
    General abstract gateway to the Alma API.
    
    This class provides:
    - Environment management (SANDBOX/PRODUCTION)
    - Core HTTP methods (GET, POST, PUT, DELETE)
    - Authentication handling
    - Connection testing
    - Foundation for pluggable domain-specific classes
    - Direct access to the main areas: ``client.acq``, ``client.bibs``,
      ``client.users``, ``client.analytics`` and ``client.conf``
    
    This class is designed to be inherited or composed by specific domain classes
    (BiblioGraphicRecords, Users, Admin, etc.)
    """

    def __repr__(self) -> str:
        """Environment only: never the key or session headers (issue #256)."""
        return f"AlmaAPIClient(environment={getattr(self, 'environment', None)!r})"

    def __init__(
        self,
        environment: str = 'SANDBOX',
        *,
        api_key: Optional[str] = None,
        max_retries: int = DEFAULT_RETRY_TOTAL,
        backoff_factor: float = DEFAULT_RETRY_BACKOFF_FACTOR,
        retry: Optional[Retry] = None,
        timeout: Optional[float] = None,
        region: str = DEFAULT_REGION,
        host: Optional[str] = None,
        rate_limit: Optional[int] = None,
    ):
        """Initialize the API client.

        Args:
            environment: 'SANDBOX' or 'PRODUCTION'.
            api_key: Explicit API key. When given it is used verbatim and
                takes precedence over the environment variable. When
                ``None`` (the default) the key is read from the
                environment-variable fallback for ``environment``
                (``ALMA_SB_API_KEY`` for SANDBOX, ``ALMA_PROD_API_KEY``
                for PRODUCTION). Mirrors the ``OpenAI(api_key=...)`` /
                ``Anthropic(api_key=...)`` pattern and lets callers inject
                keys from a secrets manager, keyring, or CLI arg, or run
                two clients with different keys in one process (issue #143).
            max_retries: Total number of retries the mounted HTTPAdapter
                should attempt on retryable responses (429 and 5xx).
                Must be an ``int >= 0``. Ignored when ``retry`` is given.
                Each automatic retry is logged at WARNING ("Retrying
                request", with method, endpoint, attempt, reason and
                wait) and counts toward ``rate_limit`` like any other
                request (issue #318).
            backoff_factor: Exponential backoff multiplier passed to
                ``urllib3.util.Retry``. With ``backoff_factor=1`` the wait
                schedule between attempts is roughly 1s, 2s, 4s, ...
                Must be a non-negative number. Ignored when ``retry`` is
                given.
            retry: Optional fully-built ``urllib3.util.Retry`` instance.
                When supplied, it is used verbatim and ``max_retries`` /
                ``backoff_factor`` are ignored — this is the escape hatch
                for advanced callers who need to tune fields not exposed
                by the simple kwargs (allowed_methods, raise_on_status,
                etc.). Retries made by a caller's own policy are neither
                logged nor counted toward ``rate_limit``.
            timeout: Default per-request timeout in seconds. ``None``
                falls back to ``DEFAULT_REQUEST_TIMEOUT`` (60s). Must be
                a positive number when supplied. Per-call
                ``_request(..., timeout=...)`` overrides this on a
                request-by-request basis.
            region: Alma hosting region key. Must be one of the keys in
                ``REGION_HOSTS`` (``EU``, ``NA``, ``AP``, ``APS``, ``CA``,
                ``CN``). Defaults to ``"EU"`` for backward compatibility
                with all pre-#7 callers. Ignored when ``host`` is set.
            host: Override the resolved base URL with an arbitrary
                string. When non-``None`` this beats ``region`` entirely
                — useful for staging proxies, on-prem mirrors, and
                tests. The value is stored verbatim on
                ``self.base_url``.
            rate_limit: Client-side pace limit, in **requests per minute**.
                ``None`` (the default) turns it off. When set, the client
                keeps a rolling 60-second window of its request times and,
                before a request that would exceed the limit, waits until
                the oldest one leaves the window, logging a WARNING with
                the wait and how full the window is. Alma's published API
                governance thresholds are 50 requests/sec and 1500
                requests/min per institution in production, and 10
                requests/sec and 300 requests/min in Sandbox. The value is
                used as given, never capped to those numbers. The limit is
                per client instance in one process: separate processes or
                clients do not share a budget. Automatic retries count as
                requests and wait for room in the window too. Must be an
                ``int >= 1``.

        Raises:
            AlmaValidationError: If ``max_retries`` is negative or not an
                int, if ``backoff_factor`` is negative or not numeric,
                if ``timeout`` is non-positive or non-numeric, or if
                ``region`` is not a known key and ``host`` is not given,
                or if ``rate_limit`` is not ``None`` or an ``int >= 1``.

        Pattern source: GitHub issue #5 (HTTP: retry with exponential
        backoff for 429/5xx), issue #6 (HTTP: make timeout configurable;
        lower default from 300s to 60s), and issue #7 (HTTP: make
        region/host configurable).
        """
        self.environment = environment.upper()
        # Explicit key injection wins over the env-var fallback; resolved
        # in ``_load_configuration`` (issue #143).
        self._api_key_arg = api_key
        # Default per-request timeout. Per-call ``timeout=`` kwargs in
        # ``_request`` override this on a request-by-request basis. The
        # constructor kwarg lets callers opt into a longer ceiling for
        # workloads dominated by paged/long-running endpoints.
        self._validate_timeout(timeout)
        self.timeout = (
            timeout if timeout is not None else DEFAULT_REQUEST_TIMEOUT
        )
        # Validate retry knobs early so misconfiguration surfaces at
        # construction time rather than on the first network failure.
        if retry is None:
            self._validate_retry_kwargs(max_retries, backoff_factor)
        self._max_retries = max_retries
        self._backoff_factor = backoff_factor
        self._retry_override = retry
        # Region/host are stashed before ``_load_configuration`` so the
        # base-URL resolver can pick them up (issue #7). ``switch_environment``
        # also re-runs ``_load_configuration`` and must therefore see the
        # same values on ``self``.
        self._region = region
        self._host_override = host
        # Client-side pace limit (issue #8); off when ``None``.
        self._validate_rate_limit(rate_limit)
        self.rate_limit = rate_limit
        self._request_times: deque = deque()
        # Logger is set up first so ``_load_configuration`` can use
        # ``self.logger`` instead of ``print()``. Only ``self.environment``
        # (set above) is required for logger setup.
        self._setup_logger()
        self._load_configuration()
        self._setup_headers()
        self._setup_session()

    @staticmethod
    def _validate_rate_limit(rate_limit: Any) -> None:
        """Reject anything but ``None`` or a positive ``int`` (issue #8)."""
        if rate_limit is None:
            return
        if (not isinstance(rate_limit, int) or isinstance(rate_limit, bool)
                or rate_limit < 1):
            raise AlmaValidationError(
                f"rate_limit must be None or an int >= 1 (requests per "
                f"minute); got {rate_limit!r}"
            )

    def _enforce_rate_limit(self) -> None:
        """Wait if this request would exceed ``rate_limit`` per minute.

        Keeps a rolling window of request times; requests older than
        60 seconds leave it. When the window is full, sleeps until its
        oldest request leaves, logging a WARNING first. No-op when
        ``rate_limit`` is ``None``. Pattern source: issue #8.
        """
        if self.rate_limit is None:
            return
        times = self._request_times
        now = _monotonic()
        while times and now - times[0] >= RATE_LIMIT_WINDOW_SECONDS:
            times.popleft()
        if len(times) >= self.rate_limit:
            sleep_for = RATE_LIMIT_WINDOW_SECONDS - (now - times[0])
            if sleep_for > 0:
                self.logger.warning(
                    "Rate limit reached; waiting before next request",
                    rate_limit_per_min=self.rate_limit,
                    window_requests=len(times),
                    sleep_seconds=round(sleep_for, 3),
                )
                _sleep(sleep_for)
            now = _monotonic()
            while times and now - times[0] >= RATE_LIMIT_WINDOW_SECONDS:
                times.popleft()
        times.append(_monotonic())

    @staticmethod
    def _validate_retry_kwargs(max_retries: Any, backoff_factor: Any) -> None:
        """Validate the simple retry kwargs accepted by ``__init__``.

        Args:
            max_retries: Candidate value for the ``max_retries`` kwarg.
            backoff_factor: Candidate value for the ``backoff_factor``
                kwarg.

        Raises:
            AlmaValidationError: If either value falls outside its
                allowed domain.
        """
        # ``bool`` is a subclass of ``int`` in Python -- callers passing
        # ``True``/``False`` almost certainly mean to enable/disable the
        # feature, not to set a numeric retry count. Reject explicitly.
        if isinstance(max_retries, bool) or not isinstance(max_retries, int):
            raise AlmaValidationError(
                f"max_retries must be an int >= 0, got {type(max_retries).__name__}"
            )
        if max_retries < 0:
            raise AlmaValidationError(
                f"max_retries must be >= 0, got {max_retries}"
            )
        if isinstance(backoff_factor, bool) or not isinstance(
            backoff_factor, (int, float)
        ):
            raise AlmaValidationError(
                "backoff_factor must be a non-negative number, "
                f"got {type(backoff_factor).__name__}"
            )
        if backoff_factor < 0:
            raise AlmaValidationError(
                f"backoff_factor must be >= 0, got {backoff_factor}"
            )

    @staticmethod
    def _validate_timeout(timeout: Any) -> None:
        """Validate the ``timeout`` constructor kwarg.

        ``None`` is allowed and means "fall back to the module default".
        Anything else must be a positive ``int`` or ``float``. ``bool``
        is a subclass of ``int`` in Python -- callers passing
        ``True``/``False`` almost certainly mean to enable/disable the
        feature, not to set a numeric timeout, so it is rejected
        explicitly.

        Args:
            timeout: Candidate value for the ``timeout`` kwarg.

        Raises:
            AlmaValidationError: If ``timeout`` is not ``None`` and is
                not a positive ``int``/``float`` (excluding ``bool``).
        """
        if timeout is None:
            return
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise AlmaValidationError(
                "timeout must be a positive number or None, "
                f"got {type(timeout).__name__}"
            )
        if timeout <= 0:
            raise AlmaValidationError(
                f"timeout must be > 0, got {timeout}"
            )

    @staticmethod
    def _build_retry(
        max_retries: int,
        backoff_factor: float,
        status_forcelist: Tuple[int, ...] = DEFAULT_RETRY_STATUS_FORCELIST,
    ) -> Retry:
        """Construct the default ``urllib3.util.Retry`` policy.

        Args:
            max_retries: Total number of retry attempts.
            backoff_factor: Exponential backoff multiplier.
            status_forcelist: HTTP statuses to retry.

        Returns:
            A configured ``Retry`` instance with the project defaults
            applied (status forcelist, allowed methods, Retry-After
            header respected). ``raise_on_status=False`` makes urllib3
            hand back the last response once the retries run out, so
            ``_handle_response`` raises a typed ``AlmaAPIError`` with
            Alma's tracking ID instead of a raw ``RetryError`` (#208).
            A ``Retry-After`` header is honoured for at most
            ``DEFAULT_RETRY_AFTER_MAX`` seconds per wait (#229).
        """
        return _BoundedRetry(
            total=max_retries,
            status_forcelist=list(status_forcelist),
            backoff_factor=backoff_factor,
            allowed_methods=DEFAULT_RETRY_ALLOWED_METHODS,
            respect_retry_after_header=True,
            raise_on_status=False,
        )

    def _setup_logger(self) -> None:
        """Setup comprehensive logger for API client."""
        self.logger = get_logger('api_client', environment=self.environment)

    def _setup_session(self) -> None:
        """Create a persistent ``requests.Session`` for connection pooling.

        Holding a single session for the lifetime of the client lets the
        underlying ``urllib3`` connection pool reuse TCP+TLS connections
        across calls instead of paying a fresh handshake per request. It
        also gives downstream improvements (retry adapters, rate limiting,
        context-manager support) a single mount point.

        Mounts an ``HTTPAdapter`` with a ``urllib3.util.Retry`` policy so
        transient 429/5xx responses from Alma are retried with
        exponential backoff and ``Retry-After`` header awareness — long
        paged jobs no longer have to be re-run from scratch when a single
        intermediate response trips the rate limiter (issue #5).

        Pattern source: GitHub issue #3 (HTTP: persistent requests.Session)
        and issue #5 (HTTP: add retry with exponential backoff for
        429/5xx).
        """
        self._session = requests.Session()
        # Default headers live on the session; per-call ``custom_headers``
        # still wins via the per-call ``headers=`` kwarg passed to
        # ``self._session.request(...)``.
        self._session.headers.update(self.default_headers)

        # Mount the retry-aware HTTPAdapter on both schemes. ``http://``
        # is included for completeness even though Alma's public API is
        # HTTPS-only -- a misconfigured base URL or a future on-prem
        # variant should still benefit from the same retry policy.
        retry_policy = (
            self._isolate_retry_override(self._retry_override)
            if self._retry_override is not None
            else self._build_retry(self._max_retries, self._backoff_factor)
        )
        self._attach_retry_hooks(retry_policy)
        adapter = HTTPAdapter(max_retries=retry_policy)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

        # Issue #208: no retry on a 500 from Analytics. A caller-supplied
        # ``retry=`` policy is used verbatim everywhere, analytics included.
        if self._retry_override is None:
            analytics_retry = self._build_retry(
                self._max_retries, self._backoff_factor,
                ANALYTICS_RETRY_STATUS_FORCELIST,
            )
            self._attach_retry_hooks(analytics_retry)
            self._session.mount(
                self._build_url(ANALYTICS_ENDPOINT_PREFIX),
                HTTPAdapter(max_retries=analytics_retry),
            )

    @staticmethod
    def _isolate_retry_override(retry_policy: Retry) -> Retry:
        """Return a caller's ``retry=`` policy, cut loose from other clients.

        A ``_BoundedRetry`` taken from another client's adapter carries that
        client's log and pace hooks (issue #318). It is copied with the hooks
        cleared, leaving the original alone, so this client's retries never
        log or count on the other client. Any other policy is used as given.
        """
        if not isinstance(retry_policy, _BoundedRetry):
            return retry_policy
        isolated = retry_policy.new()
        isolated.on_retry = None
        isolated.before_retry = None
        return isolated

    def _attach_retry_hooks(self, retry_policy: Retry) -> None:
        """Make the library's own retries visible and paced (issue #318).

        A caller's own ``retry=`` object is left untouched, even a
        ``_BoundedRetry`` taken from another client's adapter: rewiring it
        would send that client's retries to this one's log and pace limit.
        """
        if self._retry_override is None and isinstance(retry_policy, _BoundedRetry):
            retry_policy.on_retry = self._log_retry
            retry_policy.before_retry = self._enforce_rate_limit

    def _log_retry(self, method: Optional[str], url: Optional[str],
                   reason: str, attempt: int, wait: float) -> None:
        """Log one automatic retry at WARNING (issue #318).

        Gives the endpoint without the query string or host, so neither
        the key nor query parameters reach the log.
        """
        path = urlsplit(url or "").path
        base_path = urlsplit(self.base_url).path.rstrip("/")
        if base_path and path.startswith(base_path):
            path = path[len(base_path):]
        self.logger.warning(
            "Retrying request",
            method=method,
            endpoint=path.lstrip("/"),
            attempt=attempt,
            reason=reason,
            wait_seconds=round(wait, 3),
        )

    def _load_configuration(self) -> None:
        """Load configuration based on environment.

        Resolves ``self.api_key`` from the explicit ``api_key=``
        constructor argument when given, otherwise from the
        environment-variable fallback (``ALMA_SB_API_KEY`` /
        ``ALMA_PROD_API_KEY``), and ``self.base_url`` from either an
        explicit ``host`` override or a ``region`` lookup against
        ``REGION_HOSTS`` (issues #7, #143).

        Raises:
            ValueError: If ``environment`` is not SANDBOX/PRODUCTION.
            CredentialError: If no API key is supplied via ``api_key=``
                or the environment-variable fallback.
            AlmaValidationError: If ``region`` is not a known
                ``REGION_HOSTS`` key and no ``host`` override was given.
        """
        env_var = DEFAULT_API_KEY_ENV_VAR.get(self.environment)
        if env_var is None:
            raise ValueError("Environment must be 'SANDBOX' or 'PRODUCTION'")
        # Explicit injection beats the ambient env var; either satisfies
        # the requirement. A missing key is a clear, named error rather
        # than a silent surprise on the first request (issue #143).
        self.api_key = self._api_key_arg or os.getenv(env_var)
        if not self.api_key:
            raise CredentialError(
                f"No API key for {self.environment}. Pass api_key=... to "
                f"AlmaAPIClient(...) or set the {env_var} environment variable."
            )

        # Base URL resolution (issue #7):
        # - ``host`` (when set) wins outright; advanced callers passing
        #   their own URL (staging proxies, on-prem mirrors, tests) get
        #   exactly what they asked for, with no further validation
        #   beyond it being non-None.
        # - Otherwise look up ``region`` in ``REGION_HOSTS``. An unknown
        #   key is surfaced as ``AlmaValidationError`` with a list of the
        #   accepted keys so the user can self-correct.
        if self._host_override is not None:
            self.base_url = self._host_override
        else:
            if self._region not in REGION_HOSTS:
                raise AlmaValidationError(
                    f"Unknown region {self._region!r}. "
                    f"Valid regions: {sorted(REGION_HOSTS.keys())}. "
                    "Pass host='<full-url>' to bypass region lookup."
                )
            self.base_url = REGION_HOSTS[self._region]

        self.logger.info(f"Configured for {self.environment} environment")
    
    def _setup_headers(self) -> None:
        """Setup default headers for API requests."""
        self.default_headers = {
            'Authorization': f'apikey {self.api_key}',
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        }
    
    def _build_url(self, endpoint: str) -> str:
        """Build full URL from endpoint."""
        return f"{self.base_url}/{endpoint.lstrip('/')}"
    
    def _prepare_headers(self, content_type: Optional[str] = None) -> Dict[str, str]:
        """Prepare headers for request, optionally overriding content type."""
        headers = self.default_headers.copy()
        if content_type:
            headers['Content-Type'] = content_type
            if content_type == 'application/xml':
                headers['Accept'] = 'application/xml'
        return headers
    
    def _classify_error(
        self,
        status_code: int,
        alma_code: Optional[str],
        url: Optional[str] = None,
    ) -> type:
        """Pick the most specific ``AlmaAPIError`` subclass for an error.

        Resolution order:

        1. Operational statuses win over any body code (issue #205):

           - ``401`` -> ``AlmaAuthenticationError``
           - ``429`` -> ``AlmaRateLimitError``
           - ``5xx`` -> ``AlmaServerError``

        2. If ``alma_code`` is one of the codes Alma publishes with different
           meanings on different endpoints, and ``url`` identifies the
           endpoint, the endpoint-scoped meaning wins (issue #194). The
           resource-sharing create codes (issue #198) are typed only on the
           user RS-requests surface.
        3. If ``alma_code`` is in ``ERROR_CODE_REGISTRY``, return the mapped
           subclass. For non-operational statuses the code is more specific
           than the status.
        4. Otherwise: ``404`` -> ``AlmaResourceNotFoundError``; anything
           else -> bare ``AlmaAPIError``.

        Args:
            status_code: HTTP status code of the failing response.
            alma_code: Alma-specific error code extracted from the
                response body's ``errorList.error[0].errorCode``, or
                ``None`` if no such code was present.
            url: Full URL of the failing request, when available. Only used
                to resolve cross-domain error-code collisions; ``None``
                (the default) reproduces the pre-#194 behaviour exactly.

        Returns:
            The most specific ``AlmaAPIError`` subclass to raise.

        Pattern source: GitHub issue #9.
        """
        # Operational statuses first (issue #205): a mapped body code must
        # not hide "back off" / "bad credentials" / "server fault".
        if status_code == 401:
            return AlmaAuthenticationError
        if status_code == 429:
            return AlmaRateLimitError
        if 500 <= status_code < 600:
            return AlmaServerError

        # Collision guard (issues #194, #209): five domain swaggers (acq,
        # bibs, conf, partners, users) all publish ``40166411`` as the
        # generic "Param(eter) value is invalid"; the PO-line-mode meaning
        # is the narrow exception observed on acq endpoints. POL meaning is
        # therefore kept only on the acq surface — and for URL-less legacy
        # calls, preserving the issue-#194 pins — and every other surface
        # gets the base class.
        if (
            alma_code == "40166411"
            and url is not None
            and "/acq/" not in url
        ):
            return AlmaAPIError

        # Issue #198: the resource-sharing create codes are typed only on the
        # user RS-requests surface (or when no URL is available).
        if (
            alma_code in _RS_CREATE_ERROR_CODES
            and url is not None
            and not _is_rs_request_url(url)
        ):
            return AlmaAPIError

        if alma_code is not None and alma_code in ERROR_CODE_REGISTRY:
            return ERROR_CODE_REGISTRY[alma_code]

        if status_code == 404:
            return AlmaResourceNotFoundError
        return AlmaAPIError

    @staticmethod
    def _extract_alma_error_fields(response_or_wrapper):
        """Pull ``(error_msg, alma_code, tracking_id)`` from an error response.

        Centralises the JSON-body / ``errorList.error[0]`` traversal that
        used to live inline in ``_handle_response``. Splitting it out lets
        ``_handle_response`` stay readable and gives the parsing logic a
        single, unit-testable home.

        Accepts either a raw ``requests.Response`` (legacy direct callers,
        tests) or an ``AlmaResponse`` wrapper. When an ``AlmaResponse`` is
        passed, the cached body is reused so ``response.json()`` is not
        called a second time on the error path -- this preserves the
        "parse at most once per response" contract from issue #16.

        Returns:
            Tuple of ``(error_msg, alma_code, tracking_id)``:

            - ``error_msg``: human-readable message; falls back to
              ``"HTTP <status>"`` when no message can be extracted.
            - ``alma_code``: ``str`` form of ``errorList.error[0].errorCode``,
              or ``None`` when no recognisable code is present. Always
              normalised to ``str`` so ``ERROR_CODE_REGISTRY`` lookups
              don't hinge on whether Alma returned a number or a string.
            - ``tracking_id``: ``trackingId`` value from the same payload,
              or ``None``. Ex Libris support uses this to look up the
              individual server-side request when investigating a case
              (issue #10).

        The parsing is best-effort: any exception while traversing the
        body collapses to ``(error_msg-from-text, None, None)`` so that a
        malformed response can never mask the original API error.
        """
        if isinstance(response_or_wrapper, AlmaResponse):
            wrapper = response_or_wrapper
            response = wrapper._response
            error_data = wrapper._safe_body()
        else:
            wrapper = None
            response = response_or_wrapper
            error_data = _safe_response_body(response)

        error_msg = f"HTTP {response.status_code}"
        alma_code: Optional[str] = None
        tracking_id: Optional[str] = None
        try:
            if isinstance(error_data, dict):
                if 'errorList' in error_data and 'error' in error_data['errorList']:
                    errors = error_data['errorList']['error']
                    if isinstance(errors, list) and errors:
                        first_error = errors[0]
                    elif isinstance(errors, dict):
                        first_error = errors
                    else:
                        first_error = None
                    if isinstance(first_error, dict):
                        error_msg = first_error.get('errorMessage', error_msg)
                        raw_code = first_error.get('errorCode')
                        # Alma sometimes returns numeric codes; normalise
                        # to ``str`` so registry lookups are uniform.
                        if raw_code is not None:
                            alma_code = str(raw_code)
                        # ``trackingId`` is opaque -- keep it verbatim so
                        # operators can quote it back to Ex Libris support.
                        raw_tracking = first_error.get('trackingId')
                        if raw_tracking is not None:
                            tracking_id = raw_tracking
            else:
                # Non-JSON or empty body -- fall back to text.
                error_msg = response.text[:200] if response.text else error_msg
        except (KeyError, AttributeError, TypeError, IndexError):
            # Defensive: never let response-parsing errors mask the
            # original API error. Narrow-to-traversal errors only --
            # ``KeyboardInterrupt`` and ``SystemExit`` must still
            # propagate (issue #16).
            error_msg = response.text[:200] if response.text else error_msg

        return error_msg, alma_code, tracking_id

    def _handle_response(self, response_or_wrapper):
        """
        Handle response and convert to AlmaResponse for compatibility.

        Accepts either a raw ``requests.Response`` (legacy callers) or an
        already-built ``AlmaResponse`` (the new ``_request`` path, which
        creates the wrapper up front so the JSON body is parsed at most
        once across the success / error / debug-logging paths -- issue
        #16).

        Args:
            response_or_wrapper: ``requests.Response`` or ``AlmaResponse``.

        Returns:
            AlmaResponse object.

        Raises:
            AlmaAPIError: If the response indicates an error. The actual
                exception class raised is selected by ``_classify_error``
                based on Alma error code (when present) or HTTP status,
                so callers can branch on type via ``except`` clauses
                without parsing message strings (issue #9). The raised
                exception also carries ``tracking_id`` and ``alma_code``
                attributes extracted from the same ``errorList.error[0]``
                payload so log lines and operator hand-offs to Ex Libris
                support can quote the per-request trackingId (issue #10).
                When Alma returns its mangled "Invalid field value ...
                [Ljava.lang.Object; ... {1}" message — which names no field
                at all — an ``[almaapitk hint: ...]`` suffix listing the
                likely code-table culprits for the called endpoint is
                appended to the message (issue #194). Message-only: the
                exception class and attributes are unchanged.
        """
        if isinstance(response_or_wrapper, AlmaResponse):
            alma_response = response_or_wrapper
        else:
            alma_response = AlmaResponse(response_or_wrapper)

        if not alma_response.success:
            error_msg, alma_code, tracking_id = self._extract_alma_error_fields(
                alma_response
            )
            # The request URL disambiguates cross-domain error codes and picks
            # the endpoint-specific code-table hint (issue #194). Guarded with
            # ``getattr`` because ``_handle_response`` also accepts response
            # doubles that may not expose ``url``.
            request_url = getattr(alma_response._response, "url", None)
            error_msg = _augment_code_table_error_message(
                error_msg, request_url
            )
            exc_class = self._classify_error(
                alma_response.status_code, alma_code, request_url
            )
            # ``alma_code`` is normalised to "" on the exception (the
            # default in ``AlmaAPIError.__init__``) so log formatters can
            # interpolate it without a None-guard. ``tracking_id`` stays
            # ``None`` when missing because there's no sensible empty
            # tracking value to hand to support.
            raise exc_class(
                error_msg,
                alma_response.status_code,
                alma_response._response,
                tracking_id=tracking_id,
                alma_code=alma_code if alma_code is not None else "",
            )

        return alma_response


    # Core HTTP Methods - These are the foundation for all API interactions

    def _request(self, method: str, endpoint: str, *,
                 params: Optional[Dict] = None,
                 data: Any = None,
                 content_type: Optional[str] = None,
                 custom_headers: Optional[Dict] = None,
                 timeout: Optional[float] = None) -> AlmaResponse:
        """
        Single chokepoint for all HTTP requests to the Alma API.

        Replaces the near-duplicate bodies of ``get``/``post``/``put``/``delete``
        so cross-cutting concerns (timeout, retry, rate-limit, body redaction,
        header injection) live in one place. Per the proposal in issue #4,
        this is the only method in the client that should call
        ``self._session.request``.

        Args:
            method: HTTP verb ('GET', 'POST', 'PUT', 'DELETE').
            endpoint: API endpoint (e.g., 'almaws/v1/bibs/123456').
            params: Query parameters.
            data: Request body. ``dict`` is sent as JSON unless
                ``content_type`` overrides; any other type goes via ``data=``.
            content_type: Override Content-Type (e.g., 'application/xml').
                When set, ``data`` is sent verbatim via the ``data=`` kwarg
                regardless of its Python type.
            custom_headers: Additional/overriding per-call headers.
            timeout: Override the default per-request timeout (seconds).
                When ``None``, ``self.timeout`` is used.

        Returns:
            AlmaResponse wrapping the underlying ``requests.Response``.

        Raises:
            AlmaAPIError: When ``_handle_response`` rejects the response.

        Pattern source: GitHub issue #4 (HTTP: consolidate verbs into _request).
        """
        # Issue #13: refuse to issue HTTP after ``close()`` has run. A
        # ``None`` session is the documented sentinel for "this client
        # has been closed"; we surface this as a clear ``AlmaAPIError``
        # rather than letting an ``AttributeError`` bubble out of the
        # session call below.
        if getattr(self, "_session", None) is None:
            raise AlmaAPIError(
                "AlmaAPIClient has been closed; construct a new client "
                "instance to make further API calls."
            )

        self._validate_timeout(timeout)
        # Issue #8: client-side pace limit, before anything hits the wire.
        self._enforce_rate_limit()

        url = self._build_url(endpoint)
        headers = self._prepare_headers(content_type)
        if custom_headers:
            headers.update(custom_headers)

        # Log the outgoing request. Body is included only when present so
        # the logger's redaction layer can decide what to scrub.
        self.logger.log_request(
            method, endpoint, params=params, headers=headers, body=data
        )

        # Detailed request body trace (DEBUG, opt-in). The helper no-ops
        # unless ``log_bodies`` is enabled, since bodies carry PII (#142).
        if isinstance(data, dict) and not content_type:
            self.logger.log_request_body(method, endpoint, data)

        # Build the kwargs for ``Session.request``. Dict bodies without an
        # explicit content_type go via ``json=`` so requests sets the
        # Content-Type to application/json correctly; everything else goes
        # via ``data=``. This preserves the prior per-verb dispatch.
        effective_timeout = timeout if timeout is not None else self.timeout
        request_kwargs: Dict[str, Any] = {
            'headers': headers,
            'params': params,
            'timeout': effective_timeout,
        }
        if isinstance(data, dict) and not content_type:
            request_kwargs['json'] = data
        elif data is not None:
            request_kwargs['data'] = data

        # Route through self._session so TCP+TLS connections are pooled
        # across calls (issue #3).
        start_time = time.time()
        try:
            response = self._session.request(method, url, **request_kwargs)
        except (requests.exceptions.Timeout,
                requests.exceptions.ConnectionError) as e:
            # Issue #196: surface a typed error that says whether Alma got
            # the request. A read timeout on a write is ambiguous: Alma may
            # have created the record after the client gave up.
            request_sent = _timeout_request_sent(e)
            if request_sent is None:
                # A connection error that is not a timeout: re-raised as its
                # own type, with the URL in it (and in its chain) masked
                # (issue #256: a traceback prints every chained message).
                masked = masked_exception(e)
                if masked is e:
                    raise
                raise masked from (masked.__cause__ or masked.__context__)
            self.logger.error(
                "Alma request timed out",
                method=method,
                endpoint=endpoint,
                timeout=effective_timeout,
                request_sent=request_sent,
            )
            raise AlmaTimeoutError(
                f"{method} {endpoint} timed out after {effective_timeout}s "
                + ("(request reached Alma; outcome unknown)"
                   if request_sent else "(request was not sent)"),
                method=method,
                endpoint=endpoint,
                timeout=effective_timeout,
                request_sent=request_sent,
            ) from masked_exception(e)  # issue #256: the cause prints the URL
        except requests.exceptions.RetryError as e:
            # Issue #208: only a caller-supplied ``retry=`` policy with
            # ``raise_on_status=True`` gets here; the default policy returns
            # the last response instead. Keep the error contract anyway.
            self.logger.error(
                "Alma request failed after retries",
                method=method,
                endpoint=endpoint,
            )
            raise AlmaServerError(
                f"{method} {endpoint} failed after retries: {e}"
            ) from masked_exception(e)  # issue #256: the cause prints the URL
        duration_ms = (time.time() - start_time) * 1000

        # Log the response (status + timing). The detailed body trace below
        # is DEBUG-only and gated on a successful JSON parse.
        self.logger.log_response(response, duration_ms=duration_ms)

        # Build the AlmaResponse up front so the JSON body is parsed at
        # most once across the debug-logging, success, and error paths
        # (issue #16). All three paths read through ``_safe_body()``,
        # which caches on first call.
        alma_response = AlmaResponse(response)

        # Detailed response body trace (DEBUG, opt-in). The helper no-ops
        # unless ``log_bodies`` is enabled; a single user lookup returns
        # the whole patron record (#142). ``_safe_body()`` is cached, so
        # ``_handle_response`` below reuses this parse.
        if self.logger.should_log_bodies():
            response_body = alma_response._safe_body()
            if response_body:
                self.logger.log_response_body(
                    method, endpoint, response.status_code, response_body
                )

        return self._handle_response(alma_response)

    def get(self, endpoint: str, params: Optional[Dict] = None,
            custom_headers: Optional[Dict] = None,
            timeout: Optional[float] = None) -> AlmaResponse:
        """
        Make a GET request.

        Args:
            endpoint: API endpoint (e.g., 'almaws/v1/bibs/123456')
            params: Query parameters
            custom_headers: Additional headers
            timeout: Per-call timeout in seconds; ``None`` uses the
                client default (issue #196).

        Returns:
            AlmaResponse object
        """
        return self._request(
            'GET', endpoint, params=params, custom_headers=custom_headers,
            timeout=timeout,
        )

    def post(self, endpoint: str, data: Any = None, params: Optional[Dict] = None,
             content_type: Optional[str] = None,
             custom_headers: Optional[Dict] = None,
             timeout: Optional[float] = None) -> requests.Response:
        """
        Make a POST request.

        Args:
            endpoint: API endpoint
            data: Request body (dict for JSON, str for XML)
            params: Query parameters
            content_type: Override content type ('application/xml', etc.)
            custom_headers: Additional headers
            timeout: Per-call timeout in seconds; ``None`` uses the
                client default (issue #196).

        Returns:
            AlmaResponse object
        """
        return self._request(
            'POST', endpoint,
            params=params, data=data,
            content_type=content_type, custom_headers=custom_headers,
            timeout=timeout,
        )

    def put(self, endpoint: str, data: Any = None, params: Optional[Dict] = None,
            content_type: Optional[str] = None,
            custom_headers: Optional[Dict] = None,
            timeout: Optional[float] = None) -> AlmaResponse:
        """
        Make a PUT request.

        Args:
            endpoint: API endpoint
            data: Request body (dict for JSON, str for XML)
            params: Query parameters
            content_type: Override content type ('application/xml', etc.)
            custom_headers: Additional headers
            timeout: Per-call timeout in seconds; ``None`` uses the
                client default (issue #196).

        Returns:
            AlmaResponse object
        """
        return self._request(
            'PUT', endpoint,
            params=params, data=data,
            content_type=content_type, custom_headers=custom_headers,
            timeout=timeout,
        )

    def delete(self, endpoint: str, params: Optional[Dict] = None,
               custom_headers: Optional[Dict] = None,
               timeout: Optional[float] = None) -> AlmaResponse:
        """
        Make a DELETE request.

        Args:
            endpoint: API endpoint
            params: Query parameters
            custom_headers: Additional headers
            timeout: Per-call timeout in seconds; ``None`` uses the
                client default (issue #196).

        Returns:
            AlmaResponse object
        """
        return self._request(
            'DELETE', endpoint,
            params=params, custom_headers=custom_headers,
            timeout=timeout,
        )

    #: HTTP methods ``raw_request`` accepts (the verbs Alma's REST API uses).
    RAW_REQUEST_METHODS = frozenset({"GET", "POST", "PUT", "DELETE"})

    def raw_request(
        self,
        method: str,
        endpoint: str,
        *,
        data: Any = None,
        params: Optional[Dict] = None,
        content_type: Optional[str] = None,
        custom_headers: Optional[Dict] = None,
        timeout: Optional[float] = None,
    ) -> AlmaResponse:
        """Call any Alma endpoint, including ones almaapitk does not wrap yet.

        A bridge until typed coverage lands: prefer a typed domain method
        when one exists, and see the ``api-coverage`` issues for endpoints
        that are planned. This is a thin delegate to the same engine the
        ``get``/``post``/``put``/``delete`` verbs use, so it inherits:

        - the ``Authorization: apikey`` header (never logged);
        - region / base-URL resolution and SANDBOX vs PRODUCTION;
        - the pooled session and the closed-client guard;
        - redacted request/response logging;
        - the typed error taxonomy: a non-2xx response raises the same
          ``AlmaAPIError`` subclass, with ``status_code``, ``alma_code``
          and ``tracking_id``, as the equivalent typed call.

        It deliberately does **not** validate the request body, normalise
        the response, promise a stable shape (you couple to Alma's own
        compatibility, not almaapitk's) or paginate. For collections use
        ``iter_paged(endpoint, record_key=...)``, which accepts any path.
        Check paths, parameters and body shapes against the swagger
        snapshot in ``docs/alma-swagger/``.

        Content negotiation: with ``content_type='application/xml'`` the
        client also sends ``Accept: application/xml``, so Alma answers in
        XML and ``.data`` / ``.json()`` will fail; read ``.text()``
        instead. By default requests and responses are JSON.

        Args:
            method: ``GET``, ``POST``, ``PUT`` or ``DELETE`` (any case).
            endpoint: Path relative to the client's base URL, e.g.
                ``'almaws/v1/courses'``. Absolute URLs are refused.
            data: Request body. A ``dict`` is sent as JSON unless
                ``content_type`` is set; anything else is sent verbatim.
            params: Query parameters.
            content_type: Override the Content-Type (e.g.
                ``'application/xml'``).
            custom_headers: Extra or overriding per-call headers.
            timeout: Per-call timeout in seconds; ``None`` uses the
                client default.

        Returns:
            The un-parsed ``AlmaResponse``: use ``.data`` / ``.json()``
            for JSON, ``.text()`` for raw text, ``.status_code`` and
            ``.success``.

        Raises:
            AlmaValidationError: If ``method`` is not supported or
                ``endpoint`` is empty, not a string, or an absolute URL.
                Nothing is sent.
            AlmaAPIError: On a non-2xx response (typed subclass as above).

        Example:
            >>> resp = client.raw_request(
            ...     "GET", "almaws/v1/courses", params={"limit": 50}
            ... )
            >>> courses = resp.data.get("course", [])

        Pattern source: GitHub issue #183 ("Structural Mirroring").
        """
        verb = method.upper() if isinstance(method, str) else method
        if verb not in self.RAW_REQUEST_METHODS:
            raise AlmaValidationError(
                f"raw_request method must be one of "
                f"{sorted(self.RAW_REQUEST_METHODS)}, got {method!r}"
            )
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise AlmaValidationError(
                "raw_request endpoint must be a non-empty path string"
            )
        if "://" in endpoint:
            raise AlmaValidationError(
                "raw_request endpoint must be a path relative to the "
                "client's base URL (e.g. 'almaws/v1/courses'), not a URL"
            )
        return self._request(
            verb, endpoint, data=data, params=params,
            content_type=content_type, custom_headers=custom_headers,
            timeout=timeout,
        )

    def iter_paged(
        self,
        endpoint: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        page_size: int = 100,
        record_key: Optional[str] = None,
        max_records: Optional[int] = None,
    ) -> Iterator[Dict[str, Any]]:
        """Yield records one at a time, fetching pages on demand.

        Walks any Alma "list/search" endpoint that uses the standard
        ``limit`` / ``offset`` pagination contract and exposes a
        ``total_record_count`` field plus a record array under a
        well-known key (``invoice``, ``pol``, ``user``, ``bib``, ...).
        Centralises the offset bookkeeping that previously lived inline
        in every domain method that walked paged results, so callers no
        longer have to re-derive the loop or remember to stop on the
        ``total_record_count`` boundary.

        The method is a *generator*: pages are fetched on demand, so a
        caller that breaks out early after the first match never pays
        for pages it does not need. Callers that want a list use
        ``list(client.iter_paged(...))``.

        Args:
            endpoint: API endpoint (e.g., ``'almaws/v1/acq/invoices'``).
                Must be non-empty.
            params: Caller-supplied query parameters. Merged with the
                paginator's ``limit`` / ``offset`` on each request; the
                paginator's values always win on key collision so the
                walk cannot be derailed by a stray caller-supplied
                offset.
            page_size: Records to request per page. Must be a positive
                ``int``. Defaults to ``100`` (the most common Alma
                per-endpoint cap). Some Alma endpoints cap below this;
                callers walking those should pass an explicit
                ``page_size`` matching the endpoint's documented limit.
                When the endpoint reports a ``total_record_count``, a
                page shorter than asked does not end the walk (#316).
                When it reports none, a short page still ends the walk,
                so a ``page_size`` above such an endpoint's per-page cap
                can miss records without a warning (owner decision on
                PR #331: no extra request per walk).
            record_key: Top-level key in the response body under which
                the record array lives (e.g., ``'invoice'``,
                ``'pol'``, ``'user'``, ``'bib'``). When ``None`` (the
                default), the first page is fetched but no records are
                yielded — useful only for total-count probes; almost
                every real caller will pass a string here.
            max_records: Hard cap on the number of records yielded.
                ``None`` (the default) means yield until the endpoint
                is exhausted. Must be ``None`` or a non-negative
                ``int`` when supplied.

        Yields:
            Each record dict in turn, in the order Alma returns them.

        Raises:
            AlmaValidationError: If ``endpoint`` is empty, ``page_size``
                is non-positive / non-int, or ``max_records`` is
                negative / non-int.
            AlmaAPIError: Surfaces verbatim from the underlying
                ``self.get`` call when a page fetch fails. Also raised
                when ``record_key`` is given, the reported
                ``total_record_count`` is above zero and no record came
                at all (e.g. a mistyped ``record_key``). A walk that ends
                short after some records logs a WARNING instead (#316).
                Also raised when a page holds the same records as the
                page before it (an endpoint that ignores ``limit`` /
                ``offset``, #315); the message names the endpoint and the
                offset, and no record from the repeated page is yielded.

        Pattern source: GitHub issue #11 (API: add iter_paged()
        generator at the client level).
        """
        # Input validation. ``bool`` is an ``int`` subclass in Python,
        # so reject it explicitly for the same reason
        # ``_validate_retry_kwargs`` does -- callers passing ``True``
        # almost certainly mean to enable a feature, not to set a
        # numeric size.
        if not endpoint:
            raise AlmaValidationError("endpoint is required")
        if (
            isinstance(page_size, bool)
            or not isinstance(page_size, int)
            or page_size <= 0
        ):
            raise AlmaValidationError(
                f"page_size must be a positive int, got {page_size!r}"
            )
        if max_records is not None:
            if (
                isinstance(max_records, bool)
                or not isinstance(max_records, int)
                or max_records < 0
            ):
                raise AlmaValidationError(
                    "max_records must be a non-negative int or None, "
                    f"got {max_records!r}"
                )

        self.logger.info(
            "Paginating Alma endpoint",
            endpoint=endpoint,
            page_size=page_size,
            record_key=record_key,
            max_records=max_records,
        )

        offset = 0
        yielded = 0
        previous_items: Optional[list] = None
        # Snapshot the caller-supplied params once; per-page kwargs are
        # built by overlaying ``limit``/``offset`` so pagination state
        # cannot leak back into the caller's dict between iterations.
        base_params = dict(params or {})
        # Last positive total_record_count seen, so a later page that
        # omits the field cannot hide a short walk (#316).
        reported_total = 0

        while True:
            page_params = {
                **base_params,
                "limit": page_size,
                "offset": offset,
            }
            body = self.get(endpoint, params=page_params).json()

            # ``None`` is the count probe; any string (even "") is a
            # real key, so a bad one is reported below (#316).
            if record_key is not None:
                items = body.get(record_key, []) or []
                if isinstance(items, dict):
                    # A lone record can arrive as a dict, not a 1-item
                    # list; iterating it would yield its keys (#139).
                    items = [items]
            else:
                items = []

            # Some Alma lists ignore ``limit``/``offset`` and send the same
            # records every time (#315). A page identical to the one before
            # it means the walk is not moving: stop before handing any of
            # its records back, rather than loop forever or repeat them.
            if items and items == previous_items:
                raise AlmaAPIError(
                    f"Alma returned the same page again for {endpoint} at "
                    f"offset {offset}; the endpoint appears to ignore "
                    "limit/offset, so the walk was stopped to avoid "
                    "repeating records."
                )
            # Keep an independent copy: callers may change the records we
            # yield, which would make a repeated page look new.
            previous_items = copy.deepcopy(items)

            for item in items:
                if max_records is not None and yielded >= max_records:
                    return
                yield item
                yielded += 1

            # ``max_records`` cap may also fire mid-page; check at the
            # top of the next iteration too so we don't over-fetch.
            if max_records is not None and yielded >= max_records:
                return

            total = body.get("total_record_count", 0) or 0
            if total > 0:
                reported_total = total
            # Advance by the records actually received, not by
            # ``page_size``: a server that caps a page below the asked
            # size would otherwise make the walk skip records (#316).
            offset += len(items)
            # Stop conditions:
            # 1. The page came back empty. Short of a reported total,
            #    that is reported: an error when nothing came at all
            #    (e.g. a mistyped ``record_key``), a WARNING otherwise,
            #    since records can disappear during a long walk (#316).
            # 2. With a reported total_record_count: we've walked past it.
            # 3. Without one (absent or 0): the page came back short.
            #    A full page means there may be more (#173).
            if not items:
                if record_key is not None and offset < reported_total:
                    self._report_short_walk(
                        endpoint, record_key, offset, reported_total
                    )
                return
            # Use the last reported total, so a later page that omits
            # it does not end the walk early (#316).
            if reported_total > 0 and offset >= reported_total:
                return
            if reported_total <= 0 and len(items) < page_size:
                return

    def _report_short_walk(
        self, endpoint: str, record_key: str, received: int, total: int
    ) -> None:
        """Report an ``iter_paged`` walk that ended before the total (#316).

        Raises ``AlmaAPIError`` when no record came at all; otherwise logs
        a WARNING with both numbers and the endpoint.
        """
        if received == 0:
            raise AlmaAPIError(
                f"Paged walk of {endpoint} returned no records under "
                f"{record_key!r} although total_record_count is {total}"
            )
        self.logger.warning(
            "Paged walk ended before the reported total",
            endpoint=endpoint,
            record_key=record_key,
            received=received,
            total_record_count=total,
        )

    def test_connection(self) -> bool:
        """
        Test if the API connection works.

        Returns:
            True if connection successful, False otherwise
        """
        try:
            response = self.get('almaws/v1/conf/libraries')
            success = response.status_code == 200
            if success:
                self.logger.info(
                    "Successfully connected to Alma API",
                    environment=self.environment,
                )
            else:
                # Issue #154 F-002: response.text used to be interpolated
                # into the message string, bypassing redact_sensitive_data
                # (which only walks structured kwargs). Pass status and
                # body through as redactable extra fields instead.
                self.logger.error(
                    "Connection failed",
                    status_code=response.status_code,
                    body_preview=(response.text or "")[:200],
                )
            return success
        except Exception:
            # Issue #154 F-003: do NOT interpolate ``{e}`` into the message
            # — logger.exception already attaches the traceback via
            # exc_info, and the interpolation would defeat the redactor.
            self.logger.exception("Connection error")
            return False
    
    def switch_environment(self, new_environment: str) -> None:
        """Switch between SANDBOX and PRODUCTION environments.

        The area accessors (``client.users``, ...) give new objects after a
        switch, because an area object keeps the environment it was created
        in for its log entries. Don't keep using one saved before it.

        Args:
            new_environment: ``'SANDBOX'`` or ``'PRODUCTION'``.

        Raises:
            AlmaAPIError: When the client has already been closed (see
                :meth:`close`). A closed client signals the caller's
                intent to release the underlying ``requests.Session``;
                silently re-creating it during a ``switch_environment``
                call would mask programmer errors (e.g., reusing a
                ``with``-block client outside the block). Construct a
                new ``AlmaAPIClient`` instead.
            Exception: Any error raised by ``_load_configuration`` or
                ``_setup_headers`` while applying the new environment is
                re-raised after rolling back to ``old_env``.

        Pattern source: this method mirrors the closed-state guard used
        by :meth:`_request` (issue #13). Behaviour was previously
        undefined post-``close()`` (issue #138, finding F-012).
        """
        # Issue #138: refuse to switch environments after ``close()``.
        # Aligns with the HTTP-verb guard in ``_request``: a ``None``
        # session is the documented sentinel for "this client has been
        # closed". The defensive ``hasattr(self, '_session') and
        # self._session is not None`` blocks below remain in place for
        # the in-flight failure path (where ``__init__`` aborted before
        # ``_setup_session`` ran), but the close-then-switch caller now
        # gets a clear error instead of landing in an unusable state.
        if getattr(self, "_session", None) is None:
            raise AlmaAPIError(
                "AlmaAPIClient has been closed; construct a new client "
                "instance to switch environments."
            )

        old_env = self.environment
        self.environment = new_environment.upper()
        try:
            self._load_configuration()
            self._setup_headers()
            # Keep the session's headers in sync with the new environment
            # so the persistent session sends the correct apikey going
            # forward (issue #3).
            if hasattr(self, '_session') and self._session is not None:
                self._session.headers.update(self.default_headers)
            for name in self._AREA_ACCESSORS:
                self.__dict__.pop(name, None)
            self.logger.info(f"Switched from {old_env} to {self.environment}")
        except Exception as e:
            # Revert to old environment if switch fails
            self.environment = old_env
            self._load_configuration()
            self._setup_headers()
            if hasattr(self, '_session') and self._session is not None:
                self._session.headers.update(self.default_headers)
            raise e
    
    def get_environment(self) -> str:
        """Get current environment."""
        return self.environment

    def get_base_url(self) -> str:
        """Get base URL."""
        return self.base_url

    # -------------------------------------------------------------------------
    # Area accessors (issue #15): ``client.users.get_user(...)`` instead of
    # ``Users(client).get_user(...)``. Each object is created on first use and
    # kept on this client. Domain modules import this one, so they are imported
    # inside the accessors. A new accessor must also go in ``_AREA_ACCESSORS``.
    # -------------------------------------------------------------------------

    _AREA_ACCESSORS = ("acq", "bibs", "users", "analytics", "conf")

    @cached_property
    def acq(self) -> "Acquisitions":
        """Acquisitions (POLs, invoices, receiving), same as ``Acquisitions(client)``.

        Example:
            ``client.acq.get_invoice("<invoice_id>")``
        """
        from almaapitk.domains.acquisition import Acquisitions
        return Acquisitions(self)

    @cached_property
    def bibs(self) -> "BibliographicRecords":
        """Bibliographic records, holdings and items, same as ``BibliographicRecords(client)``.

        Example:
            ``client.bibs.get_record("<mms_id>")``
        """
        from almaapitk.domains.bibs import BibliographicRecords
        return BibliographicRecords(self)

    @cached_property
    def users(self) -> "Users":
        """Users, loans, requests and fees, same as ``Users(client)``.

        Example:
            ``client.users.get_user("<user_primary_id>")``
        """
        from almaapitk.domains.users import Users
        return Users(self)

    @cached_property
    def analytics(self) -> "Analytics":
        """Analytics reports, same as ``Analytics(client)``.

        Example:
            ``client.analytics.get_report_headers("/shared/<report_path>")``
        """
        from almaapitk.domains.analytics import Analytics
        return Analytics(self)

    @cached_property
    def conf(self) -> "Configuration":
        """Configuration (libraries, locations, code tables), same as ``Configuration(client)``.

        Example:
            ``client.conf.list_libraries()``
        """
        from almaapitk.domains.configuration import Configuration
        return Configuration(self)

    # -------------------------------------------------------------------------
    # Context-manager / close support (issue #13)
    #
    # Pattern source: GitHub issue #13 (API: add context-manager support to
    # AlmaAPIClient). With #3 in place the client owns a persistent
    # ``requests.Session`` whose underlying TCP+TLS pool needs explicit
    # teardown to release file descriptors and close keep-alive
    # connections. ``__enter__``/``__exit__``/``close`` give callers a
    # clean ``with``-statement story without changing any of the existing
    # construction or HTTP-verb semantics.
    # -------------------------------------------------------------------------

    def __enter__(self) -> "AlmaAPIClient":
        """Enter the runtime context, returning ``self``.

        Enables the standard ``with AlmaAPIClient(...) as alma:`` idiom.
        The session is set up eagerly in ``__init__`` (issue #3), so
        nothing additional needs to happen on entry — this hook exists
        solely so the matching ``__exit__`` can close the session
        deterministically.

        Returns:
            The client instance, ready for use inside the ``with`` block.

        Pattern source: GitHub issue #13.
        """
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        """Exit the runtime context and close the underlying session.

        Args:
            exc_type: Exception class, or ``None`` if the block exited
                normally.
            exc: Exception instance, or ``None``.
            tb: Traceback object, or ``None``.

        Pattern source: GitHub issue #13.
        """
        self.close()

    def close(self) -> None:
        """Close the persistent ``requests.Session`` and release pooled connections.

        Idempotent: calling ``close`` more than once is safe and is a
        no-op after the first call. After the session is closed, the
        client transitions to a "closed" state and any subsequent HTTP
        verb call (``get``/``post``/``put``/``delete``/``_request``) will
        raise :class:`AlmaAPIError`. Re-creating a session implicitly on
        next use was deliberately rejected: a closed client signals the
        caller's intent to release the resource, and silently rebuilding
        it would mask programmer errors (e.g., reusing a ``with``-block
        client outside the block).

        If the caller still needs to make calls after closing, they
        should construct a new ``AlmaAPIClient``.

        Note:
            ``close`` raises nothing. The ``requests.Session.close`` call is
            best-effort: any exception while closing is swallowed and logged
            at WARNING level so teardown in ``__exit__`` (the typical caller)
            never masks an in-flight exception from the ``with`` body.

        Pattern source: GitHub issue #13.
        """
        session = getattr(self, "_session", None)
        if session is None:
            return
        try:
            session.close()
        except Exception as exc:  # noqa: BLE001 — defensive teardown only
            # Never let a teardown failure mask the user's primary
            # exception. Log and move on; the session reference is still
            # cleared so the client lands in the closed state.
            self.logger.warning(
                "Error while closing AlmaAPIClient session", error=str(exc)
            )
        finally:
            self._session = None
    





# Usage example and testing
if __name__ == "__main__":
    """
    Example usage of the AlmaAPIClient.
    This shows how the class works as a foundation.
    """
    # Mirror INFO+ logger output to stderr so CLI users see the same
    # progress/error messages that the alma_logging file handlers
    # capture. Library code itself emits no raw stdout (issue #14).
    import logging as _logging
    _stderr_handler = _logging.StreamHandler(sys.stderr)
    _stderr_handler.setFormatter(_logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    _logging.getLogger("almapi").addHandler(_stderr_handler)
    _logging.getLogger("almapi").setLevel(_logging.INFO)

    try:
        # Initialize client
        client = AlmaAPIClient('PRODUCTION')  # or 'SANDBOX'
        
        # Test connection
        if client.test_connection():
            print("\n=== Basic API Test ===")
            
            # Example: Get libraries configuration
            response = client.get('almaws/v1/conf/libraries')
            if response.status_code == 200:
                libraries = response.json()
                print(f"Found {libraries['total_record_count']} libraries")
            
            # Example: Switch environment (if you have PROD key)
            print(f"\nCurrent environment: {client.get_environment()}")
            
        else:
            print("Cannot proceed - connection failed")
            
    except Exception as e:
        print(f"Setup error: {e}")
        print("\nMake sure you have set the environment variable:")
        print("export ALMA_SB_API_KEY='your_sandbox_api_key'")
