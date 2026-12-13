"""Unit tests for the runtime grants made by migrations."""

import pytest

from ai_app_platform.migrations import RuntimeAccess, runtime_grant_sql, runtime_revoke_sql, runtime_role, table_name


def test_runtime_role_is_named_from_the_migration_user() -> None:
    assert runtime_role("example_migrator") == "example_runtime"
    assert runtime_role("other_migrator") == "other_runtime"


def test_migrations_refuse_any_other_user() -> None:
    with pytest.raises(RuntimeError, match="migrator user"):
        runtime_role("example")


def test_audit_records_are_insert_and_read_only() -> None:
    assert (
        runtime_grant_sql("audit_records", "example_runtime")
        == 'GRANT SELECT, INSERT ON TABLE "audit_records" TO "example_runtime"'
    )


def test_other_tables_get_read_and_write() -> None:
    assert runtime_grant_sql("assertions", "example_runtime") == (
        'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "assertions" TO "example_runtime"'
    )


def test_a_table_can_be_read_only() -> None:
    assert runtime_grant_sql("rule_versions", "example_runtime", RuntimeAccess.READ_ONLY) == (
        'GRANT SELECT ON TABLE "rule_versions" TO "example_runtime"'
    )


def test_a_table_can_be_append_only() -> None:
    assert runtime_grant_sql("rule_versions", "example_runtime", RuntimeAccess.APPEND_ONLY) == (
        'GRANT SELECT, INSERT ON TABLE "rule_versions" TO "example_runtime"'
    )


@pytest.mark.parametrize("access", [RuntimeAccess.READ_WRITE, RuntimeAccess.READ_ONLY])
def test_audit_records_cannot_be_given_other_access(access: RuntimeAccess) -> None:
    with pytest.raises(ValueError, match="append-only"):
        runtime_grant_sql("audit_records", "example_runtime", access)


def test_a_grant_names_the_tables_schema() -> None:
    assert runtime_grant_sql("assertions", "example_runtime", schema="example_app") == (
        'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "example_app"."assertions" TO "example_runtime"'
    )


def test_audit_records_are_append_only_in_any_schema() -> None:
    assert runtime_grant_sql("audit_records", "example_runtime", schema="example_app") == (
        'GRANT SELECT, INSERT ON TABLE "example_app"."audit_records" TO "example_runtime"'
    )
    with pytest.raises(ValueError, match="append-only"):
        runtime_grant_sql("audit_records", "example_runtime", RuntimeAccess.READ_WRITE, schema="example_app")


def test_a_revoke_names_the_tables_schema() -> None:
    assert (
        runtime_revoke_sql("assertions", "example_runtime") == 'REVOKE ALL ON TABLE "assertions" FROM "example_runtime"'
    )
    assert runtime_revoke_sql("assertions", "example_runtime", schema="example_app") == (
        'REVOKE ALL ON TABLE "example_app"."assertions" FROM "example_runtime"'
    )


def test_a_double_quote_in_a_name_is_doubled() -> None:
    assert table_name('odd"name', 'odd"schema') == '"odd""schema"."odd""name"'
