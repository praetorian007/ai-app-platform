"""What the application gives the platform once, at start-up: its settings, its database session
factory, and anything it adds to authentication. The platform's dependencies and routes read them
here, so the platform never imports the application."""

import asyncio
import contextvars
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.orm import Session

from ai_app_platform.auth.context import AuthContext, RefusalReason
from ai_app_platform.settings import PlatformSettings

# Called with each authenticated request, its caller and the settings; an application uses it to
# add its own per-request work, such as rate limiting. It may raise to refuse the request.
AfterAuthentication = Callable[[Request, AuthContext, PlatformSettings], None]

# Called with each request the platform refuses: a 401, a 403, or a sign-in that ends on the failure
# page, with the reason and the caller where one was authenticated (a 403), otherwise None. An
# application uses it to record its own security events. The caller sees no more than before. It runs
# on the hook's own few threads (HOOK_THREADS), and the number of refusals is the caller's to choose,
# so it must be cheap: write to a logger or a queue, not one database write for each refusal.
OnAuthRefused = Callable[[Request, RefusalReason, AuthContext | None], None]


@dataclass(frozen=True)
class Configuration:
    settings: Callable[[], PlatformSettings]
    session_factory: Callable[[], Session]
    after_authentication: AfterAuthentication | None = None
    on_auth_refused: OnAuthRefused | None = None


_configuration: Configuration | None = None

logger = logging.getLogger(__name__)


def configure(
    *,
    settings: Callable[[], PlatformSettings],
    session_factory: Callable[[], Session],
    after_authentication: AfterAuthentication | None = None,
    on_auth_refused: OnAuthRefused | None = None,
) -> None:
    """Give the platform the application's settings and session factory. Call once, at start-up."""
    global _configuration  # noqa: PLW0603  # set once, by the application at start-up
    _configuration = Configuration(settings, session_factory, after_authentication, on_auth_refused)


def configuration() -> Configuration:
    """The application's configuration, which `configure` must have set."""
    if _configuration is None:
        raise RuntimeError("ai_app_platform.configure() has not been called")
    return _configuration


# The hook runs on threads of its own, at most HOOK_THREADS at once; further calls wait their turn.
# Anyone can make a request that is refused, so a flood of them must not take the shared threads
# that ordinary routes and dependencies run on.
HOOK_THREADS = 4
_hook_threads = ThreadPoolExecutor(max_workers=HOOK_THREADS, thread_name_prefix="on-auth-refused")


async def report_refusal(request: Request, reason: RefusalReason, caller: AuthContext | None) -> None:
    """Give a refusal to the application's `on_auth_refused` hook, if it has one, on the hook's threads.

    With no hook, nothing is done. A failing hook is logged and does not change the answer, so a
    refusal never becomes a 500. The hook sees the request's correlation and request IDs in its logs.
    """
    hook = _configuration.on_auth_refused if _configuration is not None else None
    if hook is None:
        return
    context = contextvars.copy_context()

    def call() -> None:
        context.run(_call_hook, hook, request, reason, caller)

    await asyncio.get_running_loop().run_in_executor(_hook_threads, call)


def _call_hook(hook: OnAuthRefused, request: Request, reason: RefusalReason, caller: AuthContext | None) -> None:
    try:
        hook(request, reason, caller)
    except Exception:
        logger.exception("The on_auth_refused hook failed", extra={"reason": reason.value})


def platform_settings() -> PlatformSettings:
    """The application's settings, as the platform reads them."""
    return configuration().settings()
