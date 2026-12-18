# ai-app-platform: the API platform

This folder holds the platform code every FastAPI application built from the AI application template needs, released as one Python package, `ai_app_platform`. It implements the template's `20-api-scaffold.md`, `31-audit.md` and `50-auth.md`, and imports nothing of any application's.

| Module | What it provides |
|---|---|
| `config` | `configure(settings=..., session_factory=..., after_authentication=..., on_auth_refused=...)`: what the application gives the platform once, at start-up |
| `settings` | `PlatformSettings`, which the application's settings class extends, with the checks deployed environments need |
| `database` | The declarative `Base` the application's models use, `create_database_engine`, and the Secrets Manager credential provider |
| `dependencies` | `get_db`, `DbSession`, `authenticate` and `Auth` for FastAPI routes |
| `auth` | Sign-in and access: OIDC providers, web sign-in, server-side sessions, CSRF checks, bearer tokens, `require_permission` |
| `audit` | The `audit_records` model and `AuditService` |
| `middleware` | Correlation and request IDs, request logging, unexpected errors |
| `errors` | The error response shape, `error_body`, and `install_error_handlers` |
| `routes` | `GET /api/health` (`routes.health`) and the `/api/auth/` sign-in endpoints (`routes.auth`) |
| `schemas` | The error and pagination schemas, `Version` for the version a change was made from, and `DecimalString` for decimal values, which travel as strings |
| `migrations` | `grant_runtime` (read and write, append-only or read-only, as `RuntimeAccess` names) and `revoke_runtime` for the runtime database user, and `create_platform_tables` for a new application's first migration, each in the database's search path or a named schema |
| `logging_config` | One JSON log formatter |
| `semgrep` | Semgrep rules for the application's API, which the `security-checks` workflow runs at this package's version: `filter-in-the-database` (the template's 99-generation-rules.md, Layers) |
| `testing` | `TestIssuer`, a key pair an application's tests sign tokens with |
| `schema_checks` | `keys_without_insert_sentinel`, `foreign_keys_without_index` and `constraints_not_matching`, which an application's tests assert are empty, for the template's key, foreign key index and constraint conventions |
| `paging` | `split_page`, which separates a page from the extra row a `LIMIT limit + 1` query reads to show another page follows |
| `rule_removal` | `python -m ai_app_platform.rule_removal REMOVALS.toml`, run from the repository root: breaks each rule a change adds in turn, in a separate worktree, and reports whether its tests caught it (the template's 11-local-development.md, Checking that tests catch a removed rule) |

## Installing it

`{platform-owner}` stands for the owner of this repository, in lower case ([README](../../README.md#packages)).

Each release is a git tag, `api-v{version}`, on this public repository, so installing needs no credential. In the application's `pyproject.toml`:

```toml
[project]
dependencies = ["ai-app-platform"]

[tool.uv.sources]
ai-app-platform = { git = "https://github.com/{platform-owner}/ai-app-platform", tag = "api-v0.1.1", subdirectory = "packages/api" }
```

`uv lock` records the tag's commit, so development, the pull request checks and the image all install the same code. uv fetches git sources with `git`, so an image's build stage installs it; the runtime stage, which copies only the virtual environment, does not need it.

Install from the tag, not from the wheel attached to the release. Dependabot checks a URL source's download link before updating, and GitHub's signed link for a release file refuses that check, so with the wheel URL Dependabot updates none of the application's Python dependencies.

To upgrade, change the version in the tag, run `uv lock`, and read the [changelog](CHANGELOG.md).

## Using it

An application:

1. Declares its settings by extending `PlatformSettings`, and its models on `ai_app_platform.database.Base`.
2. Creates its engine with `create_database_engine(settings)` and a session factory from it.
3. Calls `ai_app_platform.config.configure(...)` with its settings, session factory and any `after_authentication` and `on_auth_refused` hooks (`on_auth_refused` is called for every refused request, whose number anyone can raise, so it must be cheap: a logger or a queue, not a database write each time), adds the platform's middleware and `install_error_handlers(app)`, and includes `routes.health.router` and `routes.auth.router`.
4. In its first migration, calls `create_platform_tables(entity_types=[...])`, then each later version's helper in order: `add_platform_change_stamps()` and `add_platform_session_issuer_and_tenant()`.

An application that keeps its tables in a named schema creates the schema in its first migration, then passes it to each helper: `create_platform_tables(entity_types=[...], schema="its_schema")`, and `grant_runtime(..., schema="its_schema")` for its own tables. The platform's models name no schema, so the session factory given to `configure` places them with SQLAlchemy's `schema_translate_map`, for example `sessionmaker(bind=engine.execution_options(schema_translate_map={None: "its_schema"}))`. An application that keeps its audit trail elsewhere calls `create_platform_tables(audit_records=False)`, which creates `auth_sessions` alone, then `add_platform_session_issuer_and_tenant()` but not `add_platform_change_stamps()`.

## Developing

```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv run pyright
TEST_DATABASE_URL=postgresql+psycopg://{prefix}_migrator:{password}@localhost:5432/{prefix}_test uv run pytest
```

The tests need a PostgreSQL database whose name ends in `_test`, owned by a `{prefix}_migrator` user, with a `{prefix}_runtime` role; `tests/database-users.sql` creates them, as the pull request checks do.
