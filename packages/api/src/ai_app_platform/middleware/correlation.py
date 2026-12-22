"""Correlation ID middleware for request tracing, and the default Cache-Control
(specs/20-api-scaffold.md#middleware). Platform module."""

import re
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from ai_app_platform.logging_config import correlation_id_var, request_id_var

# An inbound correlation ID is kept only when it is a plain token that fits every place it is written:
# the logs, the response header and audit_records.correlation_id (100 characters).
CORRELATION_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


class CorrelationMiddleware(BaseHTTPMiddleware):
    """Middleware to handle correlation and request IDs.

    - Reads X-Correlation-ID from request header, or generates a UUID if it is absent, or is not
      1 to 64 letters, digits, dots, underscores or hyphens. The request is never refused for it.
    - Generates unique X-Request-ID for each request
    - Stores both in request state for access in routes, and in context variables for logging
    - Echoes both in response headers
    - Marks a response that names no Cache-Control as no-store, so nothing between the API and the
      person keeps it or answers another request with it; a route that may be cached sets its own
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        # Get or generate correlation ID
        correlation_id = request.headers.get("X-Correlation-ID", "")
        if not CORRELATION_ID_PATTERN.fullmatch(correlation_id):
            correlation_id = str(uuid.uuid4())

        # Generate unique request ID
        request_id = str(uuid.uuid4())

        # Store in request state
        request.state.correlation_id = correlation_id
        request.state.request_id = request_id
        correlation_token = correlation_id_var.set(correlation_id)
        request_token = request_id_var.set(request_id)

        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(correlation_token)
            request_id_var.reset(request_token)

        # Echo in response headers
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("Cache-Control", "no-store")

        return response
