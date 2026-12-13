"""Helpers for an application's migrations (specs/30-data-model.md#83-access-control).

Migrations run as the migration user, `{prefix}_migrator`, which owns the schema. Each migration that
creates a table calls `grant_runtime` for it, so the runtime user, `{prefix}_runtime`, can use it. A
table's access is read and write unless the migration names another `RuntimeAccess`: append-only for
records that are added but never changed, such as audit records, and read-only for records only
migrations write, such as versions of rule configuration.

The platform's own tables are created by the application's migrations, not the platform's: a new
application's first migration calls `create_platform_tables`, then each later version's helper in
order (`add_platform_change_stamps`, `add_platform_session_issuer_and_tenant`). An application already
past its first migration calls a new version's helper from a new migration.

Each helper takes a `schema`: an application that keeps its tables in a named schema, rather than the
database's search path, names it. The platform's models name no schema, so the application's session
factory places them with SQLAlchemy's `schema_translate_map` (`{None: "its_schema"}`).
"""

from collections.abc import Sequence
from enum import StrEnum

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text
from sqlalchemy.dialects import postgresql

from ai_app_platform.auth.context import ActorType

MIGRATOR_SUFFIX = "_migrator"
RUNTIME_SUFFIX = "_runtime"


class RuntimeAccess(StrEnum):
    """What the runtime user may do with a table."""

    READ_WRITE = "read-write"
    APPEND_ONLY = "append-only"
    READ_ONLY = "read-only"


PRIVILEGES = {
    RuntimeAccess.READ_WRITE: "SELECT, INSERT, UPDATE, DELETE",
    RuntimeAccess.APPEND_ONLY: "SELECT, INSERT",
    RuntimeAccess.READ_ONLY: "SELECT",
}

# The platform's tables the runtime user may only insert into and read, whatever a migration asks for.
APPEND_ONLY_TABLES = frozenset({"audit_records"})


def runtime_role(migrator: str) -> str:
    """Name the runtime user from the migration user: `{prefix}_migrator` gives `{prefix}_runtime`."""
    if not migrator.endswith(MIGRATOR_SUFFIX):
        raise RuntimeError(f"migrations run as the {MIGRATOR_SUFFIX[1:]} user, not {migrator!r}")
    return migrator.removesuffix(MIGRATOR_SUFFIX) + RUNTIME_SUFFIX


def quote_name(name: str) -> str:
    """`name` as a quoted SQL identifier, any double quote in it doubled."""
    return '"' + name.replace('"', '""') + '"'


def table_name(table: str, schema: str | None = None) -> str:
    """`table` quoted, and qualified by `schema` when one is named."""
    return f"{quote_name(schema)}.{quote_name(table)}" if schema else quote_name(table)


def runtime_grant_sql(table: str, role: str, access: RuntimeAccess | None = None, schema: str | None = None) -> str:
    """The GRANT statement giving `role` its privileges on `table`, in `schema` if one is named.

    `access` defaults to append-only for the platform's append-only tables and read and write for the rest.
    A platform append-only table cannot be given any other access, in whichever schema it is.
    """
    if table in APPEND_ONLY_TABLES:
        if access not in (None, RuntimeAccess.APPEND_ONLY):
            raise ValueError(f"{table} is append-only, so it cannot be {access}")
        access = RuntimeAccess.APPEND_ONLY
    privileges = PRIVILEGES[access or RuntimeAccess.READ_WRITE]
    return f"GRANT {privileges} ON TABLE {table_name(table, schema)} TO {quote_name(role)}"


def runtime_revoke_sql(table: str, role: str, schema: str | None = None) -> str:
    """The REVOKE statement taking all of `role`'s privileges on `table`, in `schema` if one is named."""
    return f"REVOKE ALL ON TABLE {table_name(table, schema)} FROM {quote_name(role)}"


def grant_runtime(*tables: str, access: RuntimeAccess | None = None, schema: str | None = None) -> None:
    """Give the runtime user exactly `access` on `tables`. Call from a migration's upgrade().

    Any earlier grant on the tables is revoked first, so a later migration changes a table's access, for
    example from read-only to append-only, by calling this again, and its downgrade() by calling it with
    the earlier access. With a `schema`, the tables are in that schema, and the runtime user is also given
    `USAGE` on it, without which it can reach none of them; `revoke_runtime` leaves that in place.
    """
    migrator = op.get_bind().execute(text("SELECT current_user")).scalar_one()
    role = runtime_role(migrator)
    if schema:
        # The schema comes from the migration code and the role from the database, never from input.
        # nosemgrep: python.lang.security.audit.formatted-sql-query.formatted-sql-query, python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query  # noqa: E501
        op.execute(f"GRANT USAGE ON SCHEMA {quote_name(schema)} TO {quote_name(role)}")
    for table in tables:
        op.execute(runtime_revoke_sql(table, role, schema))
        op.execute(runtime_grant_sql(table, role, access, schema))


