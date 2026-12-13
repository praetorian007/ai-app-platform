"""Who is calling: the authentication context and actor types (specs/20-api-scaffold.md#actor-types)."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class ActorType(StrEnum):
    """What kind of actor acted, for audit records and logs."""

    INTERNAL = "internal"  # A person signed in through the internal provider
    SYSTEM = "system"  # Another system using an app-only token
    JOB = "job"  # A scheduled task of this application, with the job name as the subject


class RefusalReason(StrEnum):
    """Why authentication, or the permission or forgery check, refused a request. Never shown to the
    caller; given to the application's `on_auth_refused` hook (config.py) and on the exception."""

    # Authentication (401)
    NO_CREDENTIALS = "no_credentials"  # No bearer token and no live session
    MALFORMED_AUTHORIZATION = "malformed_authorization"  # An Authorization header that is not `Bearer <token>`
    INVALID_TOKEN = "invalid_token"  # A bearer token that fails validation
    # Sign-in callback (the failure page)
    PROVIDER_ERROR = "provider_error"  # The provider returned an error, or no code or state
    SIGN_IN_FLOW = "sign_in_flow"  # The flow was missing, expired or superseded again after its one restart
    CODE_EXCHANGE_REFUSED = "code_exchange_refused"  # The token endpoint refused the code
    CODE_EXCHANGE_FAILED = "code_exchange_failed"  # The token endpoint could not be reached, or gave no JSON object
    INVALID_ID_TOKEN = "invalid_id_token"  # The ID token fails validation
    # Access (403)
    MISSING_PERMISSION = "missing_permission"
    CSRF_TOKEN = "csrf_token"  # The cross-site request forgery token is missing or wrong
    ORIGIN = "origin"  # Origin does not match the application's address
    # Raised by the application's own code without a reason of its own
    APPLICATION = "application"


class AuthenticationError(Exception):
    """No valid token or session. Returned as 401; the reason is logged, never returned."""

    def __init__(self, message: str = "", *, reason: RefusalReason = RefusalReason.APPLICATION) -> None:
        super().__init__(message)
        self.reason = reason


class AccessDeniedError(Exception):
    """Authenticated, but a permission or the cross-site request forgery check is missing. Returned as 403."""

    def __init__(self, message: str = "", *, reason: RefusalReason = RefusalReason.APPLICATION) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class AuthContext:
    """The authenticated caller."""

    subject: str
    actor_type: ActorType
    provider: str
    # The permissions the caller holds, from the token's `roles` claim (Entra ID app roles).
    permissions: frozenset[str]
    display_name: str | None = None
    # The calling client's ID for an app-only token (azp, or appid in v1 tokens); None for people.
    client_id: str | None = None
    # The validated issuer (iss) of the token, or of the ID token the session was signed in with.
    issuer: str | None = None
    # The tenant (tid) the token names, as Entra ID's always do; None where it names none, and for a
    # session made before the API platform 0.13.0.
    tenant: str | None = None

    def holds_any(self, permissions: Iterable[str]) -> bool:
        """Whether the caller holds at least one of `permissions`."""
        return not self.permissions.isdisjoint(permissions)
