"""Optional border padding before SCRFD detection (disabled by default)."""

from __future__ import annotations

import cv2
import numpy as np

DEFAULT_DETECTION_PAD_RATIO = 0.0


def pad_rgb_image_border(
    image: np.ndarray,
    *,
    ratio: float = DEFAULT_DETECTION_PAD_RATIO,
    border_type: int = cv2.BORDER_REPLICATE,
) -> tuple[np.ndarray, int, int]:
    """Pad an RGB image on all sides by ``ratio * height/width``.

    Returns ``(padded_image, pad_left, pad_top)`` for mapping detections back
    to the original image coordinates.
    """
    if ratio <= 0:
        return image, 0, 0

    height, width = image.shape[:2]
    pad_top = int(round(height * ratio))
    pad_bottom = pad_top
    pad_left = int(round(width * ratio))
    pad_right = pad_left

    padded = cv2.copyMakeBorder(
        image,
        pad_top,
        pad_bottom,
        pad_left,
        pad_right,
        border_type,
    )
    return padded, pad_left, pad_top


def shift_face_detection_coords(
    bbox: tuple[float, float, float, float],
    landmarks: np.ndarray,
    *,
    pad_left: int,
    pad_top: int,
) -> tuple[tuple[float, float, float, float], np.ndarray]:
    """Map bbox and landmarks from padded image space to original image space."""
    x1, y1, x2, y2 = bbox
    shifted_bbox = (
        x1 - pad_left,
        y1 - pad_top,
        x2 - pad_left,
        y2 - pad_top,
    )
    shifted_landmarks = landmarks.copy()
    shifted_landmarks[:, 0] -= pad_left
    shifted_landmarks[:, 1] -= pad_top
    return shifted_bbox, shifted_landmarks
