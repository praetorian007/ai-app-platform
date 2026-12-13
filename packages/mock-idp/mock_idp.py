"""Local mock OpenID Connect provider (the template's 11-local-development.md).

Stands in for the internal and external issuers on developers' machines, so the API signs people in and validates
tokens through the same code as in AWS. Never deployed. Each issuer generates a new RSA key pair at
start-up; no key is stored.

Each issuer, at /{issuer} (internal and external) and at /{issuer}/{tenant}/v2.0, serves:

- /.well-known/openid-configuration and /keys: discovery and signing keys
- /authorize: a page to choose one of the issuer's synthetic people and their roles, completing the
  authorisation code flow
- /token: the authorisation code exchange, with PKCE; any client authentication is accepted
- /logout: the end of a sign-in
- /test-token: a signed access token for the subject, permissions and token type in the request body

The discovery document gives the browser-facing address (MOCK_IDP_BROWSER_URL) for the pages a
browser opens and the container address (MOCK_IDP_ISSUER_URL) for the issuer and the endpoints the
API calls.

Every token carries the tenant, `tid` (MOCK_IDP_TENANT_ID). Under /{issuer}/{tenant}/v2.0 the tenant is
also in the issuer's identifier and every endpoint's address, as Entra ID's
`https://login.microsoftonline.com/{tenant}/v2.0` has it; under /{issuer} the identifier is that path,
as before. A flow stays on the path it started on, since each discovery document names its own.
"""

import base64
import hashlib
import html
import json
import os
import secrets
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal
from urllib.parse import urlencode, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jwt.algorithms import RSAAlgorithm
from pydantic import BaseModel, Field

ISSUER_URL = os.environ.get("MOCK_IDP_ISSUER_URL", "http://mock-idp:9000").rstrip("/")
BROWSER_URL = os.environ.get("MOCK_IDP_BROWSER_URL", "http://localhost:9000").rstrip("/")
# The audience of test tokens when the request names none: the API's client ID.
DEFAULT_AUDIENCE = os.environ.get("MOCK_IDP_DEFAULT_AUDIENCE", "local-internal-app")
# The tenant every token names in `tid`, and the tenant path's middle segment. A made-up tenant ID.
DEFAULT_TENANT_ID = "00000000-0000-4000-8000-00000000a11c"
TOKEN_LIFETIME_SECONDS = 3600
CODE_LIFETIME_SECONDS = 120
DELEGATED_SCOPE = "access_as_user"

IssuerName = Literal["internal", "external"]


ISSUER_NAMES: tuple[IssuerName, ...] = ("internal", "external")
SYSTEM_PREFIX = "system."


@dataclass(frozen=True)
class Role:
    """A named set of permissions for people who do the same job: the stand-in for an Entra ID group."""

    name: str
    issuer: str
    permissions: tuple[str, ...]


@dataclass(frozen=True)
class Person:
    """A synthetic person offered on one issuer's sign-in page. Never a real person."""

    oid: str
    name: str
    issuer: str
    roles: tuple[str, ...]
    # Permissions given to the person directly, for a case that is not a job role.
    permissions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Configuration:
    """The application's permissions, roles and synthetic people, from the file the application supplies."""

    internal_permissions: tuple[str, ...]
    external_permissions: tuple[str, ...]
    system_permissions: tuple[str, ...]
    roles: tuple[Role, ...]
    people: tuple[Person, ...]

    @property
    def permissions(self) -> tuple[str, ...]:
        return self.internal_permissions + self.external_permissions + self.system_permissions

    def issuer_permissions(self, issuer: str) -> tuple[str, ...]:
        """The permissions people signing in through `issuer` can hold."""
        return self.internal_permissions if issuer == "internal" else self.external_permissions

    def roles_for(self, issuer: str) -> tuple[Role, ...]:
        return tuple(role for role in self.roles if role.issuer == issuer)

    def people_for(self, issuer: str) -> tuple[Person, ...]:
        return tuple(person for person in self.people if person.issuer == issuer)

    def permissions_of(self, role_names: Iterable[str], direct: Iterable[str] = ()) -> tuple[str, ...]:
        """Every permission of the roles named, then the direct ones, each once: what Entra ID puts in the
        roles claim of a member of those groups."""
        named = set(role_names)
        held = [permission for role in self.roles if role.name in named for permission in role.permissions]
        return tuple(dict.fromkeys([*held, *direct]))


