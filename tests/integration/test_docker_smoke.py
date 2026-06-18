"""Phase 1 Docker smoke — live stack at SMOKE_BASE_URL (default http://localhost:8000)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Driver
from app.db.session import get_engine, get_session_factory

BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("API_KEY") or "dev-api-key-change-me"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "images"
MINIMAL_JPEG = FIXTURES / "minimal.jpg"
VERIFY_FACE_JPEG = FIXTURES / "verify_face.jpg"
SMOKE_DRIVER_ID = "D001"

pytestmark = [pytest.mark.integration, pytest.mark.docker]


def _stack_reachable() -> bool:
    try:
        response = httpx.get(f"{BASE_URL}/health", timeout=3.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


def _postgres_smoke_available() -> bool:
    """True when host can reach compose Postgres on localhost (see .env.example)."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _delete_smoke_driver_from_db() -> None:
    """Remove D001 so register always stores the current verify_face.jpg embedding."""
    if not _postgres_smoke_available():
        return
    session = get_session_factory()()
    try:
        session.execute(delete(Driver).where(Driver.driver_id == SMOKE_DRIVER_ID))
        session.commit()
    except SQLAlchemyError:
        session.rollback()
    finally:
        session.close()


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
    with httpx.Client(base_url=BASE_URL, timeout=60.0) as client:
        yield client


def _ensure_smoke_driver_registered(client: httpx.Client, image_bytes: bytes) -> None:
    """Register SMOKE_DRIVER_ID with a fresh reference (clears stale D001 when DB reachable)."""
    _delete_smoke_driver_from_db()

    response = client.post(
        "/drivers/register",
        data={"driver_id": SMOKE_DRIVER_ID, "full_name": "Docker Smoke Driver"},
        files={"image": ("reference.jpg", image_bytes, "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    body = _assert_api_ok(response, context="POST /drivers/register")
    if not body["success"]:
        error = (body.get("error") or {}).get("code")
        if error == "DRIVER_ALREADY_EXISTS" and not _postgres_smoke_available():
            pytest.fail(
                "D001 already registered and Postgres unreachable from host — "
                "set POSTGRES_HOST=localhost in .env or run: "
                "docker compose exec postgres psql -U faceverify -d faceverify_db "
                "-c \"DELETE FROM drivers WHERE driver_id='D001';\""
            )
        pytest.fail(f"POST /drivers/register failed: {body}")


def test_docker_health_ok(live_client: httpx.Client) -> None:
    response = live_client.get("/health")

    body = _assert_api_ok(response, context="GET /health")
    assert body["success"] is True
    assert body["error"] is None
    assert body["data"]["status"] == "ok"
    assert body["data"]["device"] == "cpu"


def test_docker_verify_pipeline(live_client: httpx.Client) -> None:
    """Live stack: register reference → detect → anti-spoof → embed → match."""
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
