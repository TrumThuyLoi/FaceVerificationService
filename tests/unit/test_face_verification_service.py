"""Unit tests for FaceVerificationService (Phase 3 — 3.4, Phase 4 — 4.3, Phase 7 — 7.2)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np

from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.anti_spoofing import AntiSpoofingNotLoadedError
from app.services.face_alignment import AlignmentFailedError
from app.services.face_detector import FaceDetection, FaceDetectorNotLoadedError, NoFaceDetectedError
from app.services.face_embedding import EmbeddingFailedError
from app.services.face_matching_service import MatchOutcome
from app.services.face_verification_service import FaceVerificationService

SAMPLE_IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)
FACE = FaceDetection(
    bbox=(100.0, 80.0, 200.0, 220.0),
    confidence=0.95,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)


def _service(
    *,
    detector: MagicMock | None = None,
    anti_spoofing: MagicMock | None = None,
    alignment: MagicMock | None = None,
    embedding: MagicMock | None = None,
    matching: MagicMock | None = None,
    threshold: float = 0.3,
) -> FaceVerificationService:
    mock_detector = detector if detector is not None else MagicMock()
    if detector is None:
        mock_detector.detect_largest.return_value = FACE
    mock_anti = anti_spoofing if anti_spoofing is not None else MagicMock()
    if anti_spoofing is None:
        mock_anti.score_face.return_value = 0.93
    mock_alignment = alignment if alignment is not None else MagicMock()
    if alignment is None:
        mock_alignment.align_face.return_value = np.zeros((112, 112, 3), dtype=np.uint8)
    mock_embedding = embedding if embedding is not None else MagicMock()
    if embedding is None:
        mock_embedding.embed.return_value = np.ones(EMBEDDING_DIM, dtype=np.float32)
    mock_matching = matching if matching is not None else MagicMock()
    if matching is None:
        mock_matching.match.return_value = MatchOutcome(
            final_result="verified",
            similarity_score=0.88,
        )
    return FaceVerificationService(
        face_detector=mock_detector,
        anti_spoofing=mock_anti,
        face_alignment=mock_alignment,
        face_embedding=mock_embedding,
        face_matching=mock_matching,
        anti_spoof_threshold=threshold,
    )


def _mock_repo(
    *,
    exists: bool = True,
    reference: list[float] | None = None,
) -> MagicMock:
    repo = MagicMock()
    repo.exists.return_value = exists
    repo.get_reference_embedding.return_value = reference if exists else None
    return repo


def test_run_detect_phase_no_face_detected() -> None:
    mock_detector = MagicMock()
    mock_detector.detect_largest.side_effect = NoFaceDetectedError()

    outcome = _service(detector=mock_detector).run_detect_phase(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "NO_FACE_DETECTED", "message": "No face detected"}
    assert outcome.data["driver_id"] == "D001"
    assert outcome.data["final_result"] is None
    assert outcome.processing_time_ms is not None
    assert outcome.processing_time_ms >= 0


def test_run_detect_phase_mock_verified_when_antispoof_passes() -> None:
    outcome = _service().run_detect_phase(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is True
    assert outcome.error is None
    assert outcome.data["final_result"] == "verified"
    assert outcome.data["live_score"] == 0.93
    assert outcome.processing_time_ms is not None


def test_run_detect_phase_spoof_detected_below_threshold() -> None:
    mock_anti = MagicMock()
    mock_anti.score_face.return_value = 0.12

    svc = _service(anti_spoofing=mock_anti)
    with patch.object(svc, "_continue_pipeline") as mock_continue:
        outcome = svc.run_detect_phase(driver_id="D001", image_rgb=SAMPLE_IMAGE)

    mock_continue.assert_not_called()
    assert outcome.success is False
    assert outcome.error == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}
    assert outcome.data["live_score"] == 0.12
    assert outcome.data["similarity_score"] is None


def test_run_detect_phase_skips_detect_when_model_not_loaded() -> None:
    mock_detector = MagicMock()
    mock_detector.detect_largest.side_effect = FaceDetectorNotLoadedError("missing")

    outcome = FaceVerificationService(face_detector=mock_detector).run_detect_phase(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is True
    assert outcome.data["final_result"] == "verified"
    assert outcome.processing_time_ms == 0


def test_run_detect_phase_skips_antispoof_when_model_not_loaded() -> None:
    mock_anti = MagicMock()
    mock_anti.score_face.side_effect = AntiSpoofingNotLoadedError("missing")

    outcome = _service(anti_spoofing=mock_anti).run_detect_phase(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
    )

    assert outcome.success is True
    assert outcome.data["live_score"] == 0.93


def test_verify_driver_not_found_skips_vision_pipeline() -> None:
    mock_detector = MagicMock()
    repo = _mock_repo(exists=False)

    outcome = _service(detector=mock_detector).verify(
        driver_id="D404",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    mock_detector.detect_largest.assert_not_called()
    assert outcome.success is False
    assert outcome.error == {"code": "DRIVER_NOT_FOUND", "message": "Driver not found"}
    assert outcome.processing_time_ms == 0


def test_verify_genuine_match_returns_verified() -> None:
    reference = np.ones(EMBEDDING_DIM, dtype=np.float32).tolist()
    repo = _mock_repo(reference=reference)
    mock_matching = MagicMock()
    mock_matching.match.return_value = MatchOutcome(final_result="verified", similarity_score=0.91)

    outcome = _service(matching=mock_matching).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is True
    assert outcome.error is None
    assert outcome.data["final_result"] == "verified"
    assert outcome.data["similarity_score"] == 0.91
    assert outcome.data["live_score"] == 0.93
    mock_matching.match.assert_called_once()


def test_verify_impostor_returns_not_match() -> None:
    reference = np.ones(EMBEDDING_DIM, dtype=np.float32).tolist()
    repo = _mock_repo(reference=reference)
    mock_matching = MagicMock()
    mock_matching.match.return_value = MatchOutcome(final_result="not_match", similarity_score=0.08)

    outcome = _service(matching=mock_matching).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is True
    assert outcome.data["final_result"] == "not_match"
    assert outcome.data["similarity_score"] == 0.08


def test_verify_spoof_detected() -> None:
    mock_anti = MagicMock()
    mock_anti.score_face.return_value = 0.05
    repo = _mock_repo(reference=[0.0] * EMBEDDING_DIM)

    outcome = _service(anti_spoofing=mock_anti).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}
    assert outcome.data["live_score"] == 0.05
    repo.get_reference_embedding.assert_not_called()


def test_verify_no_face_detected() -> None:
    mock_detector = MagicMock()
    mock_detector.detect_largest.side_effect = NoFaceDetectedError()
    repo = _mock_repo(reference=[0.0] * EMBEDDING_DIM)

    outcome = _service(detector=mock_detector).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "NO_FACE_DETECTED", "message": "No face detected"}
    repo.get_reference_embedding.assert_not_called()


def test_verify_alignment_failed() -> None:
    mock_alignment = MagicMock()
    mock_alignment.align_face.side_effect = AlignmentFailedError()
    repo = _mock_repo(reference=[0.0] * EMBEDDING_DIM)

    outcome = _service(alignment=mock_alignment).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "ALIGNMENT_FAILED", "message": "Face alignment failed"}


def test_verify_embedding_failed() -> None:
    mock_embedding = MagicMock()
    mock_embedding.embed.side_effect = EmbeddingFailedError()
    repo = _mock_repo(reference=[0.0] * EMBEDDING_DIM)

    outcome = _service(embedding=mock_embedding).verify(
        driver_id="D001",
        image_rgb=SAMPLE_IMAGE,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "EMBEDDING_FAILED", "message": "Face embedding failed"}
