"""End-to-end demo flow — auth + BFF face API (PLAN 11.4, 12.3 RBAC)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import bcrypt
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.db.models import DemoUser
from app.db.session import get_engine, get_session_factory
from app.main import create_app
from app.services.driver_registration_service import RegisterOutcome
from app.services.face_detector import FaceDetection
from tests.conftest import MINIMAL_JPEG, blank_jpeg_bytes

pytestmark = pytest.mark.db

_DEMO_USERNAME = "demo_flow_user_11_4"
_DEMO_PASSWORD = "demo-pass-123"
_DRIVER_NAME = "Demo Flow Driver"

_MOCK_FACE = FaceDetection(
    bbox=(10.0, 10.0, 50.0, 50.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0


def _register_outcome() -> RegisterOutcome:
    return RegisterOutcome(
        success=True,
        data={
            "driver_id": _DEMO_USERNAME,
            "full_name": _DRIVER_NAME,
            "reference_image_path": f"{_DEMO_USERNAME}/reference.jpg",
        },
        error=None,
        processing_time_ms=15,
        embedding=_PROBE_EMBEDDING.tolist(),
    )


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _demo_users_table_exists() -> bool:
    return inspect(get_engine()).has_table("demo_users")


@pytest.fixture(scope="module")
def require_demo_db() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not _demo_users_table_exists():
        pytest.skip("demo_users missing — run alembic upgrade head")


@contextmanager
def _patch_verify_vision(*, live_score: float = 0.93):
    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=_MOCK_FACE,
        ),
        patch(
            "app.services.anti_spoofing.AntiSpoofing.score_face",
            return_value=live_score,
        ),
        patch(
            "app.services.face_alignment.FaceAlignment.align_face",
            return_value=_ALIGNED_FACE,
        ),
        patch(
            "app.services.face_embedding.FaceEmbedding.embed",
            return_value=_PROBE_EMBEDDING.copy(),
        ),
    ):
        yield


@pytest.fixture(scope="module")
def demo_flow_client(require_demo_db: None) -> Iterator[TestClient]:
    import os

    _delete_demo_user(_DEMO_USERNAME)
    os.environ["DEMO_UI_ENABLED"] = "true"
    os.environ["API_KEY"] = "test-api-key"
    os.environ["DEMO_JWT_SECRET"] = "test-jwt-secret-for-integration-32b!"
    get_settings.cache_clear()

    mock_repo = MagicMock()
    mock_repo.exists.return_value = False

    with (
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.register",
            return_value=_register_outcome(),
        ),
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.persist_registration",
            return_value=_register_outcome(),
        ),
        patch("app.api.register.process_register_audit_background"),
        patch("app.api.verify.process_verify_audit_background"),
    ):
        with TestClient(create_app()) as client:
            client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
            yield client

    _delete_demo_user(_DEMO_USERNAME)
    get_settings.cache_clear()


def _delete_demo_user(username: str) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(DemoUser).where(DemoUser.username == username))
        session.commit()
    finally:
        session.close()


def _login_json(client: TestClient, *, username: str, password: str) -> str:
    response = client.post(
        "/demo/login",
        json={"username": username, "password": password},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_demo_register_login_bff_register_and_verify(demo_flow_client: TestClient) -> None:
    """Flow: demo_users register → login JWT → /demo → BFF enroll driver_id=username → verify."""
    _delete_demo_user(_DEMO_USERNAME)
    try:
        register_user = demo_flow_client.post(
            "/demo/register",
            data={"username": _DEMO_USERNAME, "password": _DEMO_PASSWORD},
            follow_redirects=False,
        )
        assert register_user.status_code == 303

        token = _login_json(demo_flow_client, username=_DEMO_USERNAME, password=_DEMO_PASSWORD)
        auth = {"Authorization": f"Bearer {token}"}

        demo_page = demo_flow_client.get("/demo", headers=auth)
        assert demo_page.status_code == 200
        assert 'id="form-register"' in demo_page.text

        bff_register = demo_flow_client.post(
            "/demo/api/register",
            data={"full_name": _DRIVER_NAME},
            files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers=auth,
        )
        assert bff_register.status_code == 200
        register_body = bff_register.json()
        assert register_body["success"] is True
        assert register_body["data"]["driver_id"] == _DEMO_USERNAME

        mock_repo = MagicMock()
        mock_repo.exists.return_value = True
        mock_repo.get_reference_embedding.return_value = _PROBE_EMBEDDING.tolist()
        demo_flow_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

        image = blank_jpeg_bytes()
        with _patch_verify_vision():
            bff_verify = demo_flow_client.post(
                "/demo/api/verify",
                files={"image": ("photo.jpg", image, "image/jpeg")},
                headers=auth,
            )

        assert bff_verify.status_code == 200
        verify_body = bff_verify.json()
        assert verify_body["success"] is True
        assert verify_body["data"]["final_result"] == "verified"
        assert verify_body["data"]["driver_id"] == _DEMO_USERNAME
    finally:
        _delete_demo_user(_DEMO_USERNAME)
