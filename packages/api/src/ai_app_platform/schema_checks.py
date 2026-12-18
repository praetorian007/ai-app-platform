"""Checks an application's tests run over its schema, for the template's data model conventions.

The template's 30-data-model.md requires every table's key to be generated in Python as well as by the
database and marked as the insert sentinel, so rows added together are inserted in batches, and every
foreign key column to lead an index. It also requires the models and the migrations to describe the same
schema, which Alembic's `compare_metadata` checks except for check constraints and whether a unique
constraint treats nulls as equal. A model or migration that misses one still works, so only a check finds
it. An application's tests assert that each check returns an empty list:

    assert keys_without_insert_sentinel(Base.metadata) == []
    assert foreign_keys_without_index(db_session.connection()) == []
    assert constraints_not_matching(Base.metadata, db_session.connection()) == []
"""

from sqlalchemy import CheckConstraint, Connection, MetaData, UniqueConstraint, text


def keys_without_insert_sentinel(metadata: MetaData) -> list[str]:
    """The tables whose key is not generated in Python or is not the insert sentinel, by name.

    A table with a key of more than one column is listed too: the convention is one generated key.
    """
    missing: list[str] = []
    for table in metadata.sorted_tables:
        columns = list(table.primary_key.columns)
        if len(columns) != 1 or columns[0].default is None or not columns[0]._insert_sentinel:  # pyright: ignore[reportPrivateUsage]
            missing.append(table.name)
    return missing


def foreign_keys_without_index(connection: Connection, schema: str = "public") -> list[tuple[str, str]]:
    """Each foreign key in the database whose first column leads no index, as (table, column), in order.

    Reads the migrated schema, so an index left out of a migration is found as well as one left out of
    a model. Every column of a foreign key of several columns should be covered by the index; the check
    looks at the first, which an index serving the key leads.
    """
    rows = connection.execute(
        text(
            """
            SELECT c.conrelid::regclass::text AS table_name, a.attname AS column_name
            FROM pg_constraint c
            JOIN pg_namespace n ON n.oid = c.connamespace
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
            WHERE c.contype = 'f'
              AND n.nspname = :schema
              AND NOT EXISTS (
                  SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1]
              )
            ORDER BY 1, 2
            """
        ),
        {"schema": schema},
    )
    return [(row.table_name, row.column_name) for row in rows]


def constraints_not_matching(
    metadata: MetaData, connection: Connection, schema: str = "public"
) -> list[tuple[str, str, str]]:
    """Each check or unique constraint the models and the migrated schema disagree on, as (table, name, issue).

    The issue is "only in the models", "only in the database", or "nulls not distinct only in the models"
    or "only in the database" for a unique constraint that treats nulls as equal on one side alone. Only the
    tables the metadata holds in `schema` are compared. Constraints are compared by name, so each is named,
    as the template's 30-data-model.md requires; a column's `unique=True` takes the name PostgreSQL gives
    it, `{table}_{column}_key`.
    """
    tables = {table.name: table for table in metadata.tables.values() if (table.schema or schema) == schema}
    in_models: dict[tuple[str, str], tuple[str, bool]] = {}
    for table in tables.values():
        for constraint in table.constraints:
            if isinstance(constraint, CheckConstraint) and constraint.name:
                in_models[(table.name, str(constraint.name))] = ("check", False)
            elif isinstance(constraint, UniqueConstraint):
                columns = "_".join(column.name for column in constraint.columns)
                name = str(constraint.name or f"{table.name}_{columns}_key")
                in_models[(table.name, name)] = (
                    "unique",
                    bool(constraint.dialect_options["postgresql"]["nulls_not_distinct"]),
                )
    rows = connection.execute(
        text(
            """
            SELECT r.relname AS table_name, c.conname AS name, c.contype AS kind,
                   COALESCE(i.indnullsnotdistinct, false) AS nulls_not_distinct
            FROM pg_constraint c
            JOIN pg_class r ON r.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = c.connamespace
            LEFT JOIN pg_index i ON i.indexrelid = c.conindid
            WHERE c.contype IN ('c', 'u') AND n.nspname = :schema
            """
        ),
        {"schema": schema},
    )
    in_database: dict[tuple[str, str], tuple[str, bool]] = {
        (row.table_name, row.name): ("check" if row.kind == "c" else "unique", bool(row.nulls_not_distinct))
        for row in rows
        if row.table_name in tables
    }
    issues: list[tuple[str, str, str]] = []
    for table_name, name in sorted(in_models.keys() | in_database.keys()):
        model, database = in_models.get((table_name, name)), in_database.get((table_name, name))
        if database is None:
            issues.append((table_name, name, "only in the models"))
        elif model is None:
            issues.append((table_name, name, "only in the database"))
        elif model[0] != database[0]:
            issues.append(
                (table_name, name, f"a {model[0]} constraint in the models, a {database[0]} constraint in the database")
            )
        elif model[1] != database[1]:
            issues.append((table_name, name, f"nulls not distinct only in the {'models' if model[1] else 'database'}"))
    return issues
