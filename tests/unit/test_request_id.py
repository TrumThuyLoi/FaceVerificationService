"""Request id middleware and response envelope (PLAN 10.1)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.conftest import MINIMAL_JPEG

REQUEST_ID = "550e8400-e29b-41d4-a716-446655440000"


def test_health_echoes_request_id_header(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": REQUEST_ID})

    assert response.status_code == 200
    body = response.json()
    assert body["request_id"] == REQUEST_ID
    assert response.headers["X-Request-ID"] == REQUEST_ID


def test_health_generates_request_id_when_header_missing(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    uuid.UUID(body["request_id"])
    assert response.headers["X-Request-ID"] == body["request_id"]


def test_verify_unauthorized_includes_request_id(client: TestClient, api_key: str) -> None:
    response = client.post(
        "/verify",
        data={"driver_id": "D001"},
        files={"image": ("photo.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers={"X-Request-ID": REQUEST_ID, "X-API-Key": "wrong-key"},
    )

    assert response.status_code == 401
    body = response.json()
    assert body["success"] is False
    assert body["request_id"] == REQUEST_ID
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert response.headers["X-Request-ID"] == REQUEST_ID


def test_register_unauthorized_includes_request_id(client: TestClient) -> None:
    response = client.post(
        "/drivers/register",
        data={"driver_id": "D001", "full_name": "Test Driver"},
        files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers={"X-Request-ID": REQUEST_ID},
    )

    assert response.status_code == 401
    body = response.json()
    assert body["request_id"] == REQUEST_ID
    assert response.headers["X-Request-ID"] == REQUEST_ID
