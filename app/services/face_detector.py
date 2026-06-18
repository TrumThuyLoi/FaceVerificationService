"""Face detection via InsightFace buffalo_l SCRFD (PLAN Phase 3 — 3.2)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.core.insightface_loader import get_insightface_app
from app.utils.image_padding import (
    DEFAULT_DETECTION_PAD_RATIO,
    pad_rgb_image_border,
    shift_face_detection_coords,
)

logger = logging.getLogger(__name__)


class FaceDetectorNotLoadedError(RuntimeError):
    """Raised when detect is called but InsightFace was not loaded at startup."""


class NoFaceDetectedError(Exception):
    """No face in image — orchestrator maps to API error code NO_FACE_DETECTED."""

    code: str = "NO_FACE_DETECTED"

    def __init__(self, message: str = "No face detected") -> None:
        super().__init__(message)


@dataclass(frozen=True)
class FaceDetection:
    """Single detected face — bbox, landmark keypoints, detector confidence."""

    bbox: tuple[float, float, float, float]
    confidence: float
    landmarks: np.ndarray

    def __post_init__(self) -> None:
        if len(self.bbox) != 4:
            raise ValueError("bbox must contain four coordinates (x1, y1, x2, y2)")
        landmarks = np.asarray(self.landmarks, dtype=np.float32)
        if landmarks.shape != (5, 2):
            raise ValueError("landmarks must have shape (5, 2)")
        object.__setattr__(self, "landmarks", landmarks)


def _parse_insightface_face(raw: dict[str, Any]) -> FaceDetection:
    """Map InsightFace FaceAnalysis output dict to FaceDetection."""
    bbox = tuple(float(v) for v in raw["bbox"])
    return FaceDetection(
        bbox=(bbox[0], bbox[1], bbox[2], bbox[3]),
        confidence=float(raw["det_score"]),
        landmarks=np.asarray(raw["kps"], dtype=np.float32),
    )


def bbox_area(bbox: tuple[float, float, float, float]) -> float:
    """Bounding-box area in pixels (ADR-4: compare faces by area)."""
    x1, y1, x2, y2 = bbox
    return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def select_largest_face(detections: list[FaceDetection]) -> FaceDetection:
    """Pick the face with the largest bbox; tie-break by detector confidence."""
    if not detections:
        raise NoFaceDetectedError()
    return max(detections, key=lambda face: (bbox_area(face.bbox), face.confidence))


class FaceDetector:
    """Run SCRFD detection on RGB images; select largest face for pipeline (ADR-4)."""

    def __init__(
        self,
        insightface_app: Any | None = None,
        *,
        detection_pad_ratio: float = DEFAULT_DETECTION_PAD_RATIO,
    ) -> None:
        self._app = insightface_app if insightface_app is not None else get_insightface_app()
        self._detection_pad_ratio = detection_pad_ratio

    def detect(self, image: np.ndarray) -> list[FaceDetection]:
        """Detect faces in an RGB uint8 image; empty list when no face is found."""
        if self._app is None:
            raise FaceDetectorNotLoadedError(
                "InsightFace detect model is not loaded — check INSIGHTFACE_BUFFALO_L_PATH"
            )
        self._validate_image(image)

        padded, pad_left, pad_top = pad_rgb_image_border(
            image,
            ratio=self._detection_pad_ratio,
        )
        raw_faces = self._app.get(padded)
        detections: list[FaceDetection] = []
        for face in raw_faces:
            parsed = _parse_insightface_face(face)
            bbox, landmarks = shift_face_detection_coords(
                parsed.bbox,
                parsed.landmarks,
                pad_left=pad_left,
                pad_top=pad_top,
            )
            detections.append(
                FaceDetection(bbox=bbox, confidence=parsed.confidence, landmarks=landmarks)
            )
        logger.debug("FaceDetector found %d face(s)", len(detections))
        return detections

    def detect_largest(self, image: np.ndarray) -> FaceDetection:
        """Detect faces and return the one with the largest bounding box."""
        return select_largest_face(self.detect(image))

    @staticmethod
    def _validate_image(image: np.ndarray) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a numpy.ndarray")
        if image.dtype != np.uint8:
            raise ValueError("image must have dtype uint8")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must be an RGB array with shape (H, W, 3)")
