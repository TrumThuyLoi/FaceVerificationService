"""MAX_IMAGE_SIZE_MB validation (PLAN Phase 9 — 9.3)."""

from __future__ import annotations

import asyncio
from io import BytesIO

import pytest
from starlette.datastructures import UploadFile

from app.utils.image_validation import validate_image_upload
from tests.conftest import MINIMAL_JPEG


def _upload_file(
    content: bytes,
    *,
    filename: str = "photo.jpg",
    content_type: str = "image/jpeg",
) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=BytesIO(content),
        headers={"content-type": content_type},
    )


def test_validate_accepts_jpeg_within_limit() -> None:
    file = _upload_file(MINIMAL_JPEG)
    assert asyncio.run(validate_image_upload(file, max_size_mb=3)) is True


def test_validate_accepts_at_exact_byte_limit() -> None:
    max_bytes = 1 * 1024 * 1024
    file = _upload_file(b"x" * max_bytes)
    assert asyncio.run(validate_image_upload(file, max_size_mb=1)) is True


def test_validate_rejects_one_byte_over_limit() -> None:
    max_bytes = 1 * 1024 * 1024
    file = _upload_file(b"x" * (max_bytes + 1))
    assert asyncio.run(validate_image_upload(file, max_size_mb=1)) is False


def test_validate_rejects_empty_file() -> None:
    file = _upload_file(b"")
    assert asyncio.run(validate_image_upload(file, max_size_mb=3)) is False


def test_validate_rejects_wrong_extension() -> None:
    file = _upload_file(MINIMAL_JPEG, filename="photo.webp", content_type="image/webp")
    assert asyncio.run(validate_image_upload(file, max_size_mb=3)) is False
