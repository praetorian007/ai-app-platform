# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

## Unreleased

- `ai_app_platform.auth.sessions.delete_sessions_of(db, subject)` is new: it deletes every session of one person and returns how many, so an application can end someone's access at once when it is withdrawn or their permissions change. Before, their sessions kept the permissions they had at sign-in until they ended.
- **`SESSION_IDLE_MINUTES` can be at most 60 and `SESSION_MAX_HOURS` at most 24**, NIST SP 800-63B-4's recommendations for AAL2. An application set higher does not start. The defaults, 30 and 10, are unchanged.
- The log formatter leaves out more fields that name a credential or a person: any name ending in `_token`, `_secret`, `_password`, `_cookie`, `_authorization`, `_api_key`, `_private_key`, `_email`, `_oid` or `_subject`, and names such as `client_assertion`, `database_url` and `preferred_username`. Hyphens and capitals make no difference, so `accessToken` and `Set-Cookie` are covered. It also looks inside mappings, lists and tuples, so a logged set of headers no longer includes `Authorization`. Before, only eight exact names were left out, and only at the top level.
- A field passed through `extra` no longer replaces the line's own `timestamp`, `level`, `logger`, `message`, `correlation_id` or `request_id`. A job outside a request, which has neither ID, may still give its own.
- **A statement may run for 30 seconds at most.** Every connection starts with PostgreSQL's `statement_timeout` set from the new setting `DATABASE_STATEMENT_TIMEOUT_SECONDS`, which defaults to 30. A statement that runs longer ends with SQLSTATE 57014, and the request answers 500. Before, it ran until it finished, holding one of the pool's connections after CloudFront had given up on the request. **Set it to `0`, for no limit, where migrations run, and to `0` or a higher limit for a job with longer statements**; otherwise a long one that worked before is ended.
- An application whose `DATABASE_LOCK_TIMEOUT_SECONDS` is 30 or more must raise `DATABASE_STATEMENT_TIMEOUT_SECONDS` above it, or set it to `0`, to start.

## 0.17.0

- `CorrelationMiddleware` adds `Cache-Control: no-store` to a response that has no `Cache-Control`, including the sign-in endpoints' and error responses. A route that may be cached sets its own header, as before, and keeps it; one that relied on a browser revalidating a response with an `ETag` and no `Cache-Control` now needs `private, no-cache`.
- A bearer token that is an ID token (it carries `nonce`, `at_hash` or `c_hash`) is refused with 401, as is an app-only token that names no client in `azp` or `appid`. Entra ID's access tokens always name one. Before, a person's ID token that carried `roles` was accepted as an app-only token. **A test that signs an app-only token with `azp=None` and no `appid` now gets 401.**
- A provider's signing keys are fetched again once they are an hour old, so a key the provider withdraws stops being trusted without a restart. Before, they were fetched again only for an unknown key ID.
- A failed fetch of the signing keys no longer answers 500: the keys held are kept, the failure is logged as a warning, and the next try is at least a minute later. Checking a token whose key is held no longer waits for a fetch another request is making.
- A sign-in cookie whose values are of the wrong type is treated as unreadable, so the sign-in starts again. Before, some answered 500.
- `GET /api/health` logs a warning naming the kind of error when it cannot reach the database, which it reported only in its 503 response before.
- `POST /api/auth/logout` with no live session answers 200 with the internal provider's sign-out address, and clears the session cookie if one was sent, instead of 401. A person whose session had ended was sent to sign in, and could be signed straight back in, when they chose to sign out. With a live session it is unchanged, including the cross-site request forgery check.

## 0.16.0

- The `filter-in-the-database` Semgrep rule also reports rows read with `session.scalars(...).unique().all()`, as a query that joins related rows reads them, and then counted, indexed or filtered in Python, with or without `list(...)` around them. 0.15.0 missed that form. **An application may get new findings**, such as a page split written with `len()` on such rows; `split_page` replaces it, as it does for the forms 0.15.0 added.

## 0.15.0

