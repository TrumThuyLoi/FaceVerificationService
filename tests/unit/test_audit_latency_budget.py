"""Audit async latency budget — processing_time_ms excludes audit I/O (PLAN 9.3)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.services.face_verification_service import VerifyOutcome
from tests.conftest import MINIMAL_JPEG


def _oversize_jpeg_bytes(*, max_size_mb: int) -> bytes:
    """JPEG-shaped bytes one byte over ``max_size_mb`` (content need not decode)."""
    limit = max_size_mb * 1024 * 1024
    return MINIMAL_JPEG + b"x" * (limit - len(MINIMAL_JPEG) + 1)


@pytest.fixture
def client_verify_oversize(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, MagicMock]]:
    monkeypatch.setenv("API_KEY", api_key)
    monkeypatch.setenv("MAX_IMAGE_SIZE_MB", "1")
    get_settings.cache_clear()
    mock_repo = MagicMock()
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
    with patch("app.api.verify.process_verify_audit_background") as mock_audit:
        yield client, mock_audit
    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()


def test_verify_oversize_returns_invalid_image(client_verify_oversize: tuple[TestClient, MagicMock]) -> None:
    client, mock_audit = client_verify_oversize
    content = _oversize_jpeg_bytes(max_size_mb=1)

    response = client.post(
        "/verify",
        data={"driver_id": "D001"},
        files={"image": ("photo.jpg", content, "image/jpeg")},
        headers={"X-API-Key": "test-api-key"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0
    assert mock_audit.call_args.kwargs.get("image_bytes") is None


def test_register_oversize_returns_invalid_image(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_KEY", api_key)
    monkeypatch.setenv("MAX_IMAGE_SIZE_MB", "1")
    get_settings.cache_clear()

    with patch("app.api.register.process_register_audit_background") as mock_audit:
        response = client.post(
            "/drivers/register",
            data={"driver_id": "D001", "full_name": "Test Driver"},
            files={"image": ("reference.jpg", _oversize_jpeg_bytes(max_size_mb=1), "image/jpeg")},
            headers={"X-API-Key": api_key},
        )

    get_settings.cache_clear()
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0


def test_verify_schedules_audit_via_background_tasks(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Audit must be enqueued — not invoked inline before response construction."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    mock_repo.get_reference_embedding.return_value = [1.0] + [0.0] * 511
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    outcome = VerifyOutcome(
        success=True,
        data={
            "driver_id": "D001",
            "final_result": "verified",
            "live_score": 0.93,
            "similarity_score": 0.71,
        },
        error=None,
        processing_time_ms=42,
    )

    with (
        patch("app.api.verify._verification_service") as mock_service_factory,
        patch.object(BackgroundTasks, "add_task") as mock_add_task,
    ):
        mock_service_factory.return_value.verify.return_value = outcome
        response = client.post(
            "/verify",
            data={"driver_id": "D001"},
            files={"image": ("photo.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers={"X-API-Key": api_key},
        )

    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()

    assert response.status_code == 200
    mock_add_task.assert_called_once()
    audit_kwargs = mock_add_task.call_args.kwargs
    assert audit_kwargs["driver_id"] == "D001"
    assert audit_kwargs["processing_time_ms"] == 42
    assert audit_kwargs["final_result"] == "verified"
    assert "request_id" in audit_kwargs


def test_processing_time_ms_is_orchestrator_value_not_audit_wall_time(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Slow audit I/O must not inflate the stored processing_time_ms."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    mock_repo.get_reference_embedding.return_value = [1.0] + [0.0] * 511
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    orchestrator_ms = 37
    audit_delay_s = 0.25

    def slow_audit(**_kwargs: object) -> None:
        time.sleep(audit_delay_s)

    outcome = VerifyOutcome(
        success=True,
        data={
            "driver_id": "D001",
            "final_result": "verified",
            "live_score": 0.93,
            "similarity_score": 0.71,
        },
        error=None,
        processing_time_ms=orchestrator_ms,
    )

    with (
        patch("app.api.verify._verification_service") as mock_service_factory,
        patch("app.api.verify.process_verify_audit_background", side_effect=slow_audit) as mock_audit,
    ):
        mock_service_factory.return_value.verify.return_value = outcome
        started = time.perf_counter()
        response = client.post(
            "/verify",
            data={"driver_id": "D001"},
            files={"image": ("photo.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers={"X-API-Key": api_key},
        )
        elapsed_s = time.perf_counter() - started

    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()

    assert response.status_code == 200
    assert elapsed_s >= audit_delay_s
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["processing_time_ms"] == orchestrator_ms
    assert mock_audit.call_args.kwargs["processing_time_ms"] < int(elapsed_s * 1000)
