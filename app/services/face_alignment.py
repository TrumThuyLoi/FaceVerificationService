"""Face alignment via InsightFace ArcFace norm_crop (PLAN Phase 5 — 5.1)."""

from __future__ import annotations

import logging

import numpy as np
from insightface.utils import face_align

from app.services.face_detector import FaceDetection

logger = logging.getLogger(__name__)

DEFAULT_ALIGNED_SIZE = 112


class AlignmentFailedError(Exception):
    """Raised when landmark-based alignment cannot produce a valid crop."""

    code: str = "ALIGNMENT_FAILED"

    def __init__(self, message: str = "Face alignment failed") -> None:
        super().__init__(message)


class FaceAlignment:
    """Align a detected face to ArcFace 112×112 using five-point landmarks."""

    def __init__(self, *, output_size: int = DEFAULT_ALIGNED_SIZE) -> None:
        if output_size <= 0:
            raise ValueError("output_size must be positive")
        self._output_size = output_size

    def align(self, image: np.ndarray, landmarks: np.ndarray) -> np.ndarray:
        """Return aligned RGB uint8 patch (output_size × output_size × 3)."""
        self._validate_image(image)
        keypoints = self._validate_landmarks(landmarks)

        try:
            aligned = face_align.norm_crop(
                image,
                keypoints,
                image_size=self._output_size,
                mode="arcface",
            )
        except Exception as exc:
            logger.warning("Face alignment failed: %s", exc)
            raise AlignmentFailedError() from exc

        return self._validate_aligned_output(aligned)

    def align_face(self, image: np.ndarray, face: FaceDetection) -> np.ndarray:
        """Align using landmarks from a ``FaceDetection``."""
        return self.align(image, face.landmarks)

    def _validate_aligned_output(self, aligned: np.ndarray) -> np.ndarray:
        expected_shape = (self._output_size, self._output_size, 3)
        if aligned.shape != expected_shape:
            raise AlignmentFailedError(
                f"expected aligned shape {expected_shape}, got {aligned.shape}"
            )
        if aligned.dtype != np.uint8:
            raise AlignmentFailedError(
                f"expected aligned dtype uint8, got {aligned.dtype}"
            )
        return aligned

    @staticmethod
    def _validate_image(image: np.ndarray) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a numpy.ndarray")
        if image.dtype != np.uint8:
            raise ValueError("image must have dtype uint8")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must be an RGB array with shape (H, W, 3)")

    @staticmethod
    def _validate_landmarks(landmarks: np.ndarray) -> np.ndarray:
        keypoints = np.asarray(landmarks, dtype=np.float32)
        if keypoints.shape != (5, 2):
            raise ValueError("landmarks must have shape (5, 2)")
        if not np.isfinite(keypoints).all():
            raise AlignmentFailedError("landmarks contain non-finite values")
        return keypoints
