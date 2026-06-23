"""Shared signup mocks for demo integration tests (PLAN 12.4b / 12.7)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator
from unittest.mock import patch

import numpy as np

from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.services.driver_registration_service import RegisterOutcome
from app.services.face_detector import FaceDetection

_MOCK_FACE = FaceDetection(
    bbox=(10.0, 10.0, 50.0, 50.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0


def register_outcome(
    *,
    driver_id: str,
    full_name: str,
    success: bool = True,
) -> RegisterOutcome:
    if success:
        return RegisterOutcome(
            success=True,
            data={
                "driver_id": driver_id,
                "full_name": full_name,
                "reference_image_path": f"{driver_id}/reference.jpg",
            },
            error=None,
            processing_time_ms=15,
            embedding=_PROBE_EMBEDDING.tolist(),
        )
    return RegisterOutcome(
        success=False,
        data={"driver_id": driver_id, "full_name": full_name},
        error={"code": "NO_FACE_DETECTED", "message": "No face detected"},
        processing_time_ms=8,
        embedding=None,
    )


@contextmanager
def patch_signup_face_pipeline(
    *,
    driver_id: str,
    full_name: str,
    success: bool = True,
) -> Iterator[RegisterOutcome]:
    """Patch DriverRegistrationService for signup/BFF register integration tests."""
    outcome = register_outcome(driver_id=driver_id, full_name=full_name, success=success)
    with (
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.register",
            return_value=outcome,
        ),
        patch(
            "app.services.driver_registration_service.DriverRegistrationService.persist_registration",
            return_value=outcome,
        ),
    ):
        yield outcome


@contextmanager
def patch_verify_vision_pipeline() -> Iterator[None]:
    """Patch detect → anti-spoof → align → embed for BFF verify tests."""
    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=_MOCK_FACE,
        ),
        patch(
            "app.services.anti_spoofing.AntiSpoofing.score_face",
            return_value=0.93,
        ),
        patch(
            "app.services.face_alignment.FaceAlignment.align_face",
            return_value=np.zeros((112, 112, 3), dtype=np.uint8),
        ),
        patch(
            "app.services.face_embedding.FaceEmbedding.embed",
            return_value=_PROBE_EMBEDDING.copy(),
        ),
    ):
        yield None


def probe_embedding() -> np.ndarray:
    return _PROBE_EMBEDDING.copy()
