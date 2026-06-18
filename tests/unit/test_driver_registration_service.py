"""Unit tests for DriverRegistrationService (Phase 6 — 6.3)."""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pytest

from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.anti_spoofing import AntiSpoofingNotLoadedError
from app.services.driver_registration_service import DriverRegistrationService
from app.services.face_alignment import AlignmentFailedError
from app.services.face_detector import FaceDetection, FaceDetectorNotLoadedError, NoFaceDetectedError
from app.services.face_embedding import EmbeddingFailedError, FaceEmbeddingNotLoadedError

SAMPLE_IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
FACE = FaceDetection(
    bbox=(100.0, 80.0, 200.0, 220.0),
    confidence=0.95,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
ALIGNED = np.zeros((112, 112, 3), dtype=np.uint8)
EMBEDDING = np.array([1.0] + [0.0] * (EMBEDDING_DIM - 1), dtype=np.float32)


def _service(
    *,
    detector: MagicMock | None = None,
    anti_spoofing: MagicMock | None = None,
    face_alignment: MagicMock | None = None,
    face_embedding: MagicMock | None = None,
    threshold: float = 0.3,
) -> DriverRegistrationService:
    mock_detector = detector if detector is not None else MagicMock()
    if detector is None:
        mock_detector.detect_largest.return_value = FACE

    mock_anti = anti_spoofing if anti_spoofing is not None else MagicMock()
    if anti_spoofing is None:
        mock_anti.score_face.return_value = 0.93

    mock_align = face_alignment if face_alignment is not None else MagicMock()
    if face_alignment is None:
        mock_align.align_face.return_value = ALIGNED

    mock_embed = face_embedding if face_embedding is not None else MagicMock()
    if face_embedding is None:
        mock_embed.embed.return_value = EMBEDDING

    return DriverRegistrationService(
        face_detector=mock_detector,
        anti_spoofing=mock_anti,
        face_alignment=mock_align,
        face_embedding=mock_embed,
        anti_spoof_threshold=threshold,
    )


def test_register_success_returns_normalized_embedding() -> None:
    outcome = _service().register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is True
    assert outcome.error is None
    assert outcome.data == {
        "driver_id": "D001",
        "full_name": "Nguyen Van A",
        "reference_image_path": "D001/reference.jpg",
    }
    assert outcome.embedding is not None
    assert len(outcome.embedding) == EMBEDDING_DIM
    assert np.isclose(float(np.linalg.norm(np.asarray(outcome.embedding))), 1.0, atol=1e-6)
    assert outcome.processing_time_ms is not None
    assert outcome.processing_time_ms >= 0


def test_register_no_face_detected() -> None:
    mock_detector = MagicMock()
    mock_detector.detect_largest.side_effect = NoFaceDetectedError()

    outcome = _service(detector=mock_detector).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "NO_FACE_DETECTED", "message": "No face detected"}
    assert outcome.embedding is None


def test_register_spoof_detected_below_threshold() -> None:
    mock_anti = MagicMock()
    mock_anti.score_face.return_value = 0.12
    mock_align = MagicMock()
    mock_embed = MagicMock()

    outcome = _service(
        anti_spoofing=mock_anti,
        face_alignment=mock_align,
        face_embedding=mock_embed,
    ).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    mock_align.align_face.assert_not_called()
    mock_embed.embed.assert_not_called()
    assert outcome.success is False
    assert outcome.error == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}


def test_register_alignment_failed() -> None:
    mock_align = MagicMock()
    mock_align.align_face.side_effect = AlignmentFailedError()
    mock_embed = MagicMock()

    outcome = _service(face_alignment=mock_align, face_embedding=mock_embed).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    mock_embed.embed.assert_not_called()
    assert outcome.success is False
    assert outcome.error == {"code": "ALIGNMENT_FAILED", "message": "Face alignment failed"}


@pytest.mark.parametrize(
    "embed_side_effect",
    [
        EmbeddingFailedError(),
        FaceEmbeddingNotLoadedError("missing"),
    ],
)
def test_register_embedding_failed(embed_side_effect: Exception) -> None:
    mock_embed = MagicMock()
    mock_embed.embed.side_effect = embed_side_effect

    outcome = _service(face_embedding=mock_embed).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "EMBEDDING_FAILED", "message": "Face embedding failed"}


