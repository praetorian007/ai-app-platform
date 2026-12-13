"""Tests for the local mock identity provider."""

import base64
import hashlib
import json
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi.testclient import TestClient

import mock_idp

CLIENT_ID = "local-internal-app"
REDIRECT_URI = "http://localhost:5173/api/auth/callback"


@pytest.fixture
def client() -> TestClient:
    return TestClient(mock_idp.app)


def verify(client: TestClient, token: str, audience: str = CLIENT_ID, issuer: str = "internal") -> dict[str, Any]:
    key_set = jwt.PyJWKSet.from_dict(client.get(f"/{issuer}/keys").json())
    kid = jwt.get_unverified_header(token)["kid"]
    key = next(k for k in key_set.keys if k.key_id == kid)
    return jwt.decode(token, key.key, algorithms=["RS256"], audience=audience, issuer=mock_idp.ISSUERS[issuer].issuer)


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def sign_in(
    client: TestClient, challenge: str, *, roles: list[str] | None = None, person: int = 0, issuer: str = "internal"
) -> str:
    """Complete the sign-in page and return the authorisation code."""
    response = client.post(
        f"/{issuer}/authorize",
        data={
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "state": "state-1",
            "code_challenge": challenge,
            "nonce": "nonce-1",
            "oid": mock_idp.CONFIGURATION.people[person].oid,
            **({"roles": roles} if roles else {}),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT_URI
    query = parse_qs(location.query)
    assert query["state"] == ["state-1"]
    return query["code"][0]


def exchange(client: TestClient, code: str, verifier: str, **overrides: str) -> Any:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
        "client_id": CLIENT_ID,
        **overrides,
    }
    return client.post("/internal/token", data=data)


def test_discovery_gives_browser_and_container_addresses(client: TestClient) -> None:
    document = client.get("/internal/.well-known/openid-configuration").json()
    assert document["issuer"] == f"{mock_idp.ISSUER_URL}/internal"
    assert document["authorization_endpoint"].startswith(mock_idp.BROWSER_URL)
    assert document["end_session_endpoint"].startswith(mock_idp.BROWSER_URL)
    assert document["token_endpoint"].startswith(mock_idp.ISSUER_URL)
    assert document["jwks_uri"].startswith(mock_idp.ISSUER_URL)


def test_each_issuer_has_its_own_keys(client: TestClient) -> None:
    internal = client.get("/internal/keys").json()["keys"][0]["kid"]
    external = client.get("/external/keys").json()["keys"][0]["kid"]
    assert internal != external


def test_unknown_issuers_are_refused(client: TestClient) -> None:
    assert client.get("/other/.well-known/openid-configuration").status_code == 422


def test_the_sign_in_page_escapes_what_it_echoes(client: TestClient) -> None:
    page = client.get(
        "/internal/authorize",
        params={"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "state": '"><script>', "code_challenge": "c"},
    ).text
    assert "<script>" not in page
    assert "Olive Officer" in page


def test_the_code_flow_issues_signed_id_and_access_tokens(client: TestClient) -> None:
    verifier, challenge = pkce()
    tokens = exchange(client, sign_in(client, challenge), verifier).json()

    id_token = verify(client, tokens["id_token"])
    assert id_token["oid"] == mock_idp.CONFIGURATION.people[0].oid
    assert id_token["name"] == "Olive Officer"
    assert id_token["roles"] == ["example.read", "example.write"]
    assert id_token["nonce"] == "nonce-1"
    access_token = verify(client, tokens["access_token"])
    assert access_token["scp"] == "access_as_user"
    assert "nonce" not in access_token


def test_ticked_roles_replace_the_persons_roles(client: TestClient) -> None:
    verifier, challenge = pkce()
    tokens = exchange(client, sign_in(client, challenge, roles=["Example administrator"]), verifier).json()
    assert verify(client, tokens["id_token"])["roles"] == ["example.read", "example.write", "example.delete"]


def test_a_ticked_role_of_the_other_issuer_is_ignored(client: TestClient) -> None:
    verifier, challenge = pkce()
    tokens = exchange(client, sign_in(client, challenge, roles=["Account holder"]), verifier).json()
    assert verify(client, tokens["id_token"])["roles"] == ["example.read", "example.write"]


def test_an_external_person_signs_in_through_the_external_issuer_with_its_roles(client: TestClient) -> None:
    verifier, challenge = pkce()
    code = sign_in(client, challenge, person=3, issuer="external")
    response = client.post(
        "/external/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
            "client_id": CLIENT_ID,
        },
    )
    claims = verify(client, response.json()["id_token"], issuer="external")
    assert claims["name"] == "Casey Customer"
    assert claims["roles"] == ["account.view"]


@pytest.mark.parametrize(("person", "issuer"), [(0, "external"), (3, "internal")])
def test_a_person_cannot_sign_in_through_the_other_issuer(client: TestClient, person: int, issuer: str) -> None:
    response = client.post(
        f"/{issuer}/authorize",
        data={
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "state": "s",
            "code_challenge": "c",
            "oid": mock_idp.CONFIGURATION.people[person].oid,
        },
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_a_person_without_roles_gets_no_roles_claim(client: TestClient) -> None:
    verifier, challenge = pkce()
    tokens = exchange(client, sign_in(client, challenge, person=2), verifier).json()
    assert "roles" not in verify(client, tokens["id_token"])


def test_a_wrong_code_verifier_is_refused(client: TestClient) -> None:
    _, challenge = pkce()
    response = exchange(client, sign_in(client, challenge), "wrong-verifier")
    assert response.status_code == 400


def test_a_code_is_used_once(client: TestClient) -> None:
    verifier, challenge = pkce()
    code = sign_in(client, challenge)
    assert exchange(client, code, verifier).status_code == 200
    assert exchange(client, code, verifier).status_code == 400


def test_the_redirect_uri_must_match(client: TestClient) -> None:
    verifier, challenge = pkce()
    response = exchange(client, sign_in(client, challenge), verifier, redirect_uri="http://localhost:5173/other")
    assert response.status_code == 400


def test_a_client_assertion_identifies_the_client(client: TestClient) -> None:
    verifier, challenge = pkce()
    assertion = jwt.encode({"iss": CLIENT_ID, "sub": CLIENT_ID}, "any-key-is-accepted", algorithm="HS256")
    data = {
        "grant_type": "authorization_code",
        "code": sign_in(client, challenge),
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
        "client_assertion": assertion,
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
    }
    assert client.post("/internal/token", data=data).status_code == 200


def test_app_only_test_tokens_carry_permissions_and_no_scope(client: TestClient) -> None:
    response = client.post(
        "/internal/test-token",
        json={"subject": "billing-app", "permissions": ["system.example.read"], "client_id": "billing"},
    )
    claims = verify(client, response.json()["access_token"])
    assert claims["roles"] == ["system.example.read"]
    assert claims["azp"] == "billing"
    assert claims["oid"] == "billing-app"
    assert "scp" not in claims


def test_delegated_test_tokens_carry_the_scope(client: TestClient) -> None:
    response = client.post(
        "/internal/test-token", json={"subject": "person-1", "permissions": ["example.read"], "delegated": True}
    )
    assert verify(client, response.json()["access_token"])["scp"] == "access_as_user"


def test_logout_returns_to_the_given_address(client: TestClient) -> None:
    response = client.get(
        "/internal/logout", params={"post_logout_redirect_uri": "http://localhost:5173/"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:5173/"


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "healthy"}


def test_no_real_person_is_offered() -> None:
    assert all(
        re.fullmatch(r"00000000-0000-4000-8000-0000000000\d\d", person.oid) for person in mock_idp.CONFIGURATION.people
    )


# --- The application's permissions and people file --------------------------------------------------


def write(tmp_path: Path, content: object) -> str:
    path = tmp_path / "mock-idp.json"
    path.write_text(json.dumps(content))
    return str(path)


VALID: dict[str, Any] = {
    "internal_permissions": ["reviewer.read", "reviewer.write", "reviewer.delete"],
    "external_permissions": ["account.view"],
    "system_permissions": ["system.feed.read"],
    "roles": [
        {"name": "Reviewer", "issuer": "internal", "permissions": ["reviewer.read", "reviewer.write"]},
        {"name": "Remover", "issuer": "internal", "permissions": ["reviewer.read", "reviewer.delete"]},
        {"name": "Holder", "issuer": "external", "permissions": ["account.view"]},
    ],
    "people": [
        {
            "oid": "00000000-0000-4000-8000-000000000009",
            "name": "Pat Example",
            "issuer": "internal",
            "roles": ["Reviewer"],
        }
    ],
}


def person(**fields: Any) -> dict[str, Any]:
    return {"oid": "00000000-0000-4000-8000-000000000009", "name": "Pat", "issuer": "internal", **fields}


def role(**fields: Any) -> dict[str, Any]:
    return {"name": "Odd", "issuer": "internal", "permissions": [], **fields}


def test_the_provider_refuses_to_start_without_the_file(tmp_path: Path) -> None:
    with pytest.raises(mock_idp.ConfigurationError, match="Set MOCK_IDP_CONFIG"):
        mock_idp.load_configuration(None)
    with pytest.raises(mock_idp.ConfigurationError, match="No permissions and people file"):
        mock_idp.load_configuration(str(tmp_path / "missing.json"))


def test_any_applications_permissions_roles_and_people_are_read(tmp_path: Path) -> None:
    configuration = mock_idp.load_configuration(write(tmp_path, VALID))

    assert configuration.issuer_permissions("internal") == ("reviewer.read", "reviewer.write", "reviewer.delete")
    assert configuration.issuer_permissions("external") == ("account.view",)
    assert [role.name for role in configuration.roles_for("internal")] == ["Reviewer", "Remover"]
    assert configuration.people[0].roles == ("Reviewer",)


def test_a_person_holds_every_permission_of_each_role_and_their_own_once(tmp_path: Path) -> None:
    configuration = mock_idp.load_configuration(write(tmp_path, VALID))

    assert configuration.permissions_of(["Reviewer", "Remover"], ["reviewer.write"]) == (
        "reviewer.read",
        "reviewer.write",
        "reviewer.delete",
    )
    assert configuration.permissions_of([]) == ()


def test_many_people_can_hold_the_same_role(tmp_path: Path) -> None:
    second = {
        "oid": "00000000-0000-4000-8000-000000000010",
        "name": "Sam Example",
        "issuer": "internal",
        "roles": ["Reviewer"],
    }
    configuration = mock_idp.load_configuration(write(tmp_path, {**VALID, "people": [*VALID["people"], second]}))

    assert [person.roles for person in configuration.people] == [("Reviewer",), ("Reviewer",)]


def test_a_person_given_only_direct_permissions_is_read(tmp_path: Path) -> None:
    configuration = mock_idp.load_configuration(
        write(tmp_path, {**VALID, "people": [person(permissions=["reviewer.read"])]})
    )
    assert configuration.people[0].roles == ()
    assert configuration.people[0].permissions == ("reviewer.read",)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"people": []}, "names no people"),
        ({"internal_permissions": None}, "must hold internal_permissions"),
        ({"roles": [{"name": "Odd", "permissions": []}]}, "must hold"),
        ({"people": [{"oid": "00000000-0000-4000-8000-000000000009", "name": "Pat"}]}, "must hold"),
        ({"people": [VALID["people"][0], VALID["people"][0]]}, "oid twice"),
        ({"roles": [*VALID["roles"], VALID["roles"][0]]}, "names a role twice"),
        ({"system_permissions": ["feed.read"]}, "start with 'system.'"),
        ({"internal_permissions": ["system.reviewer.read"]}, "start with 'system.'"),
        ({"roles": [role(issuer="partner")]}, "issuer must be internal or external"),
        ({"roles": [role(permissions=["account.view"])]}, "are not internal permissions"),
        ({"roles": [role(permissions=["system.feed.read"])]}, "are not internal permissions"),
        ({"people": [person(issuer="partner")]}, "issuer must be internal or external"),
        ({"people": [person(roles=["Missing"])]}, "are not internal roles"),
        ({"people": [person(roles=["Holder"])]}, "are not internal roles"),
        ({"people": [person(permissions=["account.view"])]}, "are not internal permissions"),
    ],
)
def test_a_file_that_does_not_make_sense_is_refused(tmp_path: Path, change: dict[str, Any], message: str) -> None:
    with pytest.raises(mock_idp.ConfigurationError, match=re.escape(message)):
        mock_idp.load_configuration(write(tmp_path, {**VALID, **change}))


