"""Issue #317: batch jobs stop early when every remaining item is bound to fail.

A rejected key stops the batch at once; 20 rate-limit, server, timeout or
connection failures in a row stop it too; a success resets the count. Every
input still gets a result, and the ones not tried say so in ``error``.
"""

import json
from unittest.mock import MagicMock

import pytest
import requests

from almaapitk import (
    Admin,
    AlmaAPIError,
    AlmaAuthenticationError,
    AlmaRateLimitError,
    AlmaServerError,
    Users,
)
from almaapitk.client.AlmaAPIClient import AlmaTimeoutError
from almaapitk.utils._batch_guard import DEFAULT_MAX_CONSECUTIVE_FAILURES, _BatchGuard


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("almaapitk.domains.users.time.sleep", lambda s: None)
    monkeypatch.setattr("almaapitk.domains.admin.time.sleep", lambda s: None)


def _ids(n):
    return [f"tau{i:06d}" for i in range(n)]


def _user_response():
    resp = MagicMock()
    resp.json.return_value = {"primary_id": "tau000000", "contact_info": {}}
    return resp


# --- the failing test from the issue -------------------------------------


def test_batch_stops_when_the_key_is_rejected():
    client = MagicMock()
    users = Users(client)
    users.get_user = MagicMock(side_effect=AlmaAuthenticationError("bad key", 401))
    results = users.process_users_batch(_ids(40))
    assert len(results) == 40 and not any(r["success"] for r in results)
    assert users.get_user.call_count == 1


# --- process_users_batch --------------------------------------------------


def test_skipped_users_say_they_were_not_tried():
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=AlmaAuthenticationError("bad key", 401))
    results = users.process_users_batch(_ids(5))
    assert [r["user_id"] for r in results] == _ids(5)
    assert "Not tried" not in results[0]["error"]
    for r in results[1:]:
        assert r["error"].startswith("Not tried")
        assert "401" in r["error"]


@pytest.mark.parametrize(
    "exc",
    [
        AlmaRateLimitError("quota", 429),
        AlmaServerError("down", 503),
        AlmaTimeoutError("timed out", request_sent=True),
        requests.exceptions.ConnectionError("refused"),
    ],
    ids=["429", "503", "timeout", "connection"],
)
def test_batch_stops_after_20_transient_failures_in_a_row(exc):
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=exc)
    results = users.process_users_batch(_ids(40))
    assert len(results) == 40
    assert users.get_user.call_count == DEFAULT_MAX_CONSECUTIVE_FAILURES == 20
    assert all(r["error"].startswith("Not tried") for r in results[20:])


def test_one_success_resets_the_count():
    outcomes = [AlmaServerError("down", 503)] * 19 + [_user_response()]
    outcomes += [AlmaServerError("down", 503)] * 19 + [_user_response()]
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=outcomes)
    results = users.process_users_batch(_ids(40))
    assert users.get_user.call_count == 40
    assert not any((r["error"] or "").startswith("Not tried") for r in results)


def test_not_found_errors_do_not_stop_the_batch():
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=AlmaAPIError("no such user", 400))
    results = users.process_users_batch(_ids(30))
    assert users.get_user.call_count == 30
    assert all(r["error"].startswith("API error") for r in results)


def test_process_user_for_expiry_still_returns_the_error():
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=AlmaAuthenticationError("bad key", 401))
    result = users.process_user_for_expiry("tau000000")
    assert result["success"] is False
    assert result["error"].startswith("API error")


# --- bulk_update_emails ---------------------------------------------------


def _updates(n):
    return [{"user_id": u, "new_email": f"x{i}@example.org"} for i, u in enumerate(_ids(n))]


def test_bulk_update_emails_stops_when_the_key_is_rejected():
    users = Users(MagicMock())
    users.update_user_email = MagicMock(side_effect=AlmaAuthenticationError("bad key", 401))
    results = users.bulk_update_emails(_updates(10), dry_run=False)
    assert len(results) == 10
    assert users.update_user_email.call_count == 1
    assert all(r["error"].startswith("Not tried") for r in results[1:])
    assert [r["user_id"] for r in results] == _ids(10)


def test_bulk_update_emails_dry_run_stops_after_20_server_errors():
    users = Users(MagicMock())
    users.get_user = MagicMock(side_effect=AlmaServerError("down", 500))
    results = users.bulk_update_emails(_updates(30), dry_run=True)
    assert len(results) == 30
    assert users.get_user.call_count == 20
    assert all(r["dry_run"] for r in results)


def test_bulk_update_emails_local_validation_errors_do_not_count():
    users = Users(MagicMock())
    users.get_user = MagicMock(return_value=_user_response())
    results = users.bulk_update_emails(
        [{"user_id": "", "new_email": ""}] * 25 + _updates(2), dry_run=True
    )
    assert users.get_user.call_count == 2
    assert results[-1]["success"] is True


# --- Admin.list_sets(include_member_counts=True) --------------------------


def _list_response(n):
    body = {"set": [{"id": str(i)} for i in range(n)], "total_record_count": n}
    resp = MagicMock()
    resp.json.return_value = body
    resp._response = MagicMock()
    return resp


def test_set_member_counts_stop_when_the_key_is_rejected():
    admin = Admin(MagicMock())
    admin.get_set_info = MagicMock(side_effect=AlmaAuthenticationError("bad key", 401))
    resp = admin._add_member_counts_to_sets(_list_response(8))
    assert admin.get_set_info.call_count == 1
    sets = json.loads(resp._response._content.decode("utf-8"))["set"]
    assert len(sets) == 8
    for s in sets[1:]:
        assert s["number_of_members"]["value"] == "ERROR"
        assert s["number_of_members"]["error"].startswith("Not tried")


def test_set_member_counts_stop_after_20_rate_limits():
    admin = Admin(MagicMock())
    admin.get_set_info = MagicMock(side_effect=AlmaRateLimitError("quota", 429))
    admin._add_member_counts_to_sets(_list_response(25))
    assert admin.get_set_info.call_count == 20


def test_set_member_counts_wrapped_connection_error_counts():
    """get_set_info wraps unexpected errors in a plain AlmaAPIError."""
    def boom(set_id):
        try:
            raise requests.exceptions.ConnectionError("refused")
        except Exception as e:
            raise AlmaAPIError(f"Failed to get set info: {e}")

    admin = Admin(MagicMock())
    admin.get_set_info = MagicMock(side_effect=boom)
    admin._add_member_counts_to_sets(_list_response(25))
    assert admin.get_set_info.call_count == 20


# --- the guard itself -----------------------------------------------------


def test_guard_ignores_errors_raised_before_any_call():
    guard = _BatchGuard(limit=2)
    guard.record_failure(AlmaServerError("down", 503))
    guard.record_failure(ValueError("local"))
    assert guard.streak == 1 and not guard.should_stop
    guard.record_failure(AlmaServerError("down", 503))
    assert guard.should_stop