def revoke_runtime(*tables: str, schema: str | None = None) -> None:
    """Revoke the runtime user's privileges on `tables`, in `schema` if one is named. Call from a
    migration's downgrade()."""
    migrator = op.get_bind().execute(text("SELECT current_user")).scalar_one()
    role = runtime_role(migrator)
    for table in tables:
        op.execute(runtime_revoke_sql(table, role, schema))


def create_platform_tables(
    entity_types: Sequence[str] | None = None, *, schema: str | None = None, audit_records: bool = True
) -> None:
    """Create the platform's tables, `auth_sessions` and `audit_records`, with the runtime user's grants.

    Call from a new application's first migration's upgrade(). The schema is written out here, as a
    migration's is, and is the platform's version 1: a later change to it comes with its own helper.
    `entity_types`, if given, are the only entity types `audit_records` accepts. `schema`, if given, is
    where the tables are created, and must already exist. With `audit_records=False` only `auth_sessions`
    is created, for an application that keeps its audit trail elsewhere; it then names no entity types
    and calls none of the later helpers that change `audit_records`.
    """
    if not audit_records and entity_types:
        raise ValueError("entity types are for audit_records, which is not being created")
    op.create_table(
        "auth_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("csrf_token", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column("roles", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_auth_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
        sa.CheckConstraint("provider IN ('internal')", name="ck_auth_sessions_provider"),
        schema=schema,
    )
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"], schema=schema)
    if not audit_records:
        grant_runtime("auth_sessions", schema=schema)
        return

    actor_types = ", ".join(f"'{actor_type.value}'" for actor_type in ActorType)
    audit_constraints = [sa.CheckConstraint(f"actor_type IN ({actor_types})", name="ck_audit_records_actor_type")]
    if entity_types:
        if not all(entity_type.replace("_", "").isalnum() for entity_type in entity_types):
            raise ValueError("entity types are letters, digits and underscores")
        names = ", ".join(f"'{entity_type}'" for entity_type in entity_types)
        audit_constraints.append(sa.CheckConstraint(f"entity_type IN ({names})", name="ck_audit_records_entity_type"))
    op.create_table(
        "audit_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("actor_type", sa.String(20), nullable=False),
        sa.Column("actor_name", sa.String(255), nullable=True),
        sa.Column("correlation_id", sa.String(100), nullable=True),
        sa.Column("reason_code", sa.String(50), nullable=True),
        sa.Column("reason_text", sa.Text(), nullable=True),
        sa.Column("before_state", postgresql.JSONB(), nullable=True),
        sa.Column("after_state", postgresql.JSONB(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_records"),
        *audit_constraints,
        schema=schema,
    )
    op.create_index("ix_audit_records_entity", "audit_records", ["entity_type", "entity_id"], schema=schema)
    op.create_index("ix_audit_records_actor_id", "audit_records", ["actor_id"], schema=schema)
    op.create_index("ix_audit_records_action", "audit_records", ["action"], schema=schema)
    op.create_index("ix_audit_records_created_at", "audit_records", ["created_at"], schema=schema)
    op.create_index(
        "ix_audit_records_correlation_id",
        "audit_records",
        ["correlation_id"],
        schema=schema,
        postgresql_where=sa.text("correlation_id IS NOT NULL"),
    )
    grant_runtime("auth_sessions", "audit_records", schema=schema)


def add_platform_change_stamps(*, schema: str | None = None) -> None:
    """Version 2 of the platform's tables: `audit_records` gains `updated_at`, as every table has one.

    The template's NFR-DAT-01: a record holds when it was created and when it was last changed, equal
    until its first change. An audit record never changes, so its `updated_at` is its `created_at`.
    Call from a migration's upgrade(), after `create_platform_tables`, with the same `schema`.
    """
    op.add_column(
        "audit_records",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        schema=schema,
    )
    audit = sa.table("audit_records", sa.column("updated_at"), sa.column("created_at"), schema=schema)
    op.execute(audit.update().values(updated_at=audit.c.created_at))


def drop_platform_change_stamps(*, schema: str | None = None) -> None:
    """Undo `add_platform_change_stamps`. Call from the same migration's downgrade()."""
    op.drop_column("audit_records", "updated_at", schema=schema)


def add_platform_session_issuer_and_tenant(*, schema: str | None = None) -> None:
    """Version 3 of the platform's tables: `auth_sessions` gains `issuer` and `tenant`, from the sign-in's
    ID token, so a session's caller carries them as a bearer token's does.

    Both may be empty: a session made before them has neither until its person signs in again, and a
    token with no `tid` names no tenant. Call from a migration's upgrade(), after the earlier versions'
    helpers, with the same `schema`. An application with `auth_sessions` alone calls it too.
    """
    op.add_column("auth_sessions", sa.Column("issuer", sa.String(255), nullable=True), schema=schema)
    op.add_column("auth_sessions", sa.Column("tenant", sa.String(255), nullable=True), schema=schema)


def drop_platform_session_issuer_and_tenant(*, schema: str | None = None) -> None:
    """Undo `add_platform_session_issuer_and_tenant`. Call from the same migration's downgrade()."""
    op.drop_column("auth_sessions", "tenant", schema=schema)
    op.drop_column("auth_sessions", "issuer", schema=schema)
