"""Every response says whether it may be kept (specs/12-aws-deployment.md#edge: the API is never cached)."""

from typing import Any

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from ai_app_platform.middleware import CorrelationMiddleware


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/api/auth/login", 302),
        ("/api/auth/callback?code=code&state=state", 302),
        ("/api/auth/callback?error=access_denied", 401),
        ("/api/auth/session", 200),
        ("/api/v1/records", 200),
        ("/api/v1/none", 404),
    ],
)
def test_a_response_is_not_stored_unless_its_route_says_so(
    client: TestClient, signed_in: Any, path: str, status: int
) -> None:
    response = client.get(path, headers=signed_in(["record.read"]), follow_redirects=False)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"


def test_a_refused_request_is_not_stored(client: TestClient) -> None:
    response = client.get("/api/auth/session")
    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "no-store"


def test_a_route_that_may_be_cached_keeps_its_own_header() -> None:
    app = FastAPI()
    app.add_middleware(CorrelationMiddleware)

    @app.get("/list")
    def cached(response: Response) -> list[str]:
        response.headers["Cache-Control"] = "private, max-age=300"
        return []

    assert TestClient(app).get("/list").headers["Cache-Control"] == "private, max-age=300"
