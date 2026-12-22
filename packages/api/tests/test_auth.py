"""Sign-in, sessions, cross-site request forgery checks and actor types (specs/50-auth.md)."""

import asyncio
import logging
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import httpx
import jwt
import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_app_platform import config
from ai_app_platform.audit.models import AuditRecord
from ai_app_platform.auth.context import AccessDeniedError, AuthContext, RefusalReason
from ai_app_platform.auth.sessions import AuthSession, delete_sessions_of, hash_cookie
from ai_app_platform.auth.web_sign_in import (
    CLIENT_ASSERTION_TYPE,
    FLOW_COOKIE,
    FLOW_LIFETIME_SECONDS,
    ClientCertificate,
    SignInFlow,
    set_client_certificate,
)
from ai_app_platform.logging_config import correlation_id_var
from ai_app_platform.routes.auth import get_http_client
from ai_app_platform.settings import PlatformSettings
from ai_app_platform.testing import API_CLIENT_ID, ISSUER, TEST_ISSUER, TEST_TENANT
from tests.application import app

APP = "http://localhost:5173"
PERSON = "00000000-0000-4000-8000-0000000000aa"


class TokenEndpoint:
    """Stands in for the issuer's token endpoint, recording what the API sends."""

    def __init__(self) -> None:
        self.requests: list[dict[str, list[str]]] = []
        self.id_token_claims: dict[str, Any] = {}
        self.status_code = 200
        self.failure: str | None = None  # "unreachable", "not JSON" or "not an object"

    def handle(self, request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        self.requests.append(form)
        if self.failure == "unreachable":
            raise httpx.ConnectError("unreachable", request=request)
        if self.failure == "not JSON":
            return httpx.Response(200, content=b"<html>not JSON</html>")
        if self.failure == "not an object":
            return httpx.Response(200, json=["id_token"])
        if self.status_code != 200:
            return httpx.Response(self.status_code, json={"error": "invalid_grant"})
        return httpx.Response(200, json={"id_token": TEST_ISSUER.sign(self.id_token_claims)})


@pytest.fixture
def token_endpoint(client: TestClient) -> Generator[TokenEndpoint]:
    endpoint = TokenEndpoint()

    def http_client() -> Generator[httpx.Client]:
        with httpx.Client(transport=httpx.MockTransport(endpoint.handle)) as stub:
            yield stub

    app.dependency_overrides[get_http_client] = http_client
    yield endpoint
    app.dependency_overrides.pop(get_http_client, None)


def start(client: TestClient, return_to: str = "/records") -> tuple[SignInFlow, str]:
    response = client.get("/api/auth/login", params={"return_to": return_to}, follow_redirects=False)
    assert response.status_code == 302
    flow_cookie = response.cookies[FLOW_COOKIE]
    return SignInFlow.from_cookie(flow_cookie), response.headers["location"]


def id_token_claims(flow: SignInFlow, **overrides: Any) -> dict[str, Any]:
    claims = TEST_ISSUER.claims(["record.read"], subject=PERSON, nonce=flow.nonce, name="Sam Editor")
    claims.pop("scp", None)
    claims.update(overrides)
    return claims


def finish(client: TestClient, flow: SignInFlow | None, *, state: str | None = None) -> httpx.Response:
    return client.get(
        "/api/auth/callback",
        params={"code": "the-code", "state": state or (flow.state if flow else "s")},
        headers={"Cookie": f"{FLOW_COOKIE}={flow.to_cookie()}"} if flow else {},
        follow_redirects=False,
    )


def restarted_flow(response: httpx.Response) -> SignInFlow:
    """The flow a callback started again, after checking it sends the browser to the provider."""
    assert response.status_code == 302
    assert response.headers["location"].startswith(f"{ISSUER}/authorize?")
    flow = SignInFlow.from_cookie(response.cookies[FLOW_COOKIE])
    assert parse_qs(urlparse(response.headers["location"]).query)["state"] == [flow.state]
    return flow


def assert_failure_page(response: httpx.Response, return_to: str) -> None:
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("text/html")
    assert "Sign-in failed" in response.text
    assert f'href="/api/auth/login?provider=internal&amp;return_to={quote(return_to, safe="")}"' in response.text
    assert response.headers["X-Correlation-ID"] in response.text
    assert f'{FLOW_COOKIE}=""' in response.headers["set-cookie"]


def session_cookie(response: httpx.Response) -> str:
    header = next(
        value
        for name, value in response.headers.multi_items()
        if name == "set-cookie" and value.startswith("__Host-session=")
    )
    return header.split(";")[0].split("=", 1)[1]


class TestSignIn:
    def test_login_redirects_to_the_provider_with_pkce(self, client: TestClient) -> None:
        flow, location = start(client)
        query = parse_qs(urlparse(location).query)
        assert location.startswith(f"{ISSUER}/authorize?")
        assert query["redirect_uri"] == [f"{APP}/api/auth/callback"]
        assert query["code_challenge_method"] == ["S256"]
        assert query["state"] == [flow.state]

    def test_the_flow_cookie_is_host_only_and_hidden_from_scripts(self, client: TestClient) -> None:
        response = client.get("/api/auth/login", follow_redirects=False)
        cookie = response.headers["set-cookie"].lower()
        for attribute in ("httponly", "secure", "samesite=lax", "path=/", "max-age=3600"):
            assert attribute in cookie
        assert "domain=" not in cookie

    @pytest.mark.parametrize("return_to", ["//evil.example", "https://evil.example/"])
    def test_login_refuses_to_return_elsewhere(self, client: TestClient, return_to: str) -> None:
        response = client.get("/api/auth/login", params={"return_to": return_to}, follow_redirects=False)
        assert response.headers["location"] == f"{APP}/"
        assert FLOW_COOKIE not in response.cookies

    def test_the_callback_creates_a_session_and_returns_to_the_page(
        self, client: TestClient, token_endpoint: TokenEndpoint, db_session: Session
    ) -> None:
        flow, _ = start(client)
        token_endpoint.id_token_claims = id_token_claims(flow)

        response = finish(client, flow)

        assert response.status_code == 302
        assert response.headers["location"] == f"{APP}/records"
        set_cookies = [value.lower() for name, value in response.headers.multi_items() if name == "set-cookie"]
        session_header = next(value for value in set_cookies if value.startswith("__host-session="))
        for attribute in ("httponly", "secure", "samesite=lax", "path=/", "max-age=36000"):
            assert attribute in session_header
        stored = db_session.scalars(
            select(AuthSession).where(AuthSession.token_hash == hash_cookie(session_cookie(response)))
        ).one()
        assert stored.subject == PERSON
        assert stored.permissions == ["record.read"]
        assert stored.display_name == "Sam Editor"
        assert (stored.issuer, stored.tenant) == (ISSUER, TEST_TENANT)
        assert (stored.context().issuer, stored.context().tenant) == (ISSUER, TEST_TENANT)

        exchange = token_endpoint.requests[0]
        assert exchange["code_verifier"] == [flow.code_verifier]
        assert exchange["client_id"] == [API_CLIENT_ID]

    def test_a_browser_only_session_cookie_has_no_max_age_or_expiry(
        self, client: TestClient, token_endpoint: TokenEndpoint, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = config.configuration().settings().model_copy(update={"session_cookie_browser_only": True})
        monkeypatch.setattr(config, "_configuration", replace(config.configuration(), settings=lambda: settings))
        flow, _ = start(client)
        token_endpoint.id_token_claims = id_token_claims(flow)

        response = finish(client, flow)

        set_cookies = [value.lower() for name, value in response.headers.multi_items() if name == "set-cookie"]
        session_header = next(value for value in set_cookies if value.startswith("__host-session="))
        for attribute in ("httponly", "secure", "samesite=lax", "path=/"):
            assert attribute in session_header
        assert "max-age" not in session_header
        assert "expires" not in session_header
        assert (
            client.get(
                "/api/auth/session", headers={"Cookie": f"__Host-session={session_cookie(response)}"}
            ).status_code
            == 200
        )

    @pytest.mark.parametrize("algorithm", ["RS256", "PS256"])
    def test_with_a_certificate_the_code_exchange_sends_an_assertion_signed_as_configured(
        self, client: TestClient, token_endpoint: TokenEndpoint, monkeypatch: pytest.MonkeyPatch, algorithm: str
    ) -> None:
        from tests.test_web_sign_in import self_signed

        set_client_certificate(ClientCertificate.from_pem(*self_signed()))
        try:
            settings = (
                config.configuration().settings().model_copy(update={"auth_client_assertion_algorithm": algorithm})
            )
            monkeypatch.setattr(config, "_configuration", replace(config.configuration(), settings=lambda: settings))
            flow, _ = start(client)
            token_endpoint.id_token_claims = id_token_claims(flow)

            assert finish(client, flow).status_code == 302
        finally:
            set_client_certificate(None)

        exchange = token_endpoint.requests[0]
        assert exchange["client_assertion_type"] == [CLIENT_ASSERTION_TYPE]
        assert jwt.get_unverified_header(exchange["client_assertion"][0])["alg"] == algorithm

    def test_a_sign_in_whose_id_token_names_no_tenant_keeps_none(
        self, client: TestClient, token_endpoint: TokenEndpoint, db_session: Session
    ) -> None:
        flow, _ = start(client)
        claims = id_token_claims(flow)
        del claims["tid"]
        token_endpoint.id_token_claims = claims

        response = finish(client, flow)

        stored = db_session.scalars(
            select(AuthSession).where(AuthSession.token_hash == hash_cookie(session_cookie(response)))
        ).one()
        assert (stored.issuer, stored.tenant) == (ISSUER, None)

    def test_then_the_session_endpoint_describes_the_person(
        self, client: TestClient, token_endpoint: TokenEndpoint
    ) -> None:
        flow, _ = start(client)
        token_endpoint.id_token_claims = id_token_claims(flow)
        cookie = session_cookie(finish(client, flow))

        body = client.get("/api/auth/session", headers={"Cookie": f"__Host-session={cookie}"}).json()
        assert body["subject"] == PERSON
        assert body["display_name"] == "Sam Editor"
        assert body["actor_type"] == "internal"
        assert body["permissions"] == ["record.read"]
        assert len(body["csrf_token"]) > 20

    @pytest.mark.parametrize(
        ("description", "overrides"),
        [
            ("wrong nonce", {"nonce": "another"}),
            ("wrong audience", {"aud": "another-app"}),
            ("expired", {"exp": 1}),
            ("no subject", {"oid": None}),
        ],
    )
    def test_an_invalid_id_token_is_refused(
        self, client: TestClient, token_endpoint: TokenEndpoint, description: str, overrides: dict[str, Any]
    ) -> None:
        flow, _ = start(client)
        token_endpoint.id_token_claims = {
            key: value for key, value in id_token_claims(flow, **overrides).items() if value is not None
        }
        assert_failure_page(finish(client, flow), "/records")

    @pytest.mark.parametrize("stored", ["//evil.example/", "@evil.example/", "https://evil.example/"])
    def test_a_return_path_changed_in_the_cookie_returns_home(
        self, client: TestClient, token_endpoint: TokenEndpoint, stored: str
    ) -> None:
        flow, _ = start(client)
        token_endpoint.id_token_claims = id_token_claims(flow)

        response = finish(client, replace(flow, return_to=stored))

        assert response.status_code == 302
        assert response.headers["location"] == f"{APP}/"

    @pytest.mark.parametrize(
        ("sent", "logged"),
        [("access_denied", "access_denied"), ("x" * 65, "unrecognised"), ("<b>forged</b>", "unrecognised")],
    )
    def test_only_a_plain_provider_error_is_logged(
        self, client: TestClient, caplog: pytest.LogCaptureFixture, sent: str, logged: str
    ) -> None:
        flow, _ = start(client)
        with caplog.at_level(logging.INFO, logger="ai_app_platform.routes.auth"):
            client.get(
                "/api/auth/callback",
                params={"error": sent, "state": flow.state},
                headers={"Cookie": f"{FLOW_COOKIE}={flow.to_cookie()}"},
                follow_redirects=False,
            )
        [record] = [record for record in caplog.records if record.getMessage() == "Sign-in returned without a code"]
        assert record.provider_error == logged

    def test_a_refused_exchange_shows_the_failure_page(self, client: TestClient, token_endpoint: TokenEndpoint) -> None:
        flow, _ = start(client)
        token_endpoint.status_code = 400
        assert_failure_page(finish(client, flow), "/records")


class TestStaleSignIn:
    """A sign-in that can be started again (specs/50-auth.md#web-sign-in-the-api-as-backend-for-frontend)."""

    def test_an_expired_flow_is_started_again_for_the_same_page(
        self, client: TestClient, token_endpoint: TokenEndpoint
    ) -> None:
        flow, _ = start(client, "/records?name=example")
        expired = replace(flow, started_at=flow.started_at - FLOW_LIFETIME_SECONDS - 1)

        again = restarted_flow(finish(client, expired))

        assert token_endpoint.requests == []
        assert again.return_to == "/records?name=example"
        assert again.restarted
        assert again.state != flow.state

    def test_the_restarted_sign_in_completes(self, client: TestClient, token_endpoint: TokenEndpoint) -> None:
        flow, _ = start(client)
        again = restarted_flow(finish(client, replace(flow, started_at=0)))
        token_endpoint.id_token_claims = id_token_claims(again)

        response = finish(client, again)

        assert response.status_code == 302
        assert response.headers["location"] == f"{APP}/records"

    def test_a_state_from_another_attempt_is_started_again_before_any_exchange(
        self, client: TestClient, token_endpoint: TokenEndpoint
    ) -> None:
        flow, _ = start(client)
        assert restarted_flow(finish(client, flow, state="from-an-old-tab")).return_to == "/records"
        assert token_endpoint.requests == []

    def test_a_callback_without_the_flow_cookie_is_started_again_for_the_home_page(self, client: TestClient) -> None:
        assert restarted_flow(finish(client, None)).return_to == "/"

    def test_a_second_stale_sign_in_in_a_row_shows_the_failure_page(
        self, client: TestClient, token_endpoint: TokenEndpoint
    ) -> None:
        flow, _ = start(client, "/items")
        again = restarted_flow(finish(client, replace(flow, started_at=0)))

        assert_failure_page(finish(client, replace(again, started_at=0)), "/items")
        assert token_endpoint.requests == []

    @pytest.mark.parametrize("params", [{"error": "access_denied", "state": "s"}, {"state": "s"}, {"code": "c"}])
    def test_a_reply_without_a_code_shows_the_failure_page(
        self, client: TestClient, token_endpoint: TokenEndpoint, params: dict[str, str]
    ) -> None:
        flow, _ = start(client, "/items/new")
        response = client.get(
            "/api/auth/callback",
            params=params,
            headers={"Cookie": f"{FLOW_COOKIE}={flow.to_cookie()}"},
            follow_redirects=False,
        )
        assert_failure_page(response, "/items/new")
        assert token_endpoint.requests == []


class TestSessions:
    def test_the_session_endpoint_needs_a_session(self, client: TestClient) -> None:
        assert client.get("/api/auth/session").status_code == 401

    def test_a_bearer_token_is_not_a_session(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        assert client.get("/api/auth/session", headers=auth_headers).status_code == 401

    def test_a_session_reaches_the_api(self, client: TestClient, signed_in: Any) -> None:
        assert client.get("/api/v1/records", headers=signed_in(["record.read"])).status_code == 200

    def test_an_unknown_cookie_is_401(self, client: TestClient) -> None:
        response = client.get("/api/v1/records", headers={"Cookie": "__Host-session=unknown"})
        assert response.status_code == 401

    @pytest.mark.parametrize(
        "changes",
        [
            {"expires_at": datetime.now(UTC) - timedelta(seconds=1)},
            {"last_used_at": datetime.now(UTC) - timedelta(minutes=31)},
        ],
    )
    def test_an_ended_session_is_401(
        self, client: TestClient, signed_in: Any, db_session: Session, changes: dict[str, datetime]
    ) -> None:
        headers = signed_in(["record.read"])
        stored = db_session.scalars(select(AuthSession).order_by(AuthSession.created_at.desc())).first()
        assert stored is not None
        for name, value in changes.items():
            setattr(stored, name, value)
        db_session.flush()
        assert client.get("/api/v1/records", headers=headers).status_code == 401

    def test_withdrawn_access_ends_at_the_next_request(
        self, client: TestClient, signed_in: Any, db_session: Session
    ) -> None:
        withdrawn = signed_in(["record.read"], subject="00000000-0000-4000-8000-00000000000a")
        kept = signed_in(["record.read"], subject="00000000-0000-4000-8000-00000000000b")
        assert client.get("/api/v1/records", headers=withdrawn).status_code == 200

        assert delete_sessions_of(db_session, "00000000-0000-4000-8000-00000000000a") == 1

        assert client.get("/api/v1/records", headers=withdrawn).status_code == 401
        assert client.get("/api/v1/records", headers=kept).status_code == 200

    def test_logout_ends_the_session(self, client: TestClient, signed_in: Any) -> None:
        headers = signed_in(["record.read"])

        response = client.post("/api/auth/logout", headers=headers)

        assert response.status_code == 200
        assert response.json()["logout_url"].startswith(f"{ISSUER}/logout?")
        assert "__Host-session=" in response.headers["set-cookie"]
        assert client.get("/api/auth/session", headers=headers).status_code == 401

    def test_logout_after_the_session_ended_still_signs_out_at_the_provider(
        self, client: TestClient, signed_in: Any
    ) -> None:
        headers = signed_in(["record.read"])
        client.post("/api/auth/logout", headers=headers)

        response = client.post("/api/auth/logout", headers=headers)

        assert response.status_code == 200
        assert response.json()["logout_url"].startswith(f"{ISSUER}/logout?")
        assert "__Host-session=" in response.headers["set-cookie"]

    def test_logout_without_the_cookie_clears_nothing(self, client: TestClient) -> None:
        # As a forged request from another site arrives: the browser leaves out the SameSite=Lax cookie.
        response = client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
        assert response.status_code == 200
        assert "set-cookie" not in response.headers

    def test_logout_needs_the_csrf_token(self, client: TestClient, signed_in: Any) -> None:
        headers = signed_in(["record.read"])
        response = client.post("/api/auth/logout", headers={**headers, "X-CSRF-Token": "wrong"})
        assert response.status_code == 403
        assert client.get("/api/auth/session", headers=headers).status_code == 200


class TestCrossSiteRequestForgery:
    """State-changing requests with the session cookie need the token and a matching Origin."""

    def test_with_both_the_request_passes_the_check(self, client: TestClient, signed_in: Any) -> None:
        response = client.post("/api/v1/records", headers=signed_in(["record.write"]), json={})
        assert response.status_code not in (401, 403)

    @pytest.mark.parametrize(
        "change",
        [
            {"X-CSRF-Token": None},
            {"X-CSRF-Token": "wrong"},
            {"Origin": None},
            {"Origin": "https://evil.example"},
        ],
    )
    def test_without_either_it_is_403(self, client: TestClient, signed_in: Any, change: dict[str, Any]) -> None:
        headers = {**signed_in(["record.write"]), **change}
        headers = {name: value for name, value in headers.items() if value is not None}
        response = client.post("/api/v1/records", headers=headers, json={})
        assert response.status_code == 403
        assert response.json()["error"]["message"] == "Not permitted"

    def test_reads_need_no_token(self, client: TestClient, signed_in: Any) -> None:
        headers = {"Cookie": signed_in(["record.read"])["Cookie"]}
        assert client.get("/api/v1/records", headers=headers).status_code == 200

    def test_bearer_callers_need_no_token(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        response = client.post("/api/v1/records", headers=auth_headers, json={})
        assert response.status_code not in (401, 403)


class TestActorTypes:
    """The audit trail records the actor type the token or session proves."""

    def create_record(self, client: TestClient, headers: dict[str, str], name: str) -> str:
        response = client.post(
            "/api/v1/records",
            headers=headers,
            json={"name": name},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def actor_of(self, db_session: Session, entity_id: str) -> tuple[str, str]:
        db_session.flush()
        record = db_session.scalars(select(AuditRecord).where(AuditRecord.entity_id == entity_id)).one()
        return record.actor_type, record.actor_id

    def test_a_delegated_token_is_recorded_as_internal(self, client: TestClient, db_session: Session) -> None:
        headers = {"Authorization": f"Bearer {TEST_ISSUER(['record.write'], delegated=True, subject='person-a')}"}
        entity_id = self.create_record(client, headers, "actorTypeDelegated")
        assert self.actor_of(db_session, entity_id) == ("internal", "person-a")

    def test_a_session_is_recorded_as_internal(self, client: TestClient, signed_in: Any, db_session: Session) -> None:
        entity_id = self.create_record(client, signed_in(["record.write"], subject="person-b"), "actorTypeSession")
        assert self.actor_of(db_session, entity_id) == ("internal", "person-b")


class TestAfterAuthentication:
    """The application's hook runs for each authenticated request and may refuse it (config.py)."""

    @pytest.fixture
    def hook(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        calls: list[str] = []

        def after_authentication(request: Request, caller: AuthContext, settings: PlatformSettings) -> None:
            calls.append(caller.subject)
            if caller.subject == "refused":
                raise AccessDeniedError("refused by the application")

        monkeypatch.setattr(
            config, "_configuration", replace(config.configuration(), after_authentication=after_authentication)
        )
        return calls

    def test_it_sees_each_caller(self, client: TestClient, hook: list[str]) -> None:
        headers = {"Authorization": f"Bearer {TEST_ISSUER(['record.read'], delegated=True, subject='person-c')}"}
        assert client.get("/api/v1/records", headers=headers).status_code == 200
        assert hook == ["person-c"]

    def test_it_is_not_called_for_an_unauthenticated_request(self, client: TestClient, hook: list[str]) -> None:
        assert client.get("/api/v1/records").status_code == 401
        assert hook == []

    def test_it_can_refuse_the_request(self, client: TestClient, hook: list[str]) -> None:
        headers = {"Authorization": f"Bearer {TEST_ISSUER(['record.read'], delegated=True, subject='refused')}"}
        assert client.get("/api/v1/records", headers=headers).status_code == 403


@dataclass(frozen=True)
class Refusal:
    """One call of the on_auth_refused hook: the reason, the caller's subject, whether it ran on the
    hook's own threads, and the correlation ID its logs carry."""

    reason: RefusalReason
    subject: str | None
    on_hook_thread: bool
    correlation_id: str | None


def reasons(calls: list[Refusal]) -> list[RefusalReason]:
    return [call.reason for call in calls]


class TestRefusalReasons:
    """Each refusal carries its reason to the application's on_auth_refused hook; the caller sees no
    more than before (config.py, specs/50-auth.md)."""

    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[Refusal]:
        made: list[Refusal] = []

        def on_auth_refused(request: Request, reason: RefusalReason, caller: AuthContext | None) -> None:
            made.append(
                Refusal(
                    reason,
                    caller.subject if caller else None,
                    threading.current_thread().name.startswith("on-auth-refused"),
                    correlation_id_var.get(),
                )
            )

        monkeypatch.setattr(config, "_configuration", replace(config.configuration(), on_auth_refused=on_auth_refused))
        return made

    @pytest.mark.parametrize(
        ("headers", "reason"),
        [
            ({}, RefusalReason.NO_CREDENTIALS),
            ({"Cookie": "__Host-session=unknown"}, RefusalReason.NO_CREDENTIALS),
            ({"Authorization": "Basic abc"}, RefusalReason.MALFORMED_AUTHORIZATION),
            ({"Authorization": "Bearer not-a-token"}, RefusalReason.INVALID_TOKEN),
        ],
    )
    def test_an_unauthenticated_request(
        self, client: TestClient, calls: list[Refusal], headers: dict[str, str], reason: RefusalReason
    ) -> None:
        response = client.get("/api/v1/records", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Authentication required"
        assert reasons(calls) == [reason]

    def test_the_session_endpoint_without_a_session(self, client: TestClient, calls: list[Refusal]) -> None:
        assert client.get("/api/auth/session").status_code == 401
        assert reasons(calls) == [RefusalReason.NO_CREDENTIALS]

    def test_a_missing_permission(self, client: TestClient, calls: list[Refusal]) -> None:
        headers = {"Authorization": f"Bearer {TEST_ISSUER(['record.read'], delegated=True)}"}
        assert client.post("/api/v1/records", headers=headers, json={"name": "refused"}).status_code == 403
        assert reasons(calls) == [RefusalReason.MISSING_PERMISSION]

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"X-CSRF-Token": "wrong"}, RefusalReason.CSRF_TOKEN),
            ({"Origin": "https://evil.example"}, RefusalReason.ORIGIN),
        ],
    )
    def test_a_forged_request_is_told_from_a_missing_permission(
        self,
        client: TestClient,
        calls: list[Refusal],
        signed_in: Any,
        change: dict[str, str],
        reason: RefusalReason,
    ) -> None:
        response = client.post("/api/v1/records", headers={**signed_in(["record.write"]), **change}, json={})
        assert response.status_code == 403
        assert response.json()["error"]["message"] == "Not permitted"
        assert reasons(calls) == [reason]

    def test_the_provider_returns_an_error(
        self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal]
    ) -> None:
        flow, _ = start(client)
        response = client.get(
            "/api/auth/callback",
            params={"error": "access_denied", "state": flow.state},
            headers={"Cookie": f"{FLOW_COOKIE}={flow.to_cookie()}"},
            follow_redirects=False,
        )
        assert_failure_page(response, "/records")
        assert reasons(calls) == [RefusalReason.PROVIDER_ERROR]

    def test_a_second_stale_sign_in(
        self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal]
    ) -> None:
        flow, _ = start(client)
        again = restarted_flow(finish(client, replace(flow, started_at=0)))
        assert reasons(calls) == []
        assert_failure_page(finish(client, replace(again, started_at=0)), "/records")
        assert reasons(calls) == [RefusalReason.SIGN_IN_FLOW]

    def test_a_refused_exchange(self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal]) -> None:
        flow, _ = start(client)
        token_endpoint.status_code = 400
        assert_failure_page(finish(client, flow), "/records")
        assert reasons(calls) == [RefusalReason.CODE_EXCHANGE_REFUSED]

    def test_an_invalid_id_token(self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal]) -> None:
        flow, _ = start(client)
        token_endpoint.id_token_claims = id_token_claims(flow, nonce="another")
        assert_failure_page(finish(client, flow), "/records")
        assert reasons(calls) == [RefusalReason.INVALID_ID_TOKEN]

    @pytest.mark.parametrize("failure", ["unreachable", "not JSON", "not an object"])
    def test_an_exchange_that_fails_ends_on_the_failure_page_not_a_500(
        self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal], failure: str
    ) -> None:
        flow, _ = start(client)
        token_endpoint.failure = failure
        assert_failure_page(finish(client, flow), "/records")
        assert reasons(calls) == [RefusalReason.CODE_EXCHANGE_FAILED]

    def test_a_failing_hook_does_not_change_the_answer(
        self, client: TestClient, token_endpoint: TokenEndpoint, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def on_auth_refused(request: Request, reason: RefusalReason, caller: AuthContext | None) -> None:
            raise RuntimeError("the security log is unavailable")

        monkeypatch.setattr(config, "_configuration", replace(config.configuration(), on_auth_refused=on_auth_refused))
        assert client.get("/api/v1/records").status_code == 401
        flow, _ = start(client)
        token_endpoint.status_code = 400
        assert_failure_page(finish(client, flow), "/records")

    def test_the_applications_own_refusal_has_a_reason(self) -> None:
        assert AccessDeniedError("refused by the application").reason == RefusalReason.APPLICATION

    def test_a_401_names_no_caller(self, client: TestClient, calls: list[Refusal]) -> None:
        response = client.get("/api/v1/records")
        assert response.status_code == 401
        assert calls == [Refusal(RefusalReason.NO_CREDENTIALS, None, True, response.headers["X-Correlation-ID"])]

    def test_a_missing_permission_names_the_caller(self, client: TestClient, calls: list[Refusal]) -> None:
        headers = {"Authorization": f"Bearer {TEST_ISSUER(['record.read'], delegated=True, subject='person-e')}"}
        assert client.post("/api/v1/records", headers=headers, json={"name": "refused"}).status_code == 403
        assert [(call.reason, call.subject, call.on_hook_thread) for call in calls] == [
            (RefusalReason.MISSING_PERMISSION, "person-e", True)
        ]

    def test_a_forged_request_names_whose_session_it_used(
        self, client: TestClient, calls: list[Refusal], signed_in: Any
    ) -> None:
        headers = {**signed_in(["record.write"], subject="person-f"), "X-CSRF-Token": "wrong"}
        assert client.post("/api/v1/records", headers=headers, json={}).status_code == 403
        assert [(call.reason, call.subject) for call in calls] == [(RefusalReason.CSRF_TOKEN, "person-f")]

    def test_a_forged_sign_out_names_whose_session_it_used(
        self, client: TestClient, calls: list[Refusal], signed_in: Any
    ) -> None:
        headers = {**signed_in(["record.read"], subject="person-g"), "Origin": "https://evil.example"}
        assert client.post("/api/auth/logout", headers=headers).status_code == 403
        assert [(call.reason, call.subject) for call in calls] == [(RefusalReason.ORIGIN, "person-g")]

    def test_a_failed_sign_in_names_no_caller(
        self, client: TestClient, token_endpoint: TokenEndpoint, calls: list[Refusal]
    ) -> None:
        flow, _ = start(client)
        token_endpoint.status_code = 400
        response = finish(client, flow)
        assert_failure_page(response, "/records")
        assert calls == [Refusal(RefusalReason.CODE_EXCHANGE_REFUSED, None, True, response.headers["X-Correlation-ID"])]


class TestTheHooksThreads:
    """The hook runs on a few threads of its own, so a flood of refusals cannot take the shared ones (config.py)."""

    def test_with_no_hook_nothing_is_handed_to_its_threads(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        handed: list[object] = []

        class Recording:
            def submit(self, *args: object, **kwargs: object) -> None:
                handed.append(args)
                raise AssertionError("nothing to hand over")

        monkeypatch.setattr(config, "_hook_threads", Recording())
        monkeypatch.setattr(config, "_configuration", replace(config.configuration(), on_auth_refused=None))
        assert client.get("/api/v1/records").status_code == 401
        assert handed == []

    def test_at_most_hook_threads_calls_run_at_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        running = 0
        most = 0
        lock = threading.Lock()

        def on_auth_refused(request: Request, reason: RefusalReason, caller: AuthContext | None) -> None:
            nonlocal running, most
            with lock:
                running += 1
                most = max(most, running)
            time.sleep(0.05)
            with lock:
                running -= 1

        monkeypatch.setattr(config, "_configuration", replace(config.configuration(), on_auth_refused=on_auth_refused))
        request = Request({"type": "http", "headers": []})

        async def flood() -> None:
            await asyncio.gather(
                *(config.report_refusal(request, RefusalReason.INVALID_TOKEN, None) for _ in range(12))
            )

        asyncio.run(flood())
        assert most == config.HOOK_THREADS