- `ai_app_platform.paging.split_page(rows, limit)` is new: a list query reads `limit + 1` rows so the database says whether another page follows, and `split_page` returns the page and its last row, from which the next cursor is made, or `None` at the end of the list (the template's 21-api.md, Pagination).
- `ai_app_platform.schema_checks.constraints_not_matching(metadata, connection)` is new: each check or unique constraint the models and the migrated schema disagree on, by name, including whether a unique constraint treats nulls as equal (`NULLS NOT DISTINCT`). Alembic's `compare_metadata` leaves both out. An application's tests assert it returns an empty list, as they do for the other schema checks.
- The `filter-in-the-database` Semgrep rule also reports rows read with `list(session.scalars(...).all())`, `list(session.execute(...))` or `list(session.execute(...).all())` and then counted, indexed or filtered in Python, which it missed before. **An application may get new findings** when the `security-checks` workflow runs this version's rules: a page split written as `len(rows) > limit` on such rows is one, and `split_page` replaces it. The rule's message names `split_page`.

## 0.14.0

- `ai_app_platform.schemas.Version` is new: the version of a record a change was made from (the template's AR-21), as a request gives it. It takes a JSON whole number from 1 to 2,147,483,647, PostgreSQL's `INTEGER` maximum, and refuses anything else with 400, such as the text `"2"`, the number `2.0` or `true`, which a plain `int` would read as 2 or 1 (the template's 21-api.md, Validation). A field is `version: Version`.
- `python -m ai_app_platform.rule_removal REMOVALS.toml` is new: it carries out the template's procedure in 11-local-development.md, "Checking that tests catch a removed rule". It makes each removal a TOML file lists alone, in a worktree beside the repository, runs the tests the entry names, restores the file and reports each removal as caught, survived, expected to survive with its reason, invalid or timed out. It exits 0 only when every removal is caught or expected. Each set of tests must pass unbroken first. The module's description gives the file's format. It uses only the standard library.

## 0.13.0

- The migration helpers take a `schema`, for an application that keeps its tables in a named schema: `create_platform_tables(schema=...)`, `grant_runtime(..., schema=...)`, `revoke_runtime(..., schema=...)`, `add_platform_change_stamps(schema=...)` and `drop_platform_change_stamps(schema=...)`. The schema must already exist. With a schema, `grant_runtime` also gives the runtime user `USAGE` on it, which `revoke_runtime` leaves in place. Without one, each helper does what it did before. The platform's models name no schema: the application's session factory places them in its schema with SQLAlchemy's `schema_translate_map`.
- `create_platform_tables(audit_records=False)` creates `auth_sessions` alone, for an application that keeps its audit trail elsewhere. It refuses `entity_types`, which are for `audit_records`, and such an application calls none of the later helpers that change `audit_records`.
- `runtime_revoke_sql` is new, alongside `runtime_grant_sql`. Both quote the names they are given, doubling any double quote in them.
- `AuthContext` carries `issuer`, the token's validated `iss`, and `tenant`, its `tid` where it has a non-empty one, as Entra ID's tokens always do: for a bearer token from the token, and for a session from the ID token it was signed in with. An application that keys people on tenant and object ID reads them here, rather than being told the tenant in a setting of its own.
- `auth_sessions` gains `issuer` and `tenant`, both nullable. The new helper `add_platform_session_issuer_and_tenant()`, the platform tables' version 3, adds them, with `drop_platform_session_issuer_and_tenant()` for the downgrade: an application calls it from a new migration before it upgrades, as `AuthSession` now maps both columns. A session made before then has neither until its person signs in again.
- `TestIssuer`'s tokens name a tenant, `testing.TEST_TENANT`; pass `tid=None` for a token without one.
- The new setting `SESSION_COOKIE_BROWSER_ONLY`, false by default, sends the session cookie with no `Max-Age` or `Expires`, so the browser is asked to keep it only while it is open. The session's idle limit, longest life and sign-out on the server are unchanged.
- The new setting `AUTH_CLIENT_ASSERTION_ALGORITHM`, `RS256` by default, may be `PS256`: the client assertion is then signed with PS256 and names the certificate by its SHA-256 thumbprint (`x5t#S256`) alone, as Entra ID's certificate credentials page now describes. `RS256` sends both thumbprints, as before. The assertion's `aud` (the token endpoint) and `typ` (`JWT`) are unchanged either way. `ClientCertificate.client_assertion` and `client_authentication` take the algorithm as an argument.

## 0.12.0

- `GET /api/auth/session` returns the signed-in person's `subject` (the claim `AUTH_SUBJECT_CLAIM` names, Entra ID's object ID), as `AuthContext` carries it. The web platform package 0.3.0 reads it. An application whose web interface uses a generated client regenerates its OpenAPI document.
- The sign-in callback checks the return path again before it redirects, and goes to `/` when it is not a path on the application's own address. The path is kept between the sign-in's start and its callback in a cookie that is not signed.
- The callback logs the provider's `error` only when it is a plain code of 1 to 64 letters, digits, dots, underscores or hyphens, such as `access_denied`, and `unrecognised` otherwise, as it comes through the browser.
- The new setting `DATABASE_CA_BUNDLE` names the certificate authorities trusted when `DATABASE_SSL_MODE` is `verify-full`. It defaults to `/opt/rds/global-bundle.pem`, the path used before, which `database.RDS_CA_BUNDLE` still names.
- The sign-in callback's OpenAPI description no longer includes a note on how it runs, added in 0.11.0; that note is a code comment. An application that generates its client from the OpenAPI document regenerates it once.

## 0.11.0

- An inbound `X-Correlation-ID` is kept only when it is 1 to 64 letters, digits, dots, underscores or hyphens. Anything else is replaced with a generated UUID, as a missing one already was, and the request is never refused for it. Before, any value was echoed into the logs and the response, and one over 100 characters failed the request's audited write, as `audit_records.correlation_id` is `String(100)`.
- Every refusal by authentication, the permission check or the cross-site request forgery check carries a reason, `ai_app_platform.auth.context.RefusalReason`, as the `reason` attribute of `AuthenticationError` and `AccessDeniedError`. A forged request (`csrf_token`, `origin`) is now told from a missing permission (`missing_permission`). Both exceptions take `reason` as a keyword argument; one an application raises without it has the reason `application`. The answers to the caller are unchanged.
- `configure` takes an optional `on_auth_refused(request, reason, caller)` hook, called with each request the platform refuses: a 401, a 403, or a sign-in that ends on the failure page (`provider_error`, `sign_in_flow`, `code_exchange_refused`, `code_exchange_failed`, `invalid_id_token`). `caller` is the `AuthContext` where one was authenticated, as for a 403 (for a forged request, the person whose session it used), and `None` otherwise. An application uses it to keep its own security events. It runs on four threads of its own (`config.HOOK_THREADS`), not the shared ones routes run on, and further calls wait their turn, so a flood of refused requests slows only refused requests. Anyone can make a request that is refused, so the hook must be cheap: write to a logger or a queue, not one database write for each refusal. With no hook, nothing is done. A hook that raises is logged and does not change the answer.
- `GET /api/auth/callback` is asynchronous, so waiting for the hook holds no shared thread; the code exchange and the session's creation still run on a worker thread.
- A code exchange that fails by raising (the token endpoint unreachable or timing out, or a success whose body is not a JSON object) ends on the sign-in failure page with the reason `code_exchange_failed`. Before, it answered 500.

## 0.10.1

- `TestIssuer`'s key is 3072 bits, from 2048, as Semgrep's registry rules now require of an RSA key. Tokens it signs are validated as before; making the key takes a moment longer, once per test run.

## 0.10.0

- `ai_app_platform.schema_checks` is new, with two checks an application's tests run over its schema, for the template's 30-data-model.md conventions: `keys_without_insert_sentinel(metadata)` lists the tables whose key is not generated in Python as well as by the database and marked as the insert sentinel, and `foreign_keys_without_index(connection)` lists each foreign key in the migrated database whose column leads no index. Each returns an empty list when the schema follows the convention, so a test asserts `== []`.
- `AuthSession.id` is generated in Python as well as by the database and is the insert sentinel, as the template's convention asks and `AuditRecord.id` already was. The table is unchanged, so no migration is needed.

## 0.9.0

- A save whose version check matches no row (SQLAlchemy's `StaleDataError`) answers 409 `CONFLICT` with the message "The record has changed since it was loaded. Reload it and try again.", where it answered 500 `INTERNAL_ERROR`. `install_error_handlers` registers the handler as a backstop: an application that turns the error into its own `ConflictError`, or registers its own handler for it after `install_error_handlers`, keeps its own response.

## 0.8.0

- A wait for a lock is limited. Every connection starts with PostgreSQL's `lock_timeout` set from the new setting `DATABASE_LOCK_TIMEOUT_SECONDS`, which defaults to 5 and must be positive. A wait that lasts longer ends with SQLSTATE 55P03. Before, a wait lasted as long as the lock was held.
- A request the database asks to be made again answers 409 with the code `RETRY` and the message "The record is being changed by someone else. Try again.", where it answered 500 `INTERNAL_ERROR`. That covers a deadlock (40P01), an expired lock wait (55P03) and a serialisation failure (40001). `install_error_handlers` registers the handler, and logs each one as a warning with its SQLSTATE, without the database's message. Any other database error is still a 500.

## 0.7.0

- Roles are called permissions, as the template's 50-auth.md now names them, and the names an application uses change with it:
  - `require_role` is `require_permission`, in `ai_app_platform.auth.permissions` (formerly `auth.roles`). It still passes when the caller holds any one of the permissions listed. A route that needs two permissions, such as one to change records and one to read them, declares a `require_permission` for each.
  - `AuthContext.roles` is `AuthContext.permissions`, and `AuthSession.roles` is `AuthSession.permissions`. The `auth_sessions` column keeps its name, so no migration is needed.
  - `GET /api/auth/session` returns `permissions` instead of `roles`. The web platform package 0.2.0 reads it.
  - `TestIssuer` takes `permissions`. Tokens still carry them in the `roles` claim, as Entra ID does.
- `AuthContext.highest_role` is removed. It ranked roles by precedence, which the template's rule that no permission is assumed from another does not allow, and no specification used it.

## 0.6.0

- `ai_app_platform.schemas.DecimalString` is new: a decimal value that travels in JSON as a string, so no digit is lost to a float (the template's 21-api.md, Decimal values). FastAPI reads a JSON number as a float, which cut a value such as `123456789012.1234567891` to `123456789012.12346` without an error. A field is `Annotated[Decimal, DecimalString(max_digits=..., decimal_places=..., ge=... or gt=..., le=... or lt=...)]`, and a definition without its digits, its decimal places or both bounds is refused. A request that sends the value as a JSON number, or as text with an exponent, a sign other than `-`, or too many digits, is refused with 400. Responses write it as plain decimal text, and the OpenAPI document describes it as a string with the `decimal` format and a pattern. The package now declares `pydantic-core`, which it imports for the type; `pydantic` already pins its version.

## 0.5.1

- Audit records added in one transaction are inserted in batches of up to 1,000 rows a statement, rather than one statement each. `AuditRecord.id` is generated in Python as well as by the database and is SQLAlchemy's insert sentinel. Inserting 1,000 audit records took about 5 seconds locally and now takes under one. The table is unchanged, so no migration is needed.

## 0.5.0

- `grant_runtime` takes an `access` argument, a `RuntimeAccess`: `READ_WRITE` (the default), `APPEND_ONLY` for records that are added but never changed, or `READ_ONLY` for records only migrations write, such as versions of rule configuration. The database then refuses a change the runtime user may not make. `audit_records` stays append-only whatever is asked. `grant_runtime` now revokes the runtime user's earlier grant before it grants, so a later migration changes a table's access by calling it again, and that migration's downgrade by calling it with the earlier access.

## 0.4.0

- `ai_app_platform.semgrep` is new: Semgrep rules for the application's API, held with the package so they change with its version. `RULES` is the folder that holds them. The first, `filter-in-the-database`, reports rows loaded and then filtered, counted, sorted or picked in Python rather than in the query (the template's 99-generation-rules.md, Layers). The `security-checks` workflow runs them when given the API's directory (workflows 0.4.0). A finding that is right in context is marked with `# nosemgrep: filter-in-the-database` and the reason.

## 0.3.1

- `ai_app_platform.traceability` skips fenced code blocks in specifications, so the `Requirements:` lines and headings in a template's example sections are no longer reported as sections that name no requirement.

## 0.3.0

- `add_platform_change_stamps` is new: version 2 of the platform's tables, giving `audit_records` an `updated_at` column, as every table has one (the template's NFR-DAT-01). An audit record never changes, so the helper sets `updated_at` to `created_at`. An application calls it from a new migration, and drops it in that migration's downgrade with `drop_platform_change_stamps`; a new application's first migration calls it after `create_platform_tables`. `AuditRecord` has the column, so the application's schema drift check fails until the migration is added.
- `AuthSession.updated_at` is set on every change to a session, not only when its last-used time is refreshed.

## 0.2.0

- `ai_app_platform.traceability` is new: `python -m ai_app_platform.traceability` checks that each requirement ID a specification's `Requirements:` line or a test cites is a requirement, that each test names the requirements it verifies, and that the committed trace report is current; `--write` regenerates the report. The `traceability-check` reusable workflow runs it.

## 0.1.1

- The package is marked as typed (`py.typed`), so type checkers such as Pyright read its types instead of reporting it as an untyped library.

## 0.1.0

The first release: the code the first application built, moved here unchanged (the standard's work plan, Feature F03.2).