class ConfigurationError(Exception):
    """The application's configuration file is missing or does not hold valid permissions, roles and people."""


def _strings(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise TypeError(f"expected a list, not {value!r}")
    return tuple(str(item) for item in value)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]


def load_configuration(path: str | None) -> Configuration:
    """Read the application's permissions, roles and synthetic people (the template's 11-local-development.md).

    The provider holds no application's permissions, roles or people itself, so one image serves every
    application; it refuses to start without the file, or with one that does not make sense.
    """
    if not path:
        raise ConfigurationError("Set MOCK_IDP_CONFIG to the application's permissions and people file")
    try:
        with open(path, encoding="utf-8") as file:
            raw = json.load(file)
    except FileNotFoundError as error:
        raise ConfigurationError(f"No permissions and people file at {path}") from error
    except json.JSONDecodeError as error:
        raise ConfigurationError(f"{path} is not valid JSON: {error}") from error
    try:
        internal = _strings(raw["internal_permissions"])
        external = _strings(raw["external_permissions"])
        system = _strings(raw["system_permissions"])
        roles = tuple(
            Role(str(role["name"]), str(role["issuer"]), _strings(role["permissions"])) for role in raw["roles"]
        )
        people = tuple(
            Person(
                str(person["oid"]),
                str(person["name"]),
                str(person["issuer"]),
                _strings(person.get("roles", [])),
                _strings(person.get("permissions", [])),
            )
            for person in raw["people"]
        )
    except (KeyError, TypeError, AttributeError) as error:
        raise ConfigurationError(
            f"{path} must hold internal_permissions, external_permissions, system_permissions, roles and people, "
            f"each role with a name, issuer and permissions and each person with an oid, name and issuer: {error}"
        ) from error
    configuration = Configuration(internal, external, system, roles, people)
    _check(configuration, path)
    return configuration


def _check(configuration: Configuration, path: str) -> None:
    """Refuse what Entra ID would not allow: a permission, role or person in the wrong place."""
    misplaced = [p for p in configuration.system_permissions if not p.startswith(SYSTEM_PREFIX)] + [
        p
        for p in configuration.internal_permissions + configuration.external_permissions
        if p.startswith(SYSTEM_PREFIX)
    ]
    if misplaced:
        raise ConfigurationError(
            f"{path}: system permissions, and only they, start with {SYSTEM_PREFIX!r}: {sorted(misplaced)}"
        )
    if len({role.name for role in configuration.roles}) != len(configuration.roles):
        raise ConfigurationError(f"{path} names a role twice")
    for role in configuration.roles:
        if role.issuer not in ISSUER_NAMES:
            raise ConfigurationError(f"{path}: role {role.name}'s issuer must be internal or external")
        unknown = set(role.permissions) - set(configuration.issuer_permissions(role.issuer))
        if unknown:
            raise ConfigurationError(
                f"{path}: role {role.name}'s permissions {sorted(unknown)} are not {role.issuer} permissions"
            )
    if not configuration.people:
        raise ConfigurationError(f"{path} names no people")
    if len({person.oid for person in configuration.people}) != len(configuration.people):
        raise ConfigurationError(f"{path} names a person's oid twice")
    for person in configuration.people:
        if person.issuer not in ISSUER_NAMES:
            raise ConfigurationError(f"{path}: {person.name}'s issuer must be internal or external")
        unknown_roles = set(person.roles) - {role.name for role in configuration.roles_for(person.issuer)}
        if unknown_roles:
            raise ConfigurationError(
                f"{path}: {person.name}'s roles {sorted(unknown_roles)} are not {person.issuer} roles"
            )
        unknown = set(person.permissions) - set(configuration.issuer_permissions(person.issuer))
        if unknown:
            raise ConfigurationError(
                f"{path}: {person.name}'s permissions {sorted(unknown)} are not {person.issuer} permissions"
            )


CONFIGURATION = load_configuration(os.environ.get("MOCK_IDP_CONFIG"))