def sign_in_page(client: TestClient, issuer: str) -> str:
    return client.get(
        f"/{issuer}/authorize",
        params={"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "state": "s", "code_challenge": "c"},
    ).text


def test_each_sign_in_page_offers_only_its_issuers_people_and_roles(client: TestClient) -> None:
    internal = sign_in_page(client, "internal")
    external = sign_in_page(client, "external")

    assert re.findall(r'name="roles" value="([^"]+)"', internal) == ["Example officer", "Example administrator"]
    assert re.findall(r'name="roles" value="([^"]+)"', external) == ["Account holder"]
    assert "Olive Officer (role Example officer)" in internal
    assert "Casey Customer" in external
    assert "Casey Customer" not in internal
    assert "Olive Officer" not in external


def test_a_test_token_with_an_unknown_permission_is_refused(client: TestClient) -> None:
    response = client.post(
        "/internal/test-token", json={"subject": "s", "permissions": ["system.example.read", "root"]}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown permissions: root"


def test_a_test_token_refuses_the_other_issuers_permission(client: TestClient) -> None:
    response = client.post("/external/test-token", json={"subject": "s", "permissions": ["example.read"]})

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown permissions: example.read"


TENANT_PATH = f"/internal/{mock_idp.TENANT_ID}/v2.0"


def test_every_token_carries_the_tenant(client: TestClient) -> None:
    verifier, challenge = pkce()
    tokens = exchange(client, sign_in(client, challenge), verifier).json()
    test_token = client.post("/internal/test-token", json={"subject": "billing-app", "permissions": []}).json()

    assert verify(client, tokens["id_token"])["tid"] == mock_idp.TENANT_ID
    assert verify(client, tokens["access_token"])["tid"] == mock_idp.TENANT_ID
    assert verify(client, test_token["access_token"])["tid"] == mock_idp.TENANT_ID


def test_the_tenant_path_names_the_tenant_in_the_issuer_and_every_address(client: TestClient) -> None:
    document = client.get(f"{TENANT_PATH}/.well-known/openid-configuration").json()

    assert document["issuer"] == f"{mock_idp.ISSUER_URL}{TENANT_PATH}" == mock_idp.ISSUERS["internal"].tenant_issuer
    assert document["authorization_endpoint"] == f"{mock_idp.BROWSER_URL}{TENANT_PATH}/authorize"
    assert document["end_session_endpoint"] == f"{mock_idp.BROWSER_URL}{TENANT_PATH}/logout"
    assert document["token_endpoint"] == f"{mock_idp.ISSUER_URL}{TENANT_PATH}/token"
    assert document["jwks_uri"] == f"{mock_idp.ISSUER_URL}{TENANT_PATH}/keys"
    assert client.get(f"{TENANT_PATH}/keys").json() == client.get("/internal/keys").json()


def test_a_sign_in_through_the_tenant_path_is_issued_by_it(client: TestClient) -> None:
    page = client.get(
        f"{TENANT_PATH}/authorize",
        params={"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "state": "s", "code_challenge": "c"},
    ).text
    assert f'action="{mock_idp.BROWSER_URL}{TENANT_PATH}/authorize"' in page

    verifier, challenge = pkce()
    code = sign_in(client, challenge)
    tokens = client.post(
        f"{TENANT_PATH}/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
            "client_id": CLIENT_ID,
        },
    ).json()
    key_set = jwt.PyJWKSet.from_dict(client.get(f"{TENANT_PATH}/keys").json())
    for token in (tokens["id_token"], tokens["access_token"]):
        claims = jwt.decode(
            token,
            key_set.keys[0].key,
            algorithms=["RS256"],
            audience=CLIENT_ID,
            issuer=mock_idp.ISSUERS["internal"].tenant_issuer,
        )
        assert claims["tid"] == mock_idp.TENANT_ID


def test_a_test_token_from_the_tenant_path_is_issued_by_it(client: TestClient) -> None:
    response = client.post(f"{TENANT_PATH}/test-token", json={"subject": "person-1", "delegated": True})
    claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
    assert claims["iss"] == mock_idp.ISSUERS["internal"].tenant_issuer


def test_the_old_path_keeps_its_issuer(client: TestClient) -> None:
    response = client.post("/internal/test-token", json={"subject": "person-1"})
    claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
    assert claims["iss"] == f"{mock_idp.ISSUER_URL}/internal"


def test_another_tenants_path_is_not_served(client: TestClient) -> None:
    other = "/internal/00000000-0000-4000-8000-000000000bad/v2.0/.well-known/openid-configuration"
    assert client.get(other).status_code == 404


def test_the_tenant_is_settable_and_must_be_a_guid() -> None:
    assert mock_idp.tenant_id(None) == mock_idp.DEFAULT_TENANT_ID
    assert mock_idp.tenant_id("0A1B2C3D-0000-4000-8000-000000000001") == "0a1b2c3d-0000-4000-8000-000000000001"
    with pytest.raises(mock_idp.ConfigurationError, match="GUID"):
        mock_idp.tenant_id("contoso/../x")
