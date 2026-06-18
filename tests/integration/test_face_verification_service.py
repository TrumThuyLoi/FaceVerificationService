"""Integration tests for FaceVerificationService (Phase 7 — 7.2)."""

from __future__ import annotations

from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from app.core.anti_spoof_loader import load_anti_spoof_model, shutdown_anti_spoof_model, warmup_anti_spoof_model
from app.core.config import get_settings
from app.core.insightface_embedder_loader import (
    load_insightface_embedder,
    shutdown_insightface_embedder,
    warmup_insightface_embedder,
)
from app.core.insightface_loader import load_insightface_detect, shutdown_insightface, warmup_insightface_detect
from app.services.anti_spoofing import AntiSpoofing
from app.services.face_alignment import FaceAlignment
from app.services.face_detector import FaceDetector
from app.services.face_embedding import FaceEmbedding
from app.services.face_matching_service import FaceMatchingService
from app.services.face_verification_service import FaceVerificationService
from tests.conftest import VERIFY_FACE_JPEG
from tests.datasets.cfbd import (
    first_identity_with_min_images,
    first_two_distinct_identities,
    is_dataset_available,
    load_rgb_image,
)

pytestmark = [pytest.mark.integration, pytest.mark.dataset]


@pytest.fixture(scope="module")
def require_verify_pipeline_models() -> None:
    if not is_dataset_available():
        pytest.skip(
            "CFBD not found — download from https://osf.io/nb963/overview "
            "and extract to data/CFBD/ or set DATASET_CFBD_PATH"
        )

    shutdown_insightface()
    shutdown_insightface_embedder()
    shutdown_anti_spoof_model()
    settings = get_settings()

    insightface_app = load_insightface_detect(settings)
    if insightface_app is None:
        pytest.skip(
            "InsightFace buffalo_l not available — run: python scripts/fetch_models.py"
        )
    warmup_insightface_detect(insightface_app)

    embedder = load_insightface_embedder(settings)
    if embedder is None:
        shutdown_insightface()
        pytest.skip(
            "InsightFace embedder not available — run: python scripts/fetch_models.py"
        )
    warmup_insightface_embedder(embedder)

    anti_spoof_model = load_anti_spoof_model(settings)
    if anti_spoof_model is None:
        shutdown_insightface()
        shutdown_insightface_embedder()
        pytest.skip(
            "MiniFASNetV2 not available — run: python scripts/fetch_models.py"
        )
    warmup_anti_spoof_model(anti_spoof_model)


@pytest.fixture
def detector(require_verify_pipeline_models: None) -> FaceDetector:
    return FaceDetector()


@pytest.fixture
def anti_spoofing(require_verify_pipeline_models: None) -> AntiSpoofing:
    return AntiSpoofing()


@pytest.fixture
def verification_service(require_verify_pipeline_models: None) -> FaceVerificationService:
    return FaceVerificationService(
        face_detector=FaceDetector(),
        anti_spoofing=AntiSpoofing(),
        face_alignment=FaceAlignment(),
        face_embedding=FaceEmbedding(),
        face_matching=FaceMatchingService(),
    )


@pytest.fixture
def embedding_pipeline(require_verify_pipeline_models: None) -> tuple[FaceDetector, FaceAlignment, FaceEmbedding]:
    return FaceDetector(), FaceAlignment(), FaceEmbedding()


def _mock_repo(
    reference_embedding: list[float] | None = None,
    *,
    exists: bool = True,
) -> MagicMock:
    repo = MagicMock()
    repo.exists.return_value = exists
    repo.get_reference_embedding.return_value = reference_embedding if exists else None
    return repo


def _embed_image(
    pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
    image_path,
) -> list[float]:
    detector, alignment, embedding = pipeline
    image = load_rgb_image(image_path)
    face = detector.detect_largest(image)
    aligned = alignment.align_face(image, face)
    vector = embedding.embed(aligned)
    return vector.tolist()