def test_register_detector_not_loaded_returns_no_face() -> None:
    mock_detector = MagicMock()
    mock_detector.detect_largest.side_effect = FaceDetectorNotLoadedError("missing")

    outcome = DriverRegistrationService(face_detector=mock_detector).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "NO_FACE_DETECTED", "message": "No face detected"}
    assert outcome.processing_time_ms == 0


def test_register_skips_antispoof_when_model_not_loaded() -> None:
    mock_anti = MagicMock()
    mock_anti.score_face.side_effect = AntiSpoofingNotLoadedError("missing")

    outcome = _service(anti_spoofing=mock_anti).register(
        driver_id="D001",
        full_name="Nguyen Van A",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is True
    assert outcome.embedding is not None


def _success_outcome():
    from app.services.driver_registration_service import RegisterOutcome

    return RegisterOutcome(
        success=True,
        data={
            "driver_id": "D001",
            "full_name": "Nguyen Van A",
            "reference_image_path": "D001/reference.jpg",
        },
        error=None,
        processing_time_ms=42,
        embedding=[1.0] + [0.0] * (EMBEDDING_DIM - 1),
    )


def test_persist_registration_uploads_and_creates_driver() -> None:
    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.return_value = "D001/reference.jpg"

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
    )

    assert result.success is True
    assert result.data["reference_image_path"] == "D001/reference.jpg"
    mock_storage.upload_driver_reference_image.assert_called_once_with(
        driver_id="D001",
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
    )
    mock_repo.create.assert_called_once_with(
        driver_id="D001",
        full_name="Nguyen Van A",
        reference_image_path="D001/reference.jpg",
        reference_embedding=outcome.embedding,
    )


def test_persist_registration_minio_failure_returns_internal_error() -> None:
    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.side_effect = RuntimeError("minio down")

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
    )

    assert result.success is False
    assert result.error == {"code": "INTERNAL_ERROR", "message": "Internal error"}
    assert result.data == {
        "driver_id": "D001",
        "full_name": "Nguyen Van A",
        "reference_image_path": None,
    }
    mock_repo.create.assert_not_called()


def test_persist_registration_db_failure_returns_database_error() -> None:
    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_repo.create.side_effect = RuntimeError("db down")
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.return_value = "D001/reference.jpg"

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
    )

    assert result.success is False
    assert result.error == {"code": "DATABASE_ERROR", "message": "Database error"}
    mock_storage.upload_driver_reference_image.assert_called_once()


def _success_outcome() -> "RegisterOutcome":
    from app.services.driver_registration_service import RegisterOutcome

    return RegisterOutcome(
        success=True,
        data={
            "driver_id": "D001",
            "full_name": "Nguyen Van A",
            "reference_image_path": "D001/reference.jpg",
        },
        error=None,
        processing_time_ms=42,
        embedding=[1.0] + [0.0] * (EMBEDDING_DIM - 1),
    )


def test_persist_registration_uploads_and_creates_driver() -> None:
    from app.services.driver_registration_service import RegisterOutcome

    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.return_value = "D001/reference.jpg"

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
    )

    assert result.success is True
    assert result.data["reference_image_path"] == "D001/reference.jpg"
    mock_storage.upload_driver_reference_image.assert_called_once_with(
        driver_id="D001",
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
    )
    mock_repo.create.assert_called_once_with(
        driver_id="D001",
        full_name="Nguyen Van A",
        reference_image_path="D001/reference.jpg",
        reference_embedding=outcome.embedding,
    )


def test_persist_registration_minio_failure_returns_internal_error() -> None:
    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.side_effect = RuntimeError("minio down")

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
    )

    assert result.success is False
    assert result.error == {"code": "INTERNAL_ERROR", "message": "Internal error"}
    assert result.data == {
        "driver_id": "D001",
        "full_name": "Nguyen Van A",
        "reference_image_path": None,
    }
    mock_repo.create.assert_not_called()


def test_persist_registration_db_failure_returns_database_error() -> None:
    outcome = _success_outcome()
    mock_repo = MagicMock()
    mock_repo.create.side_effect = RuntimeError("db down")
    mock_storage = MagicMock()
    mock_storage.upload_driver_reference_image.return_value = "D001/reference.jpg"

    result = _service().persist_registration(
        outcome,
        driver_repository=mock_repo,
        image_storage=mock_storage,
        image_bytes=b"\xff\xd8\xff\xd9",
    )

    assert result.success is False
    assert result.error == {"code": "DATABASE_ERROR", "message": "Database error"}
    mock_storage.upload_driver_reference_image.assert_called_once()