def tenant_id(value: str | None) -> str:
    """The tenant ID setting, a GUID as Entra ID's are, in lower case."""
    try:
        return str(uuid.UUID(value or DEFAULT_TENANT_ID))
    except ValueError:
        raise ConfigurationError(f"MOCK_IDP_TENANT_ID must be a GUID, not {value!r}") from None


TENANT_ID = tenant_id(os.environ.get("MOCK_IDP_TENANT_ID"))


@dataclass
class PendingCode:
    client_id: str
    redirect_uri: str
    nonce: str | None
    code_challenge: str
    person: Person
    permissions: tuple[str, ...]
    expires_at: float


@dataclass
class Issuer:
    name: str
    key: rsa.RSAPrivateKey = field(
        default_factory=lambda: rsa.generate_private_key(public_exponent=65537, key_size=3072)
    )
    kid: str = field(default_factory=lambda: uuid.uuid4().hex)
    codes: dict[str, PendingCode] = field(default_factory=dict[str, PendingCode])

    @property
    def issuer(self) -> str:
        """The issuer's identifier under /{issuer}."""
        return f"{ISSUER_URL}/{self.name}"

    @property
    def tenant_issuer(self) -> str:
        """The issuer's identifier under /{issuer}/{tenant}/v2.0, as Entra ID's has the tenant."""
        return f"{ISSUER_URL}/{self.name}/{TENANT_ID}/v2.0"

    def sign(self, claims: dict[str, Any]) -> str:
        # The claims are made-up test identities, for local use only.
        # nosemgrep: python.jwt.security.audit.jwt-exposed-data.jwt-python-exposed-data
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": self.kid})

    def jwk(self) -> dict[str, Any]:
        public_jwk: dict[str, Any] = RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {**public_jwk, "kid": self.kid, "use": "sig", "alg": "RS256"}


ISSUERS: dict[str, Issuer] = {name: Issuer(name) for name in ISSUER_NAMES}

app = FastAPI(title="Mock identity provider", docs_url=None, redoc_url=None, openapi_url=None)
# Each issuer's endpoints, served under both of its paths (the end of this file).
issuer_routes = APIRouter()


def issuer_named(name: str) -> Issuer:
    found = ISSUERS.get(name)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown issuer")
    return found


def issuer_path(request: Request, issuer_name: str) -> str:
    """The path the request reached the issuer by: /{issuer}/{tenant}/v2.0 or /{issuer}."""
    tenant_path = f"/{issuer_name}/{TENANT_ID}/v2.0"
    return tenant_path if request.url.path.startswith(f"{tenant_path}/") else f"/{issuer_name}"


def token_claims(
    iss: str, *, subject: str, audience: str, permissions: tuple[str, ...], client_id: str, name: str | None
) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": iss,
        "aud": audience,
        "sub": subject,
        "oid": subject,
        "tid": TENANT_ID,
        "azp": client_id,
        "iat": now,
        "nbf": now,
        "exp": now + TOKEN_LIFETIME_SECONDS,
        "ver": "2.0",
    }
    if permissions:
        claims["roles"] = list(permissions)
    if name:
        claims["name"] = name
    return claims


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@issuer_routes.get("/.well-known/openid-configuration")
def discovery(issuer_name: IssuerName, request: Request) -> dict[str, Any]:
    issuer_named(issuer_name)
    path = issuer_path(request, issuer_name)
    return {
        "issuer": f"{ISSUER_URL}{path}",
        "authorization_endpoint": f"{BROWSER_URL}{path}/authorize",
        "token_endpoint": f"{ISSUER_URL}{path}/token",
        "jwks_uri": f"{ISSUER_URL}{path}/keys",
        "end_session_endpoint": f"{BROWSER_URL}{path}/logout",
        "response_types_supported": ["code"],
        "subject_types_supported": ["pairwise"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["private_key_jwt", "client_secret_post", "none"],
        "scopes_supported": ["openid", "profile"],
    }


@issuer_routes.get("/keys")
def keys(issuer_name: IssuerName) -> dict[str, Any]:
    return {"keys": [issuer_named(issuer_name).jwk()]}


def check_redirect_uri(redirect_uri: str) -> None:
    parsed = urlparse(redirect_uri)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="redirect_uri must be an absolute http or https address")


