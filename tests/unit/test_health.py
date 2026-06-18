"""GET /health — contract tests (docs/API.md, docs/TESTING.md H-01/H-02)."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


def test_health_returns_ok_envelope(client: TestClient) -> None:
    """H-01: success envelope with status and device."""
    with patch("app.api.health.resolve_device", return_value="cpu"):
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["error"] is None
    assert isinstance(body["request_id"], str) and body["request_id"]
    assert body["data"]["status"] == "ok"
    assert body["data"]["device"] == "cpu"


def test_health_device_is_always_cpu(client: TestClient) -> None:
    """ADR-1: /health always reports device cpu."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["data"]["device"] == "cpu"


def test_health_does_not_require_api_key(client: TestClient) -> None:
    """H-02: no X-API-Key header required."""
    response = client.get("/health")
    assert response.status_code == 200


@pytest.mark.parametrize("bad_key", ["", "wrong-key"])
def test_health_ignores_api_key(client: TestClient, bad_key: str) -> None:
    """Health remains public even when a client sends X-API-Key."""
    response = client.get("/health", headers={"X-API-Key": bad_key})
    assert response.status_code == 200
    assert response.json()["success"] is True
