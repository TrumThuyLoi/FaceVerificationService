"""Unit tests for image byte decoding."""

from __future__ import annotations

import numpy as np

from app.utils.image_decode import decode_image_bytes_to_rgb
from tests.conftest import MINIMAL_JPEG, blank_jpeg_bytes


def test_decode_image_bytes_to_rgb_valid_jpeg() -> None:
    image_bytes = blank_jpeg_bytes(width=32, height=24)

    decoded = decode_image_bytes_to_rgb(image_bytes)

    assert decoded is not None
    assert decoded.shape == (24, 32, 3)
    assert decoded.dtype == np.uint8


def test_decode_image_bytes_to_rgb_minimal_jpeg_decodes() -> None:
    decoded = decode_image_bytes_to_rgb(MINIMAL_JPEG)

    assert decoded is not None
    assert decoded.shape == (480, 640, 3)


def test_decode_image_bytes_to_rgb_undecodable_returns_none() -> None:
    from tests.conftest import UNDECODABLE_JPEG

    assert decode_image_bytes_to_rgb(UNDECODABLE_JPEG) is None


def test_decode_image_bytes_to_rgb_empty_returns_none() -> None:
    assert decode_image_bytes_to_rgb(b"") is None
