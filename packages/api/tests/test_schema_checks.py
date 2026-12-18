"""The schema checks applications run over their models and migrated schema (schema_checks.py)."""

import uuid

from sqlalchemy import CheckConstraint, Column, Integer, MetaData, Table, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Session

from ai_app_platform.database import Base
from ai_app_platform.schema_checks import (
    constraints_not_matching,
    foreign_keys_without_index,
    keys_without_insert_sentinel,
)


def key(**kwargs: object) -> Column[uuid.UUID]:
    return Column("id", PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"), **kwargs)  # pyright: ignore[reportArgumentType]


def test_the_platforms_own_keys_are_generated_in_python_as_the_insert_sentinel() -> None:
    assert keys_without_insert_sentinel(Base.metadata) == []


def test_a_key_not_generated_in_python_or_not_the_sentinel_is_listed() -> None:
    metadata = MetaData()
    Table("good", metadata, key(default=uuid.uuid4, insert_sentinel=True))
    Table("database_only", metadata, key(insert_sentinel=True))
    Table("not_sentinel", metadata, key(default=uuid.uuid4))
    Table(
        "two_columns",
        metadata,
        Column("a", Integer, primary_key=True, default=1, insert_sentinel=True),
        Column("b", Integer, primary_key=True),
    )

    assert sorted(keys_without_insert_sentinel(metadata)) == ["database_only", "not_sentinel", "two_columns"]


def test_a_foreign_key_without_an_index_is_listed_until_one_leads_with_it(db_session: Session) -> None:
    connection = db_session.connection()
    connection.execute(text("CREATE TABLE check_parents (id integer PRIMARY KEY)"))
    connection.execute(
        text(
            "CREATE TABLE check_children (id integer PRIMARY KEY, other integer, "
            "parent_id integer REFERENCES check_parents (id))"
        )
    )
    assert foreign_keys_without_index(connection) == [("check_children", "parent_id")]

    connection.execute(text("CREATE INDEX ix_check_children_other_parent ON check_children (other, parent_id)"))
    assert foreign_keys_without_index(connection) == [("check_children", "parent_id")]

    connection.execute(text("CREATE INDEX ix_check_children_parent_id ON check_children (parent_id)"))
    assert foreign_keys_without_index(connection) == []


def test_another_schemas_foreign_keys_are_not_listed(db_session: Session) -> None:
    connection = db_session.connection()
    connection.execute(text("CREATE SCHEMA check_elsewhere"))
    connection.execute(text("CREATE TABLE check_elsewhere.parents (id integer PRIMARY KEY)"))
    connection.execute(
        text(
            "CREATE TABLE check_elsewhere.children "
            "(id integer PRIMARY KEY, parent_id integer REFERENCES check_elsewhere.parents (id))"
        )
    )

    assert foreign_keys_without_index(connection) == []
    assert foreign_keys_without_index(connection, schema="check_elsewhere") == [
        ("check_elsewhere.children", "parent_id")
    ]


def constraint_tables(connection, *, check: str = "amount >= 0", nulls: str = "NULLS NOT DISTINCT") -> None:
    connection.execute(
        text(
            "CREATE TABLE check_orders (id integer PRIMARY KEY, scope integer, label text, code text UNIQUE, "
            f"amount integer, CONSTRAINT ck_check_orders_amount CHECK ({check}), "
            f"CONSTRAINT uq_check_orders_scope_label UNIQUE {nulls} (scope, label))"
        )
    )


def constraint_metadata(*, check: bool = True, nulls_not_distinct: bool = True) -> MetaData:
    metadata = MetaData()
    table = Table(
        "check_orders",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("scope", Integer),
        Column("label", Text),
        Column("code", Text, unique=True),
        Column("amount", Integer),
        UniqueConstraint(
            "scope", "label", name="uq_check_orders_scope_label", postgresql_nulls_not_distinct=nulls_not_distinct
        ),
    )
    if check:
        table.append_constraint(CheckConstraint("amount >= 0", name="ck_check_orders_amount"))
    return metadata


def test_models_and_a_schema_with_the_same_constraints_match(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)

    assert constraints_not_matching(constraint_metadata(), connection) == []


def test_a_check_constraint_on_one_side_alone_is_listed(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)

    assert constraints_not_matching(constraint_metadata(check=False), connection) == [
        ("check_orders", "ck_check_orders_amount", "only in the database")
    ]

    connection.execute(text("ALTER TABLE check_orders DROP CONSTRAINT ck_check_orders_amount"))
    assert constraints_not_matching(constraint_metadata(), connection) == [
        ("check_orders", "ck_check_orders_amount", "only in the models")
    ]


def test_nulls_not_distinct_on_one_side_alone_is_listed(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)

    assert constraints_not_matching(constraint_metadata(nulls_not_distinct=False), connection) == [
        ("check_orders", "uq_check_orders_scope_label", "nulls not distinct only in the database")
    ]


def test_nulls_not_distinct_only_in_the_models_is_listed(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection, nulls="")

    assert constraints_not_matching(constraint_metadata(), connection) == [
        ("check_orders", "uq_check_orders_scope_label", "nulls not distinct only in the models")
    ]


def test_a_column_unique_constraint_takes_the_name_postgresql_gives_it(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)
    connection.execute(text("ALTER TABLE check_orders DROP CONSTRAINT check_orders_code_key"))

    assert constraints_not_matching(constraint_metadata(), connection) == [
        ("check_orders", "check_orders_code_key", "only in the models")
    ]


def test_a_constraint_of_another_kind_with_the_same_name_is_listed(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)
    metadata = constraint_metadata(check=False)
    metadata.tables["check_orders"].append_constraint(UniqueConstraint("amount", name="ck_check_orders_amount"))

    assert constraints_not_matching(metadata, connection) == [
        (
            "check_orders",
            "ck_check_orders_amount",
            "a unique constraint in the models, a check constraint in the database",
        )
    ]


def test_tables_outside_the_metadata_or_the_schema_are_not_compared(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)
    connection.execute(
        text("CREATE TABLE check_others (id integer PRIMARY KEY, n integer CONSTRAINT ck_n CHECK (n > 0))")
    )
    connection.execute(text("CREATE SCHEMA check_elsewhere"))
    connection.execute(
        text("CREATE TABLE check_elsewhere.check_orders (id integer PRIMARY KEY, CONSTRAINT ck_other CHECK (id > 0))")
    )

    assert constraints_not_matching(constraint_metadata(), connection) == []
    assert constraints_not_matching(constraint_metadata(), connection, schema="check_elsewhere") == [
        ("check_orders", "check_orders_code_key", "only in the models"),
        ("check_orders", "ck_check_orders_amount", "only in the models"),
        ("check_orders", "ck_other", "only in the database"),
        ("check_orders", "uq_check_orders_scope_label", "only in the models"),
    ]


def test_an_unnamed_check_constraint_is_listed_by_the_name_postgresql_gives_it(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)
    connection.execute(text("ALTER TABLE check_orders ADD CHECK (scope > 0)"))
    metadata = constraint_metadata()
    metadata.tables["check_orders"].append_constraint(CheckConstraint("scope > 0"))

    assert constraints_not_matching(metadata, connection) == [
        ("check_orders", "check_orders_scope_check", "only in the database")
    ]


def test_the_metadatas_tables_in_another_schema_are_not_compared(db_session: Session) -> None:
    connection = db_session.connection()
    constraint_tables(connection)
    metadata = constraint_metadata()
    Table(
        "check_elsewhere_orders",
        metadata,
        Column("id", Integer, primary_key=True),
        CheckConstraint("id > 0", name="ck_check_elsewhere_orders_id"),
        schema="check_elsewhere",
    )

    assert constraints_not_matching(metadata, connection) == []
