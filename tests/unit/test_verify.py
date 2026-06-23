"""POST /verify — contract tests (docs/API.md, Phase 7 — 7.3, 7.4)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.face_detector import FaceDetection, NoFaceDetectedError
from tests.conftest import MINIMAL_JPEG, blank_jpeg_bytes
from tests.support.face_api_ids import FACE_API_GENERIC_DRIVER_ID

_MOCK_FACE = FaceDetection(
    bbox=(10.0, 10.0, 50.0, 50.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0
_REFERENCE_EMBEDDING = _PROBE_EMBEDDING.tolist()


def _mock_driver_repository(*, exists: bool) -> MagicMock:
    repo = MagicMock()
    repo.exists.return_value = exists
    repo.get_reference_embedding.return_value = _REFERENCE_EMBEDDING if exists else None
    return repo


@pytest.fixture
def client_verify(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, MagicMock, MagicMock]]:
    """Client with mocked DriverRepository (driver exists) and audit capture."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    mock_repo = _mock_driver_repository(exists=True)
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
    with patch("app.api.verify.process_verify_audit_background") as mock_audit:
        yield client, mock_repo, mock_audit
    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()


@pytest.fixture
def client_verify_not_found(
    client: TestClient,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, MagicMock]]:
    """Client with mocked DriverRepository (driver missing) and audit capture."""
    monkeypatch.setenv("API_KEY", api_key)
    get_settings.cache_clear()
    mock_repo = _mock_driver_repository(exists=False)
    client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo
    with patch("app.api.verify.process_verify_audit_background") as mock_audit:
        yield client, mock_audit
    client.app.dependency_overrides.pop(get_driver_repository, None)
    get_settings.cache_clear()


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


def _verify_request(
    client: TestClient,
    *,
    driver_id: str = FACE_API_GENERIC_DRIVER_ID,
    filename: str = "photo.jpg",
    content: bytes = MINIMAL_JPEG,
    content_type: str = "image/jpeg",
    api_key: str | None = "test-api-key",
) -> httpx.Response:
    headers = {"X-API-Key": api_key} if api_key is not None else {}
    return client.post(
        "/verify",
        data={"driver_id": driver_id},
        files={"image": (filename, content, content_type)},
        headers=headers,
    )


def test_verify_verified_envelope(
    client_verify: tuple[TestClient, MagicMock, MagicMock],
) -> None:
    client, mock_repo, mock_audit = client_verify
    image = blank_jpeg_bytes()
    with _patch_verify_vision():
        response = _verify_request(client, content=image)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["error"] is None
    assert body["data"]["driver_id"] == FACE_API_GENERIC_DRIVER_ID
    assert body["data"]["final_result"] == "verified"
    assert body["data"]["live_score"] == 0.93
    assert body["data"]["similarity_score"] == pytest.approx(1.0)
    assert "processing_time_ms" not in body["data"]
    mock_repo.exists.assert_called_once_with(FACE_API_GENERIC_DRIVER_ID)
    mock_repo.get_reference_embedding.assert_called_once_with(FACE_API_GENERIC_DRIVER_ID)
    mock_audit.assert_called_once()
    audit_kwargs = mock_audit.call_args.kwargs
    assert audit_kwargs["final_result"] == "verified"
    assert audit_kwargs["error_code"] is None
    assert audit_kwargs["image_bytes"] == image
    assert audit_kwargs["processing_time_ms"] is not None
    assert audit_kwargs["processing_time_ms"] >= 0


def test_verify_spoof_detected(client_verify: tuple[TestClient, MagicMock, MagicMock]) -> None:
    client, mock_repo, mock_audit = client_verify
    with _patch_verify_vision(live_score=0.12):
        response = _verify_request(client, content=blank_jpeg_bytes())

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}
    assert body["data"]["driver_id"] == FACE_API_GENERIC_DRIVER_ID
    assert body["data"]["final_result"] is None
    assert body["data"]["live_score"] == 0.12
    assert body["data"]["similarity_score"] is None
    mock_repo.get_reference_embedding.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "SPOOF_DETECTED"
    assert mock_audit.call_args.kwargs["processing_time_ms"] is not None
    assert mock_audit.call_args.kwargs["processing_time_ms"] >= 0


def test_verify_no_face_detected(client_verify: tuple[TestClient, MagicMock, MagicMock]) -> None:
    client, mock_repo, mock_audit = client_verify
    with patch(
        "app.services.face_detector.FaceDetector.detect_largest",
        side_effect=NoFaceDetectedError(),
    ):
        response = _verify_request(client, content=blank_jpeg_bytes())

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "NO_FACE_DETECTED", "message": "No face detected"}
    assert body["data"]["driver_id"] == FACE_API_GENERIC_DRIVER_ID
    assert body["data"]["final_result"] is None
    assert body["data"]["similarity_score"] is None
    mock_repo.get_reference_embedding.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "NO_FACE_DETECTED"
    assert mock_audit.call_args.kwargs["processing_time_ms"] is not None
    assert mock_audit.call_args.kwargs["processing_time_ms"] >= 0


def test_verify_unauthorized_without_api_key(
    client_verify: tuple[TestClient, MagicMock, MagicMock],
) -> None:
    client, _mock_repo, mock_audit = client_verify
    response = _verify_request(client, api_key=None)

    assert response.status_code == 401
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "UNAUTHORIZED", "message": "Unauthorized"}
    mock_audit.assert_not_called()


def test_verify_unauthorized_wrong_api_key(
    client_verify: tuple[TestClient, MagicMock, MagicMock],
) -> None:
    client, _mock_repo, mock_audit = client_verify
    response = _verify_request(client, api_key="wrong")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    mock_audit.assert_not_called()


def test_verify_driver_not_found(
    client_verify_not_found: tuple[TestClient, MagicMock],
) -> None:
    client, mock_audit = client_verify_not_found
    image = blank_jpeg_bytes()
    response = _verify_request(
        client,
        driver_id="D999",
        content=image,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"] == {"code": "DRIVER_NOT_FOUND", "message": "Driver not found"}
    assert body["data"]["driver_id"] == "D999"
    assert body["data"]["final_result"] is None
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "DRIVER_NOT_FOUND"
    assert mock_audit.call_args.kwargs["image_bytes"] == image
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0


def test_verify_invalid_image_extension(client_verify: tuple[TestClient, MagicMock, MagicMock]) -> None:
    client, mock_repo, mock_audit = client_verify
    response = _verify_request(
        client,
        filename="photo.txt",
        content=b"not-an-image",
        content_type="text/plain",
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"
    mock_repo.exists.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["error_code"] == "INVALID_IMAGE"
    assert mock_audit.call_args.kwargs.get("image_bytes") is None
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0


def test_verify_invalid_image_empty_file(client_verify: tuple[TestClient, MagicMock, MagicMock]) -> None:
    client, mock_repo, mock_audit = client_verify
    response = _verify_request(client, content=b"")

    assert response.status_code == 200
    assert response.json()["error"]["code"] == "INVALID_IMAGE"
    mock_repo.exists.assert_not_called()
    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["processing_time_ms"] == 0
