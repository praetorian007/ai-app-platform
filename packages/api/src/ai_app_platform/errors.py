"""The error response shape and the platform's error handlers (specs/20-api-scaffold.md#errors).

Every error response is `{"error": {code, message, details, correlation_id, request_id}}`. The
platform handles the errors it raises (authentication, access, request validation), the database's
requests to try again (a deadlock, an expired lock wait or a serialisation failure), a save of a
record that changed since it was read, and unexpected ones; an application adds handlers for its
own errors with `error_body`.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm.exc import StaleDataError

from ai_app_platform.auth.context import AccessDeniedError, AuthenticationError
from ai_app_platform.config import report_refusal

logger = logging.getLogger(__name__)

# deadlock_detected, lock_not_available (an expired lock_timeout) and serialization_failure: the
# request did nothing wrong, and the same request made again can succeed.
RETRY_SQLSTATES = frozenset({"40P01", "55P03", "40001"})


def error_body(
    request: Request,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The error response body, carrying the request's correlation and request IDs."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "correlation_id": getattr(request.state, "correlation_id", None),
            "request_id": getattr(request.state, "request_id", None),
        }
    }


async def authentication_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """No valid token or session. The response never says which check failed; the application's
    `on_auth_refused` hook is given the reason."""
    assert isinstance(exc, AuthenticationError)
    await report_refusal(request, exc.reason, getattr(request.state, "auth_context", None))
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content=error_body(request, "UNAUTHORIZED", "Authentication required"),
    )


async def access_denied_handler(request: Request, exc: Exception) -> JSONResponse:
    """A missing permission or failed cross-site request forgery check. The response never says which;
    the application's `on_auth_refused` hook is given the reason."""
    assert isinstance(exc, AccessDeniedError)
    await report_refusal(request, exc.reason, getattr(request.state, "auth_context", None))
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content=error_body(request, "FORBIDDEN", "Not permitted"),
    )


async def request_validation_handler(request: Request, exc: Exception) -> JSONResponse:
    """A request that does not match its schema."""
    assert isinstance(exc, RequestValidationError)
    details: list[dict[str, Any]] = []
    for error in exc.errors():
        field = ".".join(str(loc) for loc in error["loc"] if loc != "body")
        details.append({"field": field, "issue": error["msg"]})
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content=error_body(request, "VALIDATION_ERROR", "Request validation failed", details),
    )


async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """An unexpected error: logged with the request's IDs, never with its message, and a 500."""
    logger.exception("Unexpected error", exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=error_body(request, "INTERNAL_ERROR", "An unexpected error occurred"),
    )


async def database_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """A database error. One that asks for the request to be made again is a 409 the person can retry;
    any other is unexpected."""
    assert isinstance(exc, DBAPIError)
    sqlstate = getattr(exc.orig, "sqlstate", None)
    if sqlstate not in RETRY_SQLSTATES:
        return await general_exception_handler(request, exc)
    logger.warning("The database asked for the request to be made again", extra={"sqlstate": sqlstate})
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content=error_body(request, "RETRY", "The record is being changed by someone else. Try again."),
    )


async def stale_data_handler(request: Request, exc: Exception) -> JSONResponse:
    """A save whose version check matched no row: the record changed, or went, since it was read.

    The backstop for a save the application does not turn into its own `ConflictError`.
    """
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content=error_body(request, "CONFLICT", "The record has changed since it was loaded. Reload it and try again."),
    )


def install_error_handlers(app: FastAPI) -> None:
    """Register the platform's error handlers on the application."""
    app.add_exception_handler(AuthenticationError, authentication_error_handler)
    app.add_exception_handler(AccessDeniedError, access_denied_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(DBAPIError, database_error_handler)
    app.add_exception_handler(StaleDataError, stale_data_handler)
    app.add_exception_handler(Exception, general_exception_handler)
