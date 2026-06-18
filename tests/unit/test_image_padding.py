"""Unit tests for optional detection border padding."""

from __future__ import annotations

import numpy as np

from app.utils.image_padding import (
    DEFAULT_DETECTION_PAD_RATIO,
    pad_rgb_image_border,
    shift_face_detection_coords,
)


def test_default_detection_pad_ratio_is_zero() -> None:
    assert DEFAULT_DETECTION_PAD_RATIO == 0.0


def test_pad_rgb_image_border_default_ratio_is_noop() -> None:
    image = np.arange(12, dtype=np.uint8).reshape(2, 2, 3)

    padded, pad_left, pad_top = pad_rgb_image_border(image)

    assert pad_left == 0
    assert pad_top == 0
    assert padded is image


def test_pad_rgb_image_border_explicit_ratio() -> None:
    image = np.arange(12, dtype=np.uint8).reshape(2, 2, 3)

    padded, pad_left, pad_top = pad_rgb_image_border(image, ratio=0.5)

    assert pad_left == 1
    assert pad_top == 1
    assert padded.shape == (4, 4, 3)
    assert padded[1, 1].tolist() == image[0, 0].tolist()
    assert padded[0, 0].tolist() == image[0, 0].tolist()


def test_pad_rgb_image_border_zero_ratio_returns_original() -> None:
    image = np.zeros((10, 20, 3), dtype=np.uint8)

    padded, pad_left, pad_top = pad_rgb_image_border(image, ratio=0)

    assert pad_left == 0
    assert pad_top == 0
    assert padded is image


def test_shift_face_detection_coords() -> None:
    bbox = (110.0, 80.0, 210.0, 220.0)
    landmarks = np.array([[120.0, 130.0], [180.0, 128.0]], dtype=np.float32)

    shifted_bbox, shifted_landmarks = shift_face_detection_coords(
        bbox,
        landmarks,
        pad_left=10,
        pad_top=20,
    )

    assert shifted_bbox == (100.0, 60.0, 200.0, 200.0)
    assert shifted_landmarks[0].tolist() == [110.0, 110.0]
