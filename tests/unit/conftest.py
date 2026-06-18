"""Unit-test fixtures — shared app lifespan, audit isolation."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.services.driver_registration_service import RegisterOutcome


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    """One FastAPI lifespan per unit session — models load once (see loader idempotency)."""
    get_settings.cache_clear()
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def demo_enabled_client() -> Iterator[TestClient]:
    """Demo UI routes with one model load for all demo UI/auth unit tests."""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DEMO_UI_ENABLED", "true")
    monkeypatch.setenv("API_KEY", "test-api-key")
    monkeypatch.setenv("DEMO_JWT_SECRET", "test-jwt-secret-for-unit-tests-32b!")
    get_settings.cache_clear()
    with TestClient(create_app()) as test_client:
        yield test_client
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def demo_disabled_client() -> Iterator[TestClient]:
    """App without demo routes — single lifespan for disabled-route checks."""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DEMO_UI_ENABLED", "false")
    get_settings.cache_clear()
    with TestClient(create_app()) as test_client:
        yield test_client
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def demo_bff_client() -> Iterator[TestClient]:
    """BFF tests share one app lifespan per module (mocked register persist)."""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DEMO_UI_ENABLED", "true")
    monkeypatch.setenv("API_KEY", "test-api-key")
    monkeypatch.setenv("DEMO_JWT_SECRET", "test-jwt-secret-for-unit-tests-32b!")
    get_settings.cache_clear()

    mock_repo = MagicMock()
    mock_repo.exists.return_value = False

    def _mock_db() -> Iterator[MagicMock]:
        db = MagicMock()
        yield db

    register_outcome = RegisterOutcome(
        success=True,
        data={
            "driver_id": "D-BFF",
            "full_name": "BFF Test",
            "reference_image_path": "D-BFF/reference.jpg",
        },
        error=None,
        processing_time_ms=12,
        embedding=[1.0] + [0.0] * 511,
    )

    with (
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.register",
            return_value=register_outcome,
        ),
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.persist_registration",
            return_value=register_outcome,
        ),
        patch("app.api.register.process_register_audit_background"),
    ):
        with TestClient(create_app()) as test_client:
            test_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
            test_client.app.dependency_overrides[get_db] = _mock_db
            yield test_client

    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def noop_verify_audit_background(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests must not require Postgres for verify background audit."""
    monkeypatch.setattr("app.api.verify.process_verify_audit_background", lambda **_kwargs: None)


@pytest.fixture(autouse=True)
def noop_register_audit_background(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests must not require Postgres/MinIO for register background audit."""
    monkeypatch.setattr("app.api.register.process_register_audit_background", lambda **_kwargs: None)
