"""Unit tests for the JSON log formatter (specs/20-api-scaffold.md#logging)."""

import json
import logging
import sys
from typing import Any

import pytest
from starlette.datastructures import Headers

from ai_app_platform.logging_config import JsonFormatter, correlation_id_var, request_id_var


def format_record(message: str = "Something happened", **extra: Any) -> dict[str, Any]:
    record = logging.LogRecord("tests", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    line = JsonFormatter().format(record)
    assert "\n" not in line
    return json.loads(line)


def test_a_line_is_one_json_object_with_the_standard_fields() -> None:
    entry = format_record()
    assert entry["level"] == "INFO"
    assert entry["logger"] == "tests"
    assert entry["message"] == "Something happened"
    assert entry["timestamp"].endswith("+00:00")


def test_messages_needing_escapes_stay_valid_json() -> None:
    assert format_record('He said "hi"\nthen left')["message"] == 'He said "hi"\nthen left'


def test_correlation_and_request_ids_come_from_the_context() -> None:
    correlation_token = correlation_id_var.set("correlation-1")
    request_token = request_id_var.set("request-1")
    try:
        entry = format_record()
    finally:
        correlation_id_var.reset(correlation_token)
        request_id_var.reset(request_token)
    assert entry["correlation_id"] == "correlation-1"
    assert entry["request_id"] == "request-1"


def test_ids_are_null_outside_a_request() -> None:
    entry = format_record()
    assert entry["correlation_id"] is None
    assert entry["request_id"] is None


def test_extra_fields_are_included() -> None:
    entry = format_record(job_id="job-1", rows=3)
    assert entry["job_id"] == "job-1"
    assert entry["rows"] == 3


def test_denied_extra_fields_are_dropped_whatever_their_case() -> None:
    entry = format_record(
        authorization="Bearer x", Cookie="c", token="t", password="p", email="e", oid="o", Subject="s", kept="yes"
    )
    assert entry["kept"] == "yes"
    for field in ("authorization", "Cookie", "token", "password", "email", "oid", "Subject"):
        assert field not in entry


@pytest.mark.parametrize(
    "field",
    [
        *("access_token", "id_token", "refresh_token", "csrf_token", "accessToken", "client_secret", "clientSecret"),
        *("client_assertion", "code_verifier", "api_key", "X-API-Key", "private_key", "database_password"),
        *("Set-Cookie", "session_cookie", "Proxy-Authorization", "connection_string", "database_url"),
        *("user_email", "actor_oid", "actor_subject", "actor_name", "display_name", "preferred_username", "upn"),
    ],
)
def test_other_names_for_credentials_and_people_are_dropped(field: str) -> None:
    assert field not in format_record(**{field: "private"})


@pytest.mark.parametrize(
    "field", ["secret_arn", "token_type", "prompt_tokens", "table_name", "job_name", "email_count", "status_code"]
)
def test_names_that_only_resemble_a_denied_one_are_kept(field: str) -> None:
    assert format_record(**{field: "kept"})[field] == "kept"


@pytest.mark.parametrize(
    "headers",
    [
        {"Authorization": "Bearer private", "Accept": "text/html"},
        Headers({"Authorization": "Bearer private", "Accept": "text/html"}),
        [("Authorization", "Bearer private"), ("Accept", "text/html")],
        [(b"authorization", b"Bearer private"), (b"accept", b"text/html")],
    ],
    ids=["mapping", "starlette", "pairs", "asgi"],
)
def test_denied_headers_are_dropped_however_they_are_held(headers: Any) -> None:
    logged = json.dumps(format_record(headers=headers)["headers"])
    assert "private" not in logged
    assert "text/html" in logged


def test_denied_fields_are_dropped_at_any_depth() -> None:
    entry = format_record(response={"items": [{"id": 1, "access_token": "private"}], b"cookie": "private"})
    assert entry["response"] == {"items": [{"id": 1}]}


def test_a_value_that_contains_itself_is_cut_short() -> None:
    value: dict[str, Any] = {"id": 1}
    value["itself"] = value
    assert "(too deep to log)" in json.dumps(format_record(value=value))


def test_extra_never_replaces_a_standard_value() -> None:
    correlation_token = correlation_id_var.set("correlation-1")
    try:
        entry = format_record(level="DEBUG", logger="other", timestamp="1970-01-01", correlation_id="forged")
    finally:
        correlation_id_var.reset(correlation_token)
    assert (entry["level"], entry["logger"], entry["correlation_id"]) == ("INFO", "tests", "correlation-1")
    assert not entry["timestamp"].startswith("1970")


def test_a_job_outside_a_request_may_give_its_own_correlation_id() -> None:
    assert format_record(correlation_id="job-run-1")["correlation_id"] == "job-run-1"


def test_values_json_cannot_hold_are_written_as_text() -> None:
    assert format_record(when=object())["when"].startswith("<object object")


def test_exceptions_are_logged_by_type_and_frames_without_their_messages() -> None:
    # Built at run time, so the values appear in no source line the frames show.
    private_value = "-".join(["private", "attribute", "value"])
    cause = KeyError(private_value)
    error = RuntimeError(f"Failing row contains ({private_value})")
    try:
        try:
            raise cause
        except KeyError:
            raise error from cause
    except RuntimeError:
        record = logging.LogRecord("tests", logging.ERROR, __file__, 1, "Failed", None, None)
        record.exc_info = sys.exc_info()
    line = JsonFormatter().format(record)
    entry = json.loads(line)

    assert [link["type"] for link in entry["exception"]] == ["builtins.RuntimeError", "builtins.KeyError"]
    assert "raise error from cause" in entry["exception"][0]["traceback"]
    assert private_value not in line
