"""The platform's tables in a named schema, and the session table without the audit table, as
`create_platform_tables` creates them for an application that keeps its tables in its own schema or its
audit trail elsewhere (specs/30-data-model.md). Needs the test database.

Each test creates its schema in a transaction it rolls back, so the schema the other tests use is untouched.
"""

import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, MetaData, Table, text
from sqlalchemy.orm import Session

from ai_app_platform.audit.models import AuditRecord
from ai_app_platform.audit.service import AuditService
from ai_app_platform.auth.context import ActorType, AuthContext
from ai_app_platform.auth.sessions import AuthSession, create_session, find_active_session
from ai_app_platform.migrations import (
    add_platform_change_stamps,
    add_platform_session_issuer_and_tenant,
    create_platform_tables,
    revoke_runtime,
)
from tests.test_platform_tables import SETTINGS

SCHEMA = "example_app"
PERSON = AuthContext(
    subject="00000000-0000-4000-8000-000000000002",
    actor_type=ActorType.INTERNAL,
    provider="internal",
    permissions=frozenset({"record.write"}),
    display_name="Sam Example",
)

Migrate = Callable[..., Connection]


@pytest.fixture
def migrate(db_engine: Engine) -> Generator[Migrate]:
    """Runs the platform's helpers in a new schema, `SCHEMA`, in a transaction rolled back after the test."""
    with db_engine.connect() as connection:
        transaction = connection.begin()

        def run(*, audit_records: bool = True) -> Connection:
            connection.execute(text("CREATE SCHEMA example_app"))  # SCHEMA
            with Operations.context(MigrationContext.configure(connection)):
                create_platform_tables(
                    entity_types=["record"] if audit_records else None, schema=SCHEMA, audit_records=audit_records
                )
                if audit_records:
                    add_platform_change_stamps(schema=SCHEMA)
                add_platform_session_issuer_and_tenant(schema=SCHEMA)
            return connection

        yield run
        transaction.rollback()


def tables_in(connection: Connection, schema: str) -> set[str]:
    return set(
        connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"), {"schema": schema}
        ).scalars()
    )


def differences(connection: Connection, *tables: Table) -> list[object]:
    """What differs between the models of `tables`, placed in `SCHEMA`, and the tables there."""
    metadata = MetaData()
    for table in tables:
        table.to_metadata(metadata, schema=SCHEMA)
    context = MigrationContext.configure(
        connection,
        opts={"include_schemas": True, "include_name": lambda name, kind, _: kind != "schema" or name == SCHEMA},
    )
    return compare_metadata(context, metadata)


def runtime_may(connection: Connection, table: str, privilege: str) -> bool:
    runtime = connection.execute(text("SELECT replace(current_user, '_migrator', '_runtime')")).scalar_one()
    return bool(
        connection.execute(
            text("SELECT has_table_privilege(:role, :table, :privilege)"),
            {"role": runtime, "table": f"{SCHEMA}.{table}", "privilege": privilege},
        ).scalar_one()
    )


def runtime_may_use_the_schema(connection: Connection) -> bool:
    runtime = connection.execute(text("SELECT replace(current_user, '_migrator', '_runtime')")).scalar_one()
    return bool(
        connection.execute(
            text("SELECT has_schema_privilege(:role, :schema, 'USAGE')"), {"role": runtime, "schema": SCHEMA}
        ).scalar_one()
    )


def test_the_tables_are_created_in_the_named_schema_as_the_models_declare_them(migrate: Migrate) -> None:
    connection = migrate()

    assert tables_in(connection, SCHEMA) == {"auth_sessions", "audit_records"}
    assert differences(connection, AuthSession.__table__, AuditRecord.__table__) == []


def test_the_runtime_user_is_granted_the_named_schemas_tables(migrate: Migrate) -> None:
    connection = migrate()

    assert runtime_may_use_the_schema(connection)
    assert all(runtime_may(connection, "auth_sessions", p) for p in ("SELECT", "INSERT", "UPDATE", "DELETE"))
    assert runtime_may(connection, "audit_records", "INSERT") and runtime_may(connection, "audit_records", "SELECT")
    assert not runtime_may(connection, "audit_records", "UPDATE")
    assert not runtime_may(connection, "audit_records", "DELETE")


def test_revoking_in_the_named_schema_takes_the_runtime_users_privileges(migrate: Migrate) -> None:
    connection = migrate()
    with Operations.context(MigrationContext.configure(connection)):
        revoke_runtime("auth_sessions", schema=SCHEMA)

    assert not any(runtime_may(connection, "auth_sessions", p) for p in ("SELECT", "INSERT", "UPDATE", "DELETE"))
    assert runtime_may(connection, "audit_records", "INSERT")


def test_a_session_factory_with_a_schema_translate_map_uses_the_named_schema(migrate: Migrate) -> None:
    connection = migrate()
    session = Session(bind=connection.execution_options(schema_translate_map={None: SCHEMA}))
    now = datetime.now(UTC)

    cookie, _ = create_session(session, PERSON, SETTINGS, now=now)
    AuditService().record(
        session, entity_type="record", entity_id=uuid.uuid4(), action="created", actor_id="someone", actor_type="job"
    )
    session.flush()

    assert find_active_session(session, cookie, SETTINGS, now=now) is not None
    counts = connection.execute(
        text(
            "SELECT (SELECT count(*) FROM example_app.auth_sessions), (SELECT count(*) FROM example_app.audit_records)"
        )
    ).one()
    assert tuple(counts) == (1, 1)


def test_the_session_table_can_be_created_without_the_audit_table(migrate: Migrate) -> None:
    connection = migrate(audit_records=False)

    assert tables_in(connection, SCHEMA) == {"auth_sessions"}
    assert differences(connection, AuthSession.__table__) == []
    assert runtime_may_use_the_schema(connection)
    assert all(runtime_may(connection, "auth_sessions", p) for p in ("SELECT", "INSERT", "UPDATE", "DELETE"))


def test_entity_types_are_refused_without_the_audit_table(db_engine: Engine) -> None:
    with (
        db_engine.connect() as connection,
        Operations.context(MigrationContext.configure(connection)),
        pytest.raises(ValueError, match="audit_records"),
    ):
        create_platform_tables(entity_types=["record"], audit_records=False)
