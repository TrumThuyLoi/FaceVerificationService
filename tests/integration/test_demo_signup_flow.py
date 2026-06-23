"""Demo unified signup flow (PLAN 12.4b, 12.7)."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.db.models import DemoUser
from app.db.session import get_engine, get_session_factory
from app.main import create_app
from app.demo.defaults import DEMO_DEFAULT_DRIVER_PASSWORD
from tests.conftest import MINIMAL_JPEG, blank_jpeg_bytes
from tests.support.demo_auth import admin_bearer_headers
from tests.support.demo_pair import purge_demo_pair_id
from tests.support.demo_signup_integration import (
    patch_signup_face_pipeline,
    patch_verify_vision_pipeline,
    probe_embedding,
    register_outcome,
)

pytestmark = pytest.mark.db

_SIGNUP_USERNAME = "D0002"
_SIGNUP_PASSWORD = DEMO_DEFAULT_DRIVER_PASSWORD
_DRIVER_NAME = "Signup Test Driver"
_ADMIN_DRIVER_A = "D0007"
_ADMIN_DRIVER_B = "D0010"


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


def _cleanup_signup_user() -> None:
    purge_demo_pair_id(_SIGNUP_USERNAME)


def _cleanup_admin_drivers() -> None:
    purge_demo_pair_id(_ADMIN_DRIVER_A)
    purge_demo_pair_id(_ADMIN_DRIVER_B)


def _reset_driver_repository_mock(client: TestClient) -> MagicMock:
    """Module-scoped client shares dependency overrides — reset before each test."""
    mock_repo = MagicMock()
    mock_repo.exists.return_value = False
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
    return mock_repo


@pytest.fixture(autouse=True)
def _fresh_driver_repository_mock(signup_flow_client: TestClient) -> None:
    _reset_driver_repository_mock(signup_flow_client)


@pytest.fixture(scope="module")
def signup_flow_client(require_demo_db: None) -> Iterator[TestClient]:
    import os

    _cleanup_signup_user()
    _cleanup_admin_drivers()
    os.environ["DEMO_UI_ENABLED"] = "true"
    os.environ["API_KEY"] = "test-api-key"
    os.environ["DEMO_JWT_SECRET"] = "test-jwt-secret-for-integration-32b!"
    get_settings.cache_clear()

    mock_repo = MagicMock()
    mock_repo.exists.return_value = False
    default_outcome = register_outcome(
        driver_id=_SIGNUP_USERNAME,
        full_name=_DRIVER_NAME,
    )

    with (
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.register",
            return_value=default_outcome,
        ),
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.persist_registration",
            return_value=default_outcome,
        ),
        patch("app.demo.signup._schedule_register_audit"),
        patch("app.api.verify.process_verify_audit_background"),
    ):
        with TestClient(create_app()) as client:
            client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
            yield client

    _cleanup_signup_user()
    _cleanup_admin_drivers()
    get_settings.cache_clear()


def _signup(
    client: TestClient,
    *,
    username: str = _SIGNUP_USERNAME,
    password: str = _SIGNUP_PASSWORD,
    full_name: str = _DRIVER_NAME,
) -> dict[str, object]:
    response = client.post(
        "/demo/api/signup",
        data={"username": username, "password": password, "full_name": full_name},
        files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_demo_signup_returns_jwt_and_creates_user(signup_flow_client: TestClient) -> None:
    _cleanup_signup_user()
    try:
        body = _signup(signup_flow_client)
        assert body.get("access_token")
        assert body.get("token_type") == "bearer"

        session = get_session_factory()()
        try:
            user = session.scalar(
                select(DemoUser).where(DemoUser.username == _SIGNUP_USERNAME)
            )
            assert user is not None
        finally:
            session.close()
    finally:
        _cleanup_signup_user()


def test_demo_signup_face_fail_rolls_back_user(signup_flow_client: TestClient) -> None:
    _cleanup_signup_user()
    with patch_signup_face_pipeline(
        driver_id=_SIGNUP_USERNAME,
        full_name=_DRIVER_NAME,
        success=False,
    ):
        response = signup_flow_client.post(
            "/demo/api/signup",
            data={
                "username": _SIGNUP_USERNAME,
                "password": _SIGNUP_PASSWORD,
                "full_name": _DRIVER_NAME,
            },
            files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers={"Accept": "application/json"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "NO_FACE_DETECTED"

    session = get_session_factory()()
    try:
        user = session.scalar(
            select(DemoUser).where(DemoUser.username == _SIGNUP_USERNAME)
        )
        assert user is None
    finally:
        session.close()


def test_demo_signup_jwt_opens_demo_page_and_verify_ok(signup_flow_client: TestClient) -> None:
    """12.7: signup → JWT → GET /demo → BFF verify OK."""
    _cleanup_signup_user()
    try:
        body = _signup(signup_flow_client)
        token = body["access_token"]
        auth = {"Authorization": f"Bearer {token}"}

        demo_page = signup_flow_client.get("/demo", headers=auth)
        assert demo_page.status_code == 200
        assert 'id="form-verify"' in demo_page.text

        mock_repo = MagicMock()
        mock_repo.exists.return_value = True
        mock_repo.get_reference_embedding.return_value = probe_embedding().tolist()
        signup_flow_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

        with patch_verify_vision_pipeline():
            verify = signup_flow_client.post(
                "/demo/api/verify",
                files={"image": ("photo.jpg", blank_jpeg_bytes(), "image/jpeg")},
                headers=auth,
            )

        assert verify.status_code == 200
        verify_body = verify.json()
        assert verify_body["success"] is True
        assert verify_body["data"]["final_result"] == "verified"
        assert verify_body["data"]["driver_id"] == _SIGNUP_USERNAME
    finally:
        _cleanup_signup_user()


def test_demo_user_bff_register_forbidden_after_signup(signup_flow_client: TestClient) -> None:
    """12.7: user role cannot enroll again via BFF register (403)."""
    _cleanup_signup_user()
    try:
        body = _signup(signup_flow_client)
        auth = {"Authorization": f"Bearer {body['access_token']}"}

        blocked = signup_flow_client.post(
            "/demo/api/register",
            data={"full_name": _DRIVER_NAME},
            files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers=auth,
        )
        assert blocked.status_code == 403
    finally:
        _cleanup_signup_user()


def test_demo_user_bff_register_returns_404_when_demo_disabled(
    require_demo_db: None,
) -> None:
    """12.7: BFF register hidden when DEMO_UI_ENABLED=false (404)."""
    import os

    os.environ["DEMO_UI_ENABLED"] = "false"
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            response = client.post(
                "/demo/api/register",
                data={"driver_id": "D0002", "full_name": "Hidden"},
                files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
                headers=admin_bearer_headers(),
            )
            assert response.status_code == 404
    finally:
        os.environ["DEMO_UI_ENABLED"] = "true"
        get_settings.cache_clear()


def test_admin_bff_register_multiple_drivers(signup_flow_client: TestClient) -> None:
    """12.7: admin can enroll arbitrary driver_ids via BFF."""
    _cleanup_admin_drivers()
    mock_repo = MagicMock()
    mock_repo.exists.return_value = False
    signup_flow_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    try:
        for driver_id in (_ADMIN_DRIVER_A, _ADMIN_DRIVER_B):
            full_name = f"Admin Driver {driver_id}"
            with patch_signup_face_pipeline(driver_id=driver_id, full_name=full_name):
                response = signup_flow_client.post(
                    "/demo/api/register",
                    data={"driver_id": driver_id, "full_name": full_name},
                    files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
                    headers=admin_bearer_headers(),
                )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["success"] is True
            assert body["data"]["driver_id"] == driver_id
    finally:
        _cleanup_admin_drivers()


def test_admin_bff_verify_any_driver_id(signup_flow_client: TestClient) -> None:
    """12.7: admin verify accepts driver_id from form (multi-driver)."""
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    mock_repo.get_reference_embedding.return_value = probe_embedding().tolist()
    signup_flow_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    with patch_verify_vision_pipeline():
        for driver_id in (_ADMIN_DRIVER_A, _ADMIN_DRIVER_B):
            response = signup_flow_client.post(
                "/demo/api/verify",
                data={"driver_id": driver_id},
                files={"image": ("photo.jpg", blank_jpeg_bytes(), "image/jpeg")},
                headers=admin_bearer_headers(),
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["success"] is True
            assert body["data"]["driver_id"] == driver_id
            assert body["data"]["final_result"] == "verified"