@issuer_routes.get("/authorize", response_class=HTMLResponse)
def authorize_page(
    issuer_name: IssuerName,
    request: Request,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    response_type: Literal["code"] = "code",
    code_challenge_method: Literal["S256"] = "S256",
    nonce: str | None = None,
    scope: str = "openid",
) -> str:
    """The sign-in page: choose one of this issuer's synthetic people, and the roles they hold for this sign-in."""
    issuer_named(issuer_name)
    check_redirect_uri(redirect_uri)
    hidden = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": code_challenge,
        "nonce": nonce or "",
    }
    hidden_inputs = "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(value)}">' for name, value in hidden.items()
    )
    people = (
        "".join(
            f'<label><input type="radio" name="oid" value="{person.oid}"{" checked" if index == 0 else ""}> '
            f"{html.escape(person.name)} ({html.escape(_held(person))})</label><br>"
            for index, person in enumerate(CONFIGURATION.people_for(issuer_name))
        )
        or f"<p>The file names no {html.escape(issuer_name)} people.</p>"
    )
    roles = "".join(
        f'<label><input type="checkbox" name="roles" value="{html.escape(role.name)}"> '
        f"{html.escape(role.name)}: {html.escape(', '.join(role.permissions))}</label><br>"
        for role in CONFIGURATION.roles_for(issuer_name)
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Mock sign-in ({html.escape(issuer_name)})</title></head>
<body style="font-family: sans-serif; max-width: 36rem; margin: 2rem auto">
<h1>Mock sign-in</h1>
<p>Local development only. Choose a synthetic person. Tick roles to replace their own roles for this sign-in.</p>
<form method="post" action="{BROWSER_URL}{issuer_path(request, issuer_name)}/authorize">
{hidden_inputs}
<fieldset><legend>Person</legend>{people}</fieldset>
<fieldset><legend>Roles for this sign-in</legend>{roles}</fieldset>
<p><button type="submit">Sign in</button></p>
</form></body></html>"""


@issuer_routes.post("/authorize")
def authorize_complete(
    issuer_name: IssuerName,
    client_id: Annotated[str, Form()],
    redirect_uri: Annotated[str, Form()],
    state: Annotated[str, Form()],
    code_challenge: Annotated[str, Form()],
    oid: Annotated[str, Form()],
    nonce: Annotated[str, Form()] = "",
    roles: Annotated[list[str] | None, Form()] = None,
) -> RedirectResponse:
    """Issue an authorisation code for the chosen person and send the browser back to the client."""
    issuer = issuer_named(issuer_name)
    check_redirect_uri(redirect_uri)
    person = next((candidate for candidate in CONFIGURATION.people_for(issuer_name) if candidate.oid == oid), None)
    if person is None:
        raise HTTPException(status_code=400, detail="Unknown person")
    issuer_roles = {role.name for role in CONFIGURATION.roles_for(issuer_name)}
    ticked = [name for name in (roles or []) if name in issuer_roles]
    chosen_permissions = (
        CONFIGURATION.permissions_of(ticked)
        if ticked
        else CONFIGURATION.permissions_of(person.roles, person.permissions)
    )
    code = secrets.token_urlsafe(32)
    issuer.codes[code] = PendingCode(
        client_id=client_id,
        redirect_uri=redirect_uri,
        nonce=nonce or None,
        code_challenge=code_challenge,
        person=person,
        permissions=chosen_permissions,
        expires_at=time.time() + CODE_LIFETIME_SECONDS,
    )
    separator = "&" if urlparse(redirect_uri).query else "?"
    return RedirectResponse(f"{redirect_uri}{separator}{urlencode({'code': code, 'state': state})}", status_code=303)


def _held(person: Person) -> str:
    """What the sign-in page shows a person holds: their roles, and any permissions given directly."""
    held = [f"role {name}" for name in person.roles] + list(person.permissions)
    return ", ".join(held) or "no roles"


def s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


@issuer_routes.post("/token")
def token(
    issuer_name: IssuerName,
    request: Request,
    grant_type: Annotated[str, Form()],
    code: Annotated[str, Form()],
    redirect_uri: Annotated[str, Form()],
    code_verifier: Annotated[str, Form()],
    client_id: Annotated[str | None, Form()] = None,
    client_assertion: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    """Exchange an authorisation code. Client authentication is accepted in any form."""
    issuer = issuer_named(issuer_name)
    if grant_type != "authorization_code":
        raise HTTPException(status_code=400, detail="unsupported_grant_type")
    pending = issuer.codes.pop(code, None)
    if pending is None or pending.expires_at < time.time():
        raise HTTPException(status_code=400, detail="invalid_grant")
    if client_id is None and client_assertion is not None:
        # The stand-in accepts any client authentication by design; it only needs the client ID.
        # nosemgrep: python.jwt.security.unverified-jwt-decode.unverified-jwt-decode
        client_id = jwt.decode(client_assertion, options={"verify_signature": False}).get("iss")
    if client_id != pending.client_id or redirect_uri != pending.redirect_uri:
        raise HTTPException(status_code=400, detail="invalid_grant")
    if s256(code_verifier) != pending.code_challenge:
        raise HTTPException(status_code=400, detail="invalid_grant")

    person = pending.person
    id_claims = token_claims(
        f"{ISSUER_URL}{issuer_path(request, issuer_name)}",
        subject=person.oid,
        audience=pending.client_id,
        permissions=pending.permissions,
        client_id=pending.client_id,
        name=person.name,
    )
    if pending.nonce:
        id_claims["nonce"] = pending.nonce
    access_claims = {**id_claims, "scp": DELEGATED_SCOPE}
    access_claims.pop("nonce", None)
    return {
        "token_type": "Bearer",
        "expires_in": TOKEN_LIFETIME_SECONDS,
        "id_token": issuer.sign(id_claims),
        "access_token": issuer.sign(access_claims),
    }


@issuer_routes.get("/logout", response_class=HTMLResponse)
def logout(issuer_name: IssuerName, post_logout_redirect_uri: str | None = None) -> Any:
    issuer_named(issuer_name)
    if post_logout_redirect_uri:
        check_redirect_uri(post_logout_redirect_uri)
        return RedirectResponse(post_logout_redirect_uri, status_code=303)
    return "<!doctype html><title>Signed out</title><p>Signed out of the mock identity provider.</p>"


class TestTokenRequest(BaseModel):
    subject: str = Field(..., min_length=1, description="The sub and oid claims")
    permissions: list[str] = Field(default_factory=list[str])
    delegated: bool = Field(False, description="A delegated token has the scp claim; an app-only token does not")
    client_id: str = Field("local-test-client", description="The calling client's ID, as the azp claim")
    audience: str = Field(DEFAULT_AUDIENCE, description="The API's client ID")
    name: str | None = None


@issuer_routes.post("/test-token")
def test_token(issuer_name: IssuerName, request: TestTokenRequest, http_request: Request) -> dict[str, Any]:
    """A signed access token for calling the API, as a source system or a signed-in person would."""
    issuer = issuer_named(issuer_name)
    # A person's token carries this issuer's permissions, and a system's carries system permissions.
    allowed = CONFIGURATION.issuer_permissions(issuer_name) + CONFIGURATION.system_permissions
    unknown = sorted(set(request.permissions) - set(allowed))
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown permissions: {', '.join(unknown)}")
    claims = token_claims(
        f"{ISSUER_URL}{issuer_path(http_request, issuer_name)}",
        subject=request.subject,
        audience=request.audience,
        permissions=tuple(request.permissions),
        client_id=request.client_id,
        name=request.name,
    )
    if request.delegated:
        claims["scp"] = DELEGATED_SCOPE
    return {"access_token": issuer.sign(claims), "token_type": "Bearer", "expires_in": TOKEN_LIFETIME_SECONDS}


# The tenant path is mounted first: /{issuer}/{tenant}/v2.0/... has more segments than /{issuer}/..., so
# neither can take the other's requests, and only the configured tenant's path answers.
app.include_router(issuer_routes, prefix=f"/{{issuer_name}}/{TENANT_ID}/v2.0")
app.include_router(issuer_routes, prefix="/{issuer_name}")
