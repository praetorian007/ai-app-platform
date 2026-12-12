"""Route authorisation by permission, with no hierarchy (specs/50-auth.md#permissions).

Permissions arrive in the token's `roles` claim, as Entra ID app roles. A route declares one
`require_permission` for each permission it needs, so an operation that changes records and returns
them declares one for the change and one for reading.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends

from ai_app_platform.auth.context import AccessDeniedError, AuthContext, RefusalReason


def require_permission(authenticate: Callable[..., AuthContext], *any_of: str) -> Callable[[AuthContext], AuthContext]:
    """A dependency returning the caller when it holds at least one of `any_of`.

    The permissions listed are alternatives that each meet the same need, such as an internal and an
    external permission to read the same records.
    """

    def dependency(auth: Annotated[AuthContext, Depends(authenticate)]) -> AuthContext:
        if not auth.holds_any(any_of):
            raise AccessDeniedError("missing permission", reason=RefusalReason.MISSING_PERMISSION)
        return auth

    return dependency
