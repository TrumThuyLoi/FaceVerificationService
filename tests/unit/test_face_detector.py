"""Unit tests for FaceDetector service (Phase 3 — 3.2)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.services.face_detector import (
    FaceDetection,
    FaceDetector,
    FaceDetectorNotLoadedError,
    NoFaceDetectedError,
    _parse_insightface_face,
    bbox_area,
    select_largest_face,
)

SAMPLE_IMAGE = np.zeros((480, 640, 3), dtype=np.uint8)


def _insightface_face(
    *,
    bbox: list[float] | None = None,
    score: float = 0.99,
) -> dict:
    return {
        "bbox": bbox or [100.0, 80.0, 200.0, 220.0],
        "det_score": score,
        "kps": np.array(
            [[120.0, 130.0], [180.0, 128.0], [150.0, 160.0], [125.0, 190.0], [175.0, 188.0]],
            dtype=np.float32,
        ),
    }


def test_parse_insightface_face() -> None:
    detection = _parse_insightface_face(_insightface_face(score=0.87))

    assert detection.bbox == (100.0, 80.0, 200.0, 220.0)
    assert detection.confidence == 0.87
    assert detection.landmarks.shape == (5, 2)


def test_face_detector_returns_all_faces() -> None:
    mock_app = MagicMock()
    mock_app.get.return_value = [
        _insightface_face(bbox=[10.0, 10.0, 50.0, 50.0], score=0.91),
        _insightface_face(bbox=[100.0, 80.0, 200.0, 220.0], score=0.95),
    ]
    detector = FaceDetector(insightface_app=mock_app)

    faces = detector.detect(SAMPLE_IMAGE)

    assert len(faces) == 2
    assert faces[1].confidence == 0.95
    mock_app.get.assert_called_once()
    detect_arg = mock_app.get.call_args.args[0]
    assert detect_arg.shape == SAMPLE_IMAGE.shape


def test_face_detector_optional_border_padding() -> None:
    mock_app = MagicMock()
    mock_app.get.return_value = [
        _insightface_face(bbox=[100.0, 80.0, 200.0, 220.0], score=0.95),
    ]
    detector = FaceDetector(insightface_app=mock_app, detection_pad_ratio=0.5)

    detector.detect_largest(SAMPLE_IMAGE)

    padded_arg = mock_app.get.call_args.args[0]
    assert padded_arg.shape[0] > SAMPLE_IMAGE.shape[0]
    assert padded_arg.shape[1] > SAMPLE_IMAGE.shape[1]


def test_face_detector_empty_when_no_faces() -> None:
    mock_app = MagicMock()
    mock_app.get.return_value = []
    detector = FaceDetector(insightface_app=mock_app)

    assert detector.detect(SAMPLE_IMAGE) == []


def test_face_detector_raises_when_model_not_loaded() -> None:
    with patch("app.services.face_detector.get_insightface_app", return_value=None):
        detector = FaceDetector()
        with pytest.raises(FaceDetectorNotLoadedError):
            detector.detect(SAMPLE_IMAGE)


@pytest.mark.parametrize(
    "bad_image",
    [
        np.zeros((64, 64), dtype=np.uint8),
        np.zeros((64, 64, 3), dtype=np.float32),
        "not-an-array",
    ],
)
def test_face_detector_rejects_invalid_image(bad_image: object) -> None:
    detector = FaceDetector(insightface_app=MagicMock())

    with pytest.raises((TypeError, ValueError)):
        detector.detect(bad_image)  # type: ignore[arg-type]


def test_face_detection_validates_landmark_shape() -> None:
    with pytest.raises(ValueError, match="landmarks"):
        FaceDetection(
            bbox=(0.0, 0.0, 1.0, 1.0),
            confidence=0.5,
            landmarks=np.zeros((3, 2), dtype=np.float32),
        )


def test_bbox_area() -> None:
    assert bbox_area((0.0, 0.0, 10.0, 20.0)) == 200.0
    assert bbox_area((10.0, 10.0, 10.0, 10.0)) == 0.0


def test_select_largest_face_by_bbox_area() -> None:
    small = FaceDetection(
        bbox=(0.0, 0.0, 10.0, 10.0),
        confidence=0.99,
        landmarks=np.zeros((5, 2), dtype=np.float32),
    )
    large = FaceDetection(
        bbox=(0.0, 0.0, 100.0, 140.0),
        confidence=0.50,
        landmarks=np.zeros((5, 2), dtype=np.float32),
    )

    chosen = select_largest_face([small, large])

    assert chosen is large


def test_select_largest_face_tiebreak_by_confidence() -> None:
    low_conf = FaceDetection(
        bbox=(0.0, 0.0, 50.0, 50.0),
        confidence=0.60,
        landmarks=np.zeros((5, 2), dtype=np.float32),
    )
    high_conf = FaceDetection(
        bbox=(0.0, 0.0, 50.0, 50.0),
        confidence=0.95,
        landmarks=np.zeros((5, 2), dtype=np.float32),
    )

    chosen = select_largest_face([low_conf, high_conf])

    assert chosen is high_conf


def test_select_largest_face_raises_when_empty() -> None:
    with pytest.raises(NoFaceDetectedError) as exc_info:
        select_largest_face([])

    assert exc_info.value.code == "NO_FACE_DETECTED"


def test_detect_largest_returns_largest_bbox() -> None:
    mock_app = MagicMock()
    mock_app.get.return_value = [
        _insightface_face(bbox=[10.0, 10.0, 50.0, 50.0], score=0.91),
        _insightface_face(bbox=[100.0, 80.0, 200.0, 220.0], score=0.95),
    ]
    detector = FaceDetector(insightface_app=mock_app)

    face = detector.detect_largest(SAMPLE_IMAGE)

    assert face.bbox == (100.0, 80.0, 200.0, 220.0)
    assert face.confidence == 0.95


def test_detect_shifts_coordinates_from_padded_space() -> None:
    mock_app = MagicMock()
    # SAMPLE_IMAGE 480x640 → pad_left=320, pad_top=240 @ ratio 0.5
    mock_app.get.return_value = [
        _insightface_face(bbox=[420.0, 320.0, 520.0, 460.0], score=0.95),
    ]
    detector = FaceDetector(insightface_app=mock_app, detection_pad_ratio=0.5)

    face = detector.detect_largest(SAMPLE_IMAGE)

    assert face.bbox == (100.0, 80.0, 200.0, 220.0)
    assert face.confidence == 0.95


def test_detect_largest_raises_no_face_detected() -> None:
    mock_app = MagicMock()
    mock_app.get.return_value = []
    detector = FaceDetector(insightface_app=mock_app)

    with pytest.raises(NoFaceDetectedError):
        detector.detect_largest(SAMPLE_IMAGE)
