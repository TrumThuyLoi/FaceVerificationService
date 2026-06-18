"""Unit tests for ImageStorageService verify audit upload."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.services.image_storage_service import (
    ImageStorageService,
    build_driver_reference_object_key,
    build_verify_audit_object_key,
)

REQUEST_ID = uuid.UUID("55555555-5555-4555-8555-555555555555")
UPLOADED_AT = datetime(2026, 6, 11, 12, 0, 0, tzinfo=timezone.utc)


def test_build_verify_audit_object_key() -> None:
    key = build_verify_audit_object_key(REQUEST_ID, at=UPLOADED_AT)
    assert key == f"2026/06/11/{REQUEST_ID}.jpg"


def test_build_driver_reference_object_key() -> None:
    assert build_driver_reference_object_key("D001") == "D001/reference.jpg"


def test_upload_driver_reference_image_puts_object() -> None:
    settings = Settings(
        minio_endpoint="http://localhost:9000",
        minio_access_key="key",
        minio_secret_key="secret",
        minio_bucket_drivers="driver-images",
    )
    service = ImageStorageService(settings)
    mock_client = MagicMock()
    service._client = mock_client

    image_bytes = b"\xff\xd8\xff\xd9"
    key = service.upload_driver_reference_image(
        driver_id="D001",
        image_bytes=image_bytes,
        content_type="image/jpeg",
    )

    assert key == "D001/reference.jpg"
    mock_client.put_object.assert_called_once()
    call = mock_client.put_object.call_args
    assert call.args[0] == service.bucket_drivers
    assert call.args[1] == "D001/reference.jpg"
    assert isinstance(call.args[2], BytesIO)
    assert call.kwargs["length"] == len(image_bytes)
    assert call.kwargs["content_type"] == "image/jpeg"


def test_upload_verify_audit_image_puts_object() -> None:
    settings = Settings(
        minio_endpoint="http://localhost:9000",
        minio_access_key="key",
        minio_secret_key="secret",
        minio_bucket_verify="verify-images",
    )
    service = ImageStorageService(settings)
    mock_client = MagicMock()
    service._client = mock_client

    image_bytes = b"\xff\xd8\xff\xd9"
    key = service.upload_verify_audit_image(
        request_id=REQUEST_ID,
        image_bytes=image_bytes,
        content_type="image/jpeg",
        uploaded_at=UPLOADED_AT,
    )

    assert key == f"2026/06/11/{REQUEST_ID}.jpg"
    mock_client.put_object.assert_called_once()
    call = mock_client.put_object.call_args
    assert call.args[0] == "verify-images"
    assert call.args[1] == key
    assert isinstance(call.args[2], BytesIO)
    assert call.kwargs["length"] == len(image_bytes)
    assert call.kwargs["content_type"] == "image/jpeg"


def test_upload_register_audit_image_puts_object() -> None:
    settings = Settings(
        minio_endpoint="http://localhost:9000",
        minio_access_key="key",
        minio_secret_key="secret",
        minio_bucket_register="register-images",
    )
    service = ImageStorageService(settings)
    mock_client = MagicMock()
    service._client = mock_client

    image_bytes = b"\xff\xd8\xff\xd9"
    key = service.upload_register_audit_image(
        request_id=REQUEST_ID,
        image_bytes=image_bytes,
        content_type="image/jpeg",
        uploaded_at=UPLOADED_AT,
    )

    assert key == f"2026/06/11/{REQUEST_ID}.jpg"
    mock_client.put_object.assert_called_once()
    call = mock_client.put_object.call_args
    assert call.args[0] == service.bucket_register
    assert call.args[1] == key
