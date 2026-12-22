"""Tests for lock waits and the database's requests to try again (specs/20-api-scaffold.md#database-access).

Every connection starts with `lock_timeout` set, so a wait for a lock ends with SQLSTATE 55P03.
That, a deadlock (40P01) and a serialisation failure (40001) answer 409 `RETRY`, because the same
request made again can succeed. Any other database error is still a 500.
"""

import json
import logging
import time
from collections.abc import Generator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url, text
from sqlalchemy.exc import DBAPIError

from ai_app_platform.database import create_database_engine, database_url
from ai_app_platform.errors import general_exception_handler, install_error_handlers
from ai_app_platform.logging_config import JsonFormatter
from ai_app_platform.middleware import CorrelationMiddleware, UnexpectedErrorMiddleware
from ai_app_platform.settings import PlatformSettings
from tests.conftest import database_url as url_of_the_test_database

# Any key will do, as long as nothing else in the tests takes the same advisory lock.
LOCK_KEY = 7_400_001


def settings(**overrides: Any) -> PlatformSettings:
    values: dict[str, Any] = {
        "app_environment": "local",
        "app_public_url": "http://localhost:5173",
        "auth_internal_metadata_url": "http://localhost:9000/internal/.well-known/openid-configuration",
        "auth_internal_client_id": "client",
        "database_host": "example-host",
        "database_name": "example",
    }
    return PlatformSettings(**{**values, **overrides})


def settings_for_the_test_database(**overrides: Any) -> PlatformSettings:
    """Settings that name the test database, as an application's would name its own."""
    url = make_url(url_of_the_test_database())
    return settings(
        database_host=url.host,
        database_port=url.port or 5432,
        database_name=url.database,
        database_user=url.username,
        database_password=url.password,
        database_ssl_mode="disable",
        **overrides,
    )


def test_the_lock_timeout_follows_the_setting() -> None:
    url = database_url(settings(database_ssl_mode="disable", database_lock_timeout_seconds=2))

    assert url.query["options"] == "-c lock_timeout=2s -c statement_timeout=30s"


def test_the_lock_timeout_defaults_to_five_seconds() -> None:
    assert settings().database_lock_timeout_seconds == 5


@pytest.mark.parametrize("seconds", [0, -1])
def test_a_lock_timeout_that_is_not_positive_is_refused(seconds: int) -> None:
    # PostgreSQL reads a lock_timeout of 0 as no limit, which is what the setting prevents.
    with pytest.raises(ValueError):
        settings(database_lock_timeout_seconds=seconds)


@pytest.fixture
def held_lock(db_engine: Engine) -> Generator[None]:
    """Another connection holds the advisory lock until the test ends."""
    with db_engine.connect() as holder:
        holder.execute(text("SELECT pg_advisory_lock(:key)"), {"key": LOCK_KEY})
        yield
        holder.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_KEY})


def test_every_connection_starts_with_the_lock_timeout(db_engine: Engine) -> None:
    engine = create_database_engine(settings_for_the_test_database())
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SHOW lock_timeout")).scalar_one() == "5s"
    finally:
        engine.dispose()


@pytest.mark.usefixtures("held_lock")
def test_a_wait_for_a_held_lock_ends_after_the_timeout() -> None:
    engine = create_database_engine(settings_for_the_test_database(database_lock_timeout_seconds=1))
    try:
        with engine.connect() as connection:
            started = time.monotonic()
            with pytest.raises(DBAPIError) as raised:
                connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": LOCK_KEY})
            waited = time.monotonic() - started
    finally:
        engine.dispose()

    assert getattr(raised.value.orig, "sqlstate", None) == "55P03"
    assert 0.9 <= waited < 3


class Lines(logging.Handler):
    """Keeps each log line as the JSON formatter writes it."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.entries: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.entries.append(json.loads(self.format(record)))


@pytest.fixture
def lines() -> Generator[Lines]:
    handler = Lines()
    root = logging.getLogger()
    previous = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield handler
    root.removeHandler(handler)
    root.setLevel(previous)


class DriverError(Exception):
    """Stands in for the driver's error, which carries the SQLSTATE PostgreSQL returned."""

    def __init__(self, sqlstate: str | None) -> None:
        super().__init__(" ".join(["row", "values", "the", "database", "refused"]))
        self.sqlstate = sqlstate


def application() -> FastAPI:
    # The application's order: the platform's handlers, then the unexpected error middleware.
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(UnexpectedErrorMiddleware, handler=general_exception_handler)
    app.add_middleware(CorrelationMiddleware)

    @app.post("/fails/{sqlstate}")
    def fails(sqlstate: str) -> None:
        raise DBAPIError("UPDATE records SET name = %(name)s", {}, DriverError(sqlstate))

    @app.post("/waits")
    def waits() -> None:
        engine = create_database_engine(settings_for_the_test_database(database_lock_timeout_seconds=1))
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": LOCK_KEY})
        finally:
            engine.dispose()

    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(application(), raise_server_exceptions=False)


@pytest.mark.parametrize("sqlstate", ["40P01", "55P03", "40001"])
def test_a_request_the_database_asks_to_retry_answers_409_retry(
    client: TestClient, lines: Lines, sqlstate: str
) -> None:
    response = client.post(f"/fails/{sqlstate}")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "RETRY"
    assert error["message"] == "The record is being changed by someone else. Try again."
    assert error["correlation_id"]
    logged = [entry for entry in lines.entries if entry.get("sqlstate") == sqlstate]
    assert [entry["level"] for entry in logged] == ["WARNING"]
    assert "refused" not in json.dumps(lines.entries)


@pytest.mark.parametrize("sqlstate", ["23505", "42P01", "57014", None])
def test_any_other_database_error_is_unexpected(client: TestClient, lines: Lines, sqlstate: str | None) -> None:
    response = client.post(f"/fails/{sqlstate}" if sqlstate else "/fails/none")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert [entry["level"] for entry in lines.entries if entry.get("sqlstate")] == []


@pytest.mark.usefixtures("held_lock")
def test_a_route_whose_lock_wait_ends_answers_409_retry(client: TestClient) -> None:
    response = client.post("/waits")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RETRY"
