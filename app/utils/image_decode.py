"""Decode uploaded image bytes to RGB numpy arrays."""

from __future__ import annotations

import cv2
import numpy as np


def decode_image_bytes_to_rgb(image_bytes: bytes) -> np.ndarray | None:
    """Return RGB uint8 array or ``None`` when bytes are not a decodable image."""
    if not image_bytes:
        return None

    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    image_bgr = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image_bgr is None:
        return None
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
