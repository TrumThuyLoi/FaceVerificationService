"""Demo BFF proxy to face API (PLAN 11.3, 12.3 JWT + RBAC)."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.face_detector import FaceDetection
from tests.conftest import MINIMAL_JPEG, blank_jpeg_bytes
from tests.support.demo_auth import admin_bearer_headers, bearer_headers_for_user

_MOCK_FACE = FaceDetection(
    bbox=(10.0, 10.0, 50.0, 50.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0

_USER = "bff_user_12_3"


def _admin_headers() -> dict[str, str]:
    return admin_bearer_headers()


def _user_headers() -> dict[str, str]:
    return bearer_headers_for_user(username=_USER)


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


def test_bff_api_hidden_when_demo_disabled(demo_disabled_client: TestClient) -> None:
    response = demo_disabled_client.post(
        "/demo/api/register",
        data={"driver_id": "D001", "full_name": "Test"},
        files={"image": ("ref.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers=_admin_headers(),
    )
    assert response.status_code == 404


def test_bff_register_requires_auth(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.post(
        "/demo/api/register",
        data={"driver_id": "D-BFF", "full_name": "BFF Test"},
        files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
    )
    assert response.status_code == 401


def test_bff_register_returns_face_envelope(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.post(
        "/demo/api/register",
        data={"driver_id": "D-BFF", "full_name": "BFF Test"},
        files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers=_admin_headers(),
    )
    assert response.status_code == 200
    assert response.headers.get("X-BFF-Upstream-Path") == "/drivers/register"
    body = response.json()
    assert body["success"] is True
    assert body["data"]["driver_id"] == "D-BFF"


def test_bff_user_register_uses_username_as_driver_id(demo_bff_client: TestClient) -> None:
    from app.services.driver_registration_service import RegisterOutcome

    user_outcome = RegisterOutcome(
        success=True,
        data={
            "driver_id": _USER,
            "full_name": "User Face",
            "reference_image_path": f"{_USER}/reference.jpg",
        },
        error=None,
        processing_time_ms=12,
        embedding=[1.0] + [0.0] * 511,
    )
    with patch(
        "app.services.driver_registration_service.DriverRegistrationService.register",
        return_value=user_outcome,
    ), patch(
        "app.services.driver_registration_service.DriverRegistrationService.persist_registration",
        return_value=user_outcome,
    ):
        response = demo_bff_client.post(
            "/demo/api/register",
            data={"full_name": "User Face"},
            files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
            headers=_user_headers(),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["driver_id"] == _USER


def test_bff_user_register_twice_returns_409(demo_bff_client: TestClient) -> None:
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    response = demo_bff_client.post(
        "/demo/api/register",
        data={"full_name": "User Face"},
        files={"image": ("reference.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers=_user_headers(),
    )
    assert response.status_code == 409


def test_bff_verify_returns_face_envelope(demo_bff_client: TestClient) -> None:
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    mock_repo.get_reference_embedding.return_value = _PROBE_EMBEDDING.tolist()
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    image = blank_jpeg_bytes()
    with _patch_verify_vision():
        response = demo_bff_client.post(
            "/demo/api/verify",
            data={"driver_id": "D-BFF"},
            files={"image": ("photo.jpg", image, "image/jpeg")},
            headers=_admin_headers(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["final_result"] == "verified"


def test_bff_user_verify_wrong_driver_id_returns_403(demo_bff_client: TestClient) -> None:
    mock_repo = MagicMock()
    mock_repo.exists.return_value = True
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    response = demo_bff_client.post(
        "/demo/api/verify",
        data={"driver_id": "other_user"},
        files={"image": ("photo.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers=_user_headers(),
    )
    assert response.status_code == 403


def test_bff_user_verify_without_enrollment_returns_403(demo_bff_client: TestClient) -> None:
    mock_repo = MagicMock()
    mock_repo.exists.return_value = False
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    response = demo_bff_client.post(
        "/demo/api/verify",
        files={"image": ("photo.jpg", MINIMAL_JPEG, "image/jpeg")},
        headers=_user_headers(),
    )
    assert response.status_code == 403


def test_bff_rejects_empty_image(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.post(
        "/demo/api/register",
        data={"driver_id": "D-BFF", "full_name": "BFF Test"},
        files={"image": ("empty.jpg", b"", "image/jpeg")},
        headers=_admin_headers(),
    )
    assert response.status_code == 400
