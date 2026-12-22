"""Tests for the limit on a statement's running time (specs/20-api-scaffold.md#database-access).

Every connection starts with `statement_timeout` set, so a statement that runs too long ends with
SQLSTATE 57014 and its connection is free again. The request answers 500: made again, it would be as slow.
"""

import time
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from ai_app_platform.database import create_database_engine
from tests.test_lock_waits import settings, settings_for_the_test_database


def test_the_statement_timeout_defaults_to_thirty_seconds() -> None:
    assert settings().database_statement_timeout_seconds == 30


def test_a_negative_statement_timeout_is_refused() -> None:
    with pytest.raises(ValueError):
        settings(database_statement_timeout_seconds=-1)


@pytest.mark.parametrize("seconds", [4, 5])
def test_a_statement_timeout_that_would_end_lock_waits_first_is_refused(seconds: int) -> None:
    with pytest.raises(ValueError, match="DATABASE_LOCK_TIMEOUT_SECONDS"):
        settings(database_statement_timeout_seconds=seconds, database_lock_timeout_seconds=5)


@pytest.mark.usefixtures("db_engine")
@pytest.mark.parametrize("seconds", [30, 90, 0], ids=["default", "raised", "none"])
def test_every_connection_starts_with_the_statement_timeout(seconds: int) -> None:
    overrides: dict[str, Any] = {} if seconds == 30 else {"database_statement_timeout_seconds": seconds}
    engine = create_database_engine(settings_for_the_test_database(**overrides))
    try:
        with engine.connect() as connection:
            # In milliseconds, whichever unit SHOW would choose.
            milliseconds = connection.execute(
                text("SELECT setting FROM pg_settings WHERE name = 'statement_timeout'")
            ).scalar_one()
    finally:
        engine.dispose()

    assert int(milliseconds) == seconds * 1000


def test_a_statement_that_runs_too_long_is_ended_and_its_connection_reused(db_engine: Engine) -> None:
    engine = create_database_engine(
        settings_for_the_test_database(database_lock_timeout_seconds=1, database_statement_timeout_seconds=2),
        pool_size=1,
        max_overflow=0,
    )
    try:
        with engine.connect() as connection:
            started = time.monotonic()
            with pytest.raises(DBAPIError) as raised:
                connection.execute(text("SELECT pg_sleep(10)"))
            ran = time.monotonic() - started
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()

    assert getattr(raised.value.orig, "sqlstate", None) == "57014"
    assert 1.9 <= ran < 5
