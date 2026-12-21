"""Stop a batch early when every remaining item is bound to fail (issue #317).

The batch methods (``Users.process_users_batch``, ``Users.bulk_update_emails``,
``Admin.list_sets(include_member_counts=True)``) catch each item's error and
move on. That is right for a bad item, but wrong when Alma itself is the
problem: with a rejected key, a used-up quota or Alma down, every remaining
item fails the same way, and each one can take minutes of retries.

``_BatchGuard`` is told the outcome of each item and says when to stop:

- a rejected key (HTTP 401) stops at once;
- rate-limit (429), server (5xx), timeout and connection failures stop the
  batch after ``limit`` of them in a row (owner's choice: 20);
- a success resets the count, and so does any other error Alma answered
  (a 404 or 400 shows Alma is up). An error raised before any call (a local
  validation error) leaves the count as it is.

Private helper: not part of the public API.
"""

from typing import Optional

import requests

from almaapitk.client.AlmaAPIClient import (
    AlmaAPIError,
    AlmaAuthenticationError,
    AlmaRateLimitError,
    AlmaServerError,
    AlmaTimeoutError,
)

#: Transient failures in a row after which a batch stops (owner, 2026-12-21).
DEFAULT_MAX_CONSECUTIVE_FAILURES = 20

_TRANSIENT_TYPES = (
    AlmaRateLimitError,
    AlmaServerError,
    AlmaTimeoutError,
    requests.exceptions.Timeout,
    requests.exceptions.ConnectionError,
)


def _chain(exc: BaseException):
    """Yield ``exc`` and the exceptions it was raised from (cause, context)."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def _status(exc: BaseException) -> Optional[int]:
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def _is_auth_failure(exc: BaseException) -> bool:
    return any(
        isinstance(e, AlmaAuthenticationError) or _status(e) == 401
        for e in _chain(exc)
    )


def _is_transient(exc: BaseException) -> bool:
    for e in _chain(exc):
        if isinstance(e, _TRANSIENT_TYPES):
            return True
        status = _status(e)
        if status is not None and (status == 429 or status >= 500):
            return True
    return False


def _alma_answered(exc: BaseException) -> bool:
    return any(
        isinstance(e, AlmaAPIError) and _status(e) is not None
        for e in _chain(exc)
    )


class _BatchGuard:
    """Count failures across a batch and say when the rest is bound to fail."""

    def __init__(self, limit: int = DEFAULT_MAX_CONSECUTIVE_FAILURES):
        self.limit = limit
        self.streak = 0
        self.stop_reason: Optional[str] = None

    @property
    def should_stop(self) -> bool:
        return self.stop_reason is not None

    def record_success(self) -> None:
        self.streak = 0

    def record_failure(self, exc: BaseException) -> None:
        if _is_auth_failure(exc):
            self.stop_reason = "Alma rejected the API key (HTTP 401)"
        elif _is_transient(exc):
            self.streak += 1
            if self.streak >= self.limit:
                self.stop_reason = (
                    f"{self.streak} rate-limit, server, timeout or connection "
                    "failures in a row"
                )
        elif _alma_answered(exc):
            self.streak = 0

    def not_tried_error(self) -> str:
        """The ``error`` text for an item the batch did not try."""
        return f"Not tried: batch stopped early ({self.stop_reason})"
