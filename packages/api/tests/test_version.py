"""Unit tests for Version: a record's version in a request is a JSON whole number, or it is refused."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from ai_app_platform.errors import install_error_handlers
from ai_app_platform.schemas import VERSION_MAXIMUM, Version


class ChangeIn(BaseModel):
    version: Version


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.post("/changes")
    def change(body: ChangeIn) -> dict[str, int]:
        return {"version": body.version}

    return TestClient(app)


@pytest.mark.parametrize("version", [1, 7, VERSION_MAXIMUM])
def test_a_whole_number_in_range_is_accepted(client: TestClient, version: int) -> None:
    response = client.post("/changes", json={"version": version})

    assert response.status_code == 200
    assert response.json() == {"version": version}


@pytest.mark.parametrize("version", ["2", 2.0, True, None, 0, -1, VERSION_MAXIMUM + 1])
def test_any_other_value_is_refused(client: TestClient, version: Any) -> None:
    response = client.post("/changes", json={"version": version})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["details"][0]["field"].endswith("version")


def test_the_openapi_document_gives_the_bounds() -> None:
    schema = ChangeIn.model_json_schema()["properties"]["version"]

    assert schema["type"] == "integer"
    assert schema["minimum"] == 1
    assert schema["maximum"] == VERSION_MAXIMUM
