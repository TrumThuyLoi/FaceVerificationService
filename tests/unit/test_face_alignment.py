"""Unit tests for FaceAlignment service (Phase 5 — 5.1)."""

from __future__ import annotations

import numpy as np
import pytest

from app.services.face_alignment import (
    DEFAULT_ALIGNED_SIZE,
    AlignmentFailedError,
    FaceAlignment,
)
from app.services.face_detector import FaceDetection

SAMPLE_LANDMARKS = np.array(
    [
        [100.0, 120.0],
        [160.0, 118.0],
        [130.0, 160.0],
        [110.0, 195.0],
        [155.0, 193.0],
    ],
    dtype=np.float32,
)


def _sample_image(*, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)


def test_align_returns_112x112_rgb_uint8() -> None:
    service = FaceAlignment()
    aligned = service.align(_sample_image(), SAMPLE_LANDMARKS)

    assert aligned.shape == (DEFAULT_ALIGNED_SIZE, DEFAULT_ALIGNED_SIZE, 3)
    assert aligned.dtype == np.uint8


def test_align_is_deterministic_for_same_input() -> None:
    service = FaceAlignment()
    image = _sample_image()
    first = service.align(image, SAMPLE_LANDMARKS)
    second = service.align(image, SAMPLE_LANDMARKS)

    assert np.array_equal(first, second)


def test_align_face_delegates_to_landmarks() -> None:
    service = FaceAlignment()
    image = _sample_image()
    face = FaceDetection(
        bbox=(80.0, 100.0, 180.0, 220.0),
        confidence=0.99,
        landmarks=SAMPLE_LANDMARKS,
    )

    aligned = service.align_face(image, face)

    assert aligned.shape == (DEFAULT_ALIGNED_SIZE, DEFAULT_ALIGNED_SIZE, 3)
    assert np.array_equal(aligned, service.align(image, SAMPLE_LANDMARKS))


def test_align_supports_custom_output_size() -> None:
    service = FaceAlignment(output_size=224)

    aligned = service.align(_sample_image(), SAMPLE_LANDMARKS)

    assert aligned.shape == (224, 224, 3)
    assert aligned.dtype == np.uint8


def test_align_rejects_invalid_landmark_shape() -> None:
    service = FaceAlignment()

    with pytest.raises(ValueError, match="landmarks"):
        service.align(_sample_image(), np.zeros((3, 2), dtype=np.float32))


def test_align_rejects_non_finite_landmarks() -> None:
    service = FaceAlignment()
    bad = SAMPLE_LANDMARKS.copy()
    bad[0, 0] = np.nan

    with pytest.raises(AlignmentFailedError, match="non-finite"):
        service.align(_sample_image(), bad)


@pytest.mark.parametrize(
    "bad_image",
    [
        np.zeros((64, 64), dtype=np.uint8),
        np.zeros((64, 64, 3), dtype=np.float32),
        "not-an-array",
    ],
)
def test_align_rejects_invalid_image(bad_image: object) -> None:
    service = FaceAlignment()

    with pytest.raises((TypeError, ValueError)):
        service.align(bad_image, SAMPLE_LANDMARKS)  # type: ignore[arg-type]


def test_default_aligned_size_is_112() -> None:
    assert DEFAULT_ALIGNED_SIZE == 112