def _load_verify_face_rgb() -> np.ndarray:
    image_bgr = cv2.imdecode(np.frombuffer(VERIFY_FACE_JPEG, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image_bgr is not None
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)


def _degrade_as_spoof(image_rgb: np.ndarray) -> np.ndarray:
    """Simulate print/screen replay — strong blur + heavy JPEG recompression."""
    blurred = cv2.GaussianBlur(image_rgb, (21, 21), 0)
    ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(blurred, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 15])
    assert ok
    decoded_bgr = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    assert decoded_bgr is not None
    return cv2.cvtColor(decoded_bgr, cv2.COLOR_BGR2RGB)


def test_verify_genuine_same_identity(
    verification_service: FaceVerificationService,
    embedding_pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
) -> None:
    pair = first_identity_with_min_images(min_count=2)
    assert pair is not None

    _identity_key, image_paths = pair
    reference = _embed_image(embedding_pipeline, image_paths[0])
    repo = _mock_repo(reference)

    probe_image = load_rgb_image(image_paths[1])
    outcome = verification_service.verify(
        driver_id="CFBD-GENUINE",
        image_rgb=probe_image,
        driver_repository=repo,
    )

    assert outcome.success is True
    assert outcome.error is None
    assert outcome.data["final_result"] == "verified"
    assert outcome.data["similarity_score"] is not None
    assert outcome.processing_time_ms is not None
    assert outcome.processing_time_ms >= 0


def test_verify_impostor_different_identity(
    verification_service: FaceVerificationService,
    embedding_pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
) -> None:
    pair = first_two_distinct_identities(min_images_each=1)
    assert pair is not None

    (identity_a, path_a), (_identity_b, path_b) = pair
    assert identity_a != _identity_b

    reference = _embed_image(embedding_pipeline, path_a)
    repo = _mock_repo(reference)

    probe_image = load_rgb_image(path_b)
    outcome = verification_service.verify(
        driver_id="CFBD-IMPOSTOR",
        image_rgb=probe_image,
        driver_repository=repo,
    )

    assert outcome.success is True
    assert outcome.error is None
    assert outcome.data["final_result"] == "not_match"
    assert outcome.data["similarity_score"] is not None


def _embed_live_reference(
    pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
    image_rgb: np.ndarray,
) -> list[float]:
    detector, alignment, embedding = pipeline
    face = detector.detect_largest(image_rgb)
    aligned = alignment.align_face(image_rgb, face)
    return embedding.embed(aligned).tolist()


def test_verify_spoof_detected(
    detector: FaceDetector,
    anti_spoofing: AntiSpoofing,
    embedding_pipeline: tuple[FaceDetector, FaceAlignment, FaceEmbedding],
) -> None:
    live_image = _load_verify_face_rgb()
    live_score = anti_spoofing.score_face(live_image, detector.detect_largest(live_image))

    spoof_image = _degrade_as_spoof(live_image)
    spoof_face = detector.detect_largest(spoof_image)
    degraded_score = anti_spoofing.score_face(spoof_image, spoof_face)
    assert live_score > degraded_score

    threshold = (live_score + degraded_score) / 2
    reference = _embed_live_reference(embedding_pipeline, live_image)
    repo = _mock_repo(reference)

    svc = FaceVerificationService(
        face_detector=detector,
        anti_spoofing=anti_spoofing,
        face_alignment=FaceAlignment(),
        face_embedding=FaceEmbedding(),
        face_matching=FaceMatchingService(),
        anti_spoof_threshold=threshold,
    )
    outcome = svc.verify(
        driver_id="D-SPOOF",
        image_rgb=spoof_image,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "SPOOF_DETECTED", "message": "Spoof detected"}
    assert outcome.data["live_score"] == pytest.approx(degraded_score, rel=1e-4)
    repo.get_reference_embedding.assert_not_called()


def test_verify_driver_not_found(verification_service: FaceVerificationService) -> None:
    repo = _mock_repo(exists=False)
    image = _load_verify_face_rgb()

    outcome = verification_service.verify(
        driver_id="D404",
        image_rgb=image,
        driver_repository=repo,
    )

    assert outcome.success is False
    assert outcome.error == {"code": "DRIVER_NOT_FOUND", "message": "Driver not found"}
    assert outcome.processing_time_ms == 0
    repo.get_reference_embedding.assert_not_called()
