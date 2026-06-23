"""Presigned GET URLs for MinIO objects (PLAN 12.5)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.services.image_storage_service import ImageStorageService


def test_presign_get_url_returns_none_for_empty_key() -> None:
    storage = ImageStorageService(
        Settings.model_construct(
            minio_endpoint="http://localhost:9000",
            minio_access_key="key",
            minio_secret_key="secret",
        )
    )
    assert storage.presign_get_url(
        bucket="driver-avatars",
        object_key=None,
        expires_seconds=60,
    ) is None


def test_presign_get_url_delegates_to_minio_client() -> None:
    storage = ImageStorageService(
        Settings.model_construct(
            minio_endpoint="http://localhost:9000",
            minio_access_key="key",
            minio_secret_key="secret",
        )
    )
    mock_client = MagicMock()
    mock_client.presigned_get_object.return_value = "https://minio/presigned"

    with patch.object(storage, "_get_client", return_value=mock_client):
        url = storage.presign_get_url(
            bucket="verify-images",
            object_key="2026/06/19/req.jpg",
            expires_seconds=300,
        )

    assert url == "https://minio/presigned"
    mock_client.presigned_get_object.assert_called_once()


def test_fetch_object_bytes_returns_content() -> None:
    storage = ImageStorageService(
        Settings.model_construct(
            minio_endpoint="http://localhost:9000",
            minio_access_key="key",
            minio_secret_key="secret",
        )
    )
    mock_response = MagicMock()
    mock_response.read.return_value = b"image-data"
    mock_response.headers = {"Content-Type": "image/png"}
    mock_client = MagicMock()
    mock_client.get_object.return_value = mock_response

    with patch.object(storage, "_get_client", return_value=mock_client):
        result = storage.fetch_object_bytes(
            bucket="verify-images",
            object_key="2026/06/19/req.jpg",
        )

    assert result == (b"image-data", "image/png")
    mock_client.get_object.assert_called_once_with(
        "verify-images",
        "2026/06/19/req.jpg",
    )
