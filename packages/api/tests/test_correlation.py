"""The inbound correlation ID: kept when it is a plain token of bounded length, replaced otherwise
(specs/20-api-scaffold.md#middleware)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_app_platform.audit.models import AuditRecord
from ai_app_platform.testing import TEST_ISSUER


def is_generated(value: str) -> bool:
    return str(uuid.UUID(value)) == value


@pytest.mark.parametrize("sent", ["5f0c7a4e-0000-4000-8000-000000000001", "a", "web.Order_42-retry", "x" * 64])
def test_a_plain_token_is_kept_and_echoed(client: TestClient, sent: str) -> None:
    response = client.get("/api/health", headers={"X-Correlation-ID": sent})
    assert response.headers["X-Correlation-ID"] == sent


@pytest.mark.parametrize(
    "sent",
    [
        "x" * 65,
        "x" * 101,
        "",
        "has space",
        'quote"d',
        "a/b",
        "<script>",
    ],
)
def test_anything_else_is_replaced_and_the_request_still_answered(client: TestClient, sent: str) -> None:
    response = client.get("/api/health", headers={"X-Correlation-ID": sent})
    assert response.status_code == 200
    assert is_generated(response.headers["X-Correlation-ID"])


def test_none_sent_is_generated(client: TestClient) -> None:
    assert is_generated(client.get("/api/health").headers["X-Correlation-ID"])


def test_an_over_long_id_does_not_fail_an_audited_write(client: TestClient, db_session: Session) -> None:
    headers = {
        "Authorization": f"Bearer {TEST_ISSUER(['record.write'], delegated=True, subject='person-d')}",
        "X-Correlation-ID": "x" * 101,
    }
    response = client.post("/api/v1/records", headers=headers, json={"name": "longCorrelation"})

    assert response.status_code == 201, response.text
    db_session.flush()
    record = db_session.scalars(select(AuditRecord).where(AuditRecord.entity_id == response.json()["id"])).one()
    assert record.correlation_id == response.headers["X-Correlation-ID"]
    assert is_generated(record.correlation_id)
