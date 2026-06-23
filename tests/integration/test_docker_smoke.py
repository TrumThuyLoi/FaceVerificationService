"""Phase 1 Docker smoke — live stack at SMOKE_BASE_URL (default http://localhost:8000)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from tests.support.demo_pair import purge_demo_pair_id, seed_demo_pair_id

from app.demo.defaults import DEMO_CFBD_DRIVER_ID_SMOKE

BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("API_KEY") or "dev-api-key-change-me"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "images"
MINIMAL_JPEG = FIXTURES / "minimal.jpg"
VERIFY_FACE_JPEG = FIXTURES / "verify_face.jpg"
SMOKE_DRIVER_ID = DEMO_CFBD_DRIVER_ID_SMOKE
SMOKE_DRIVER_NAME = "Docker Smoke Driver"

pytestmark = [pytest.mark.integration, pytest.mark.docker]


def _stack_reachable() -> bool:
    try:
        response = httpx.get(f"{BASE_URL}/health", timeout=3.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


def _assert_api_ok(response: httpx.Response, *, context: str) -> dict:
    if response.status_code != 200:
        pytest.fail(
            f"{context}: expected HTTP 200, got {response.status_code}: "
            f"{response.text[:800]}"
        )
    return response.json()


@pytest.fixture(scope="module")
def live_client() -> httpx.Client:
    if not _stack_reachable():
        pytest.skip(f"Stack not reachable at {BASE_URL} — run docker compose up first")
    with httpx.Client(base_url=BASE_URL, timeout=120.0) as client:
        yield client


def _ensure_smoke_driver_registered(client: httpx.Client, image_bytes: bytes) -> None:
    """Signup SMOKE_DRIVER_ID (demo_users + drivers) for verify and demo login."""
    purge_demo_pair_id(SMOKE_DRIVER_ID)
    try:
        seed_demo_pair_id(
            client,
            SMOKE_DRIVER_ID,
            image_bytes,
            full_name=SMOKE_DRIVER_NAME,
        )
    except RuntimeError as exc:
        pytest.fail(f"POST /demo/api/signup failed: {exc}")


def test_docker_health_ok(live_client: httpx.Client) -> None:
    response = live_client.get("/health")

    body = _assert_api_ok(response, context="GET /health")
    assert body["success"] is True
    assert body["error"] is None
    assert body["data"]["status"] == "ok"
    assert body["data"]["device"] == "cpu"


def test_docker_verify_pipeline(live_client: httpx.Client) -> None:
    """Live stack: signup pair → detect → anti-spoof → embed → match."""
    image_bytes = VERIFY_FACE_JPEG.read_bytes()
    _ensure_smoke_driver_registered(live_client, image_bytes)

    response = live_client.post(
        "/verify",
        data={"driver_id": SMOKE_DRIVER_ID},
        files={"image": ("photo.jpg", image_bytes, "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )

    body = _assert_api_ok(response, context="POST /verify")
    assert body["data"]["driver_id"] == SMOKE_DRIVER_ID

    if body["success"]:
        assert body["error"] is None
        assert body["data"]["final_result"] == "verified"
        assert isinstance(body["data"]["live_score"], float)
        assert 0.0 <= body["data"]["live_score"] <= 1.0
        assert isinstance(body["data"]["similarity_score"], float)
        assert body["data"]["similarity_score"] >= 0.25
    else:
        assert body["error"] == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}
        assert body["data"]["final_result"] is None
        live_score = body["data"]["live_score"]
        assert isinstance(live_score, float)
        assert 0.0 <= live_score <= 1.0


def test_docker_verify_driver_not_found(live_client: httpx.Client) -> None:
    image_bytes = MINIMAL_JPEG.read_bytes()
    response = live_client.post(
        "/verify",
        data={"driver_id": "D999"},
        files={"image": ("photo.jpg", image_bytes, "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )

    body = _assert_api_ok(response, context="POST /verify (D999)")
    assert body["success"] is False
    assert body["error"] == {"code": "DRIVER_NOT_FOUND", "message": "Driver not found"}
    assert body["data"]["driver_id"] == "D999"
    assert body["data"]["final_result"] is None
