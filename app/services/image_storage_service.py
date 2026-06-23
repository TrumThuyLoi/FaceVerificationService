"""MinIO image storage — verify/register audit and driver reference."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.parse import urlparse

from minio import Minio

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


def build_verify_audit_object_key(
    request_id: uuid.UUID,
    *,
    at: datetime | None = None,
) -> str:
    """Object key for verify audit images — `{yyyy}/{mm}/{dd}/{request_id}.jpg`."""
    ts = at or datetime.now(timezone.utc)
    return f"{ts:%Y/%m/%d}/{request_id}.jpg"


def build_driver_reference_object_key(driver_id: str) -> str:
    """Object key for driver reference image — `{driver_id}/reference.jpg`."""
    return f"{driver_id}/reference.jpg"


class ImageStorageService:
    """Upload images to MinIO; database stores object keys only (no bucket name)."""

    def __init__(self, settings: Settings | None = None) -> None:
        s = settings or get_settings()
        self.bucket_verify = s.minio_bucket_verify
        self.bucket_register = s.minio_bucket_register
        self.bucket_drivers = s.minio_bucket_drivers
        self._endpoint = s.minio_endpoint
        self._access_key = s.minio_access_key
        self._secret_key = s.minio_secret_key
        self._client: Minio | None = None

    def bucket_for_verify_audit(self) -> str:
        """Audit images from POST /verify → MINIO_BUCKET_VERIFY."""
        return self.bucket_verify

    def bucket_for_register_audit(self) -> str:
        """Audit images from POST /drivers/register → MINIO_BUCKET_REGISTER."""
        return self.bucket_register

    def bucket_for_driver_reference(self) -> str:
        """Reference image on successful register → MINIO_BUCKET_DRIVERS."""
        return self.bucket_drivers

    def _get_client(self) -> Minio:
        """Lazy MinIO client (one per service instance)."""
        if self._client is None:
            parsed = urlparse(self._endpoint)
            if not parsed.netloc:
                raise ValueError(f"Invalid MINIO_ENDPOINT: {self._endpoint!r}")
            self._client = Minio(
                parsed.netloc,
                access_key=self._access_key,
                secret_key=self._secret_key,
                secure=parsed.scheme == "https",
            )
        return self._client

    def upload_verify_audit_image(
        self,
        *,
        request_id: uuid.UUID,
        image_bytes: bytes,
        content_type: str = "image/jpeg",
        uploaded_at: datetime | None = None,
    ) -> str:
        """Upload verify input image to MINIO_BUCKET_VERIFY; return object key for DB."""
        object_key = build_verify_audit_object_key(request_id, at=uploaded_at)
        client = self._get_client()
        client.put_object(
            self.bucket_verify,
            object_key,
            BytesIO(image_bytes),
            length=len(image_bytes),
            content_type=content_type,
        )
        logger.info(
            "Verify audit image uploaded bucket=%s key=%s request_id=%s",
            self.bucket_verify,
            object_key,
            request_id,
        )
        return object_key

    def upload_register_audit_image(
        self,
        *,
        request_id: uuid.UUID,
        image_bytes: bytes,
        content_type: str = "image/jpeg",
        uploaded_at: datetime | None = None,
    ) -> str:
        """Upload register input image to MINIO_BUCKET_REGISTER; return object key for DB."""
        object_key = build_verify_audit_object_key(request_id, at=uploaded_at)
        client = self._get_client()
        client.put_object(
            self.bucket_register,
            object_key,
            BytesIO(image_bytes),
            length=len(image_bytes),
            content_type=content_type,
        )
        logger.info(
            "Register audit image uploaded bucket=%s key=%s request_id=%s",
            self.bucket_register,
            object_key,
            request_id,
        )
        return object_key

    def upload_driver_reference_image(
        self,
        *,
        driver_id: str,
        image_bytes: bytes,
        content_type: str = "image/jpeg",
    ) -> str:
        """Upload reference image to MINIO_BUCKET_DRIVERS; return object key for DB."""
        object_key = build_driver_reference_object_key(driver_id)
        client = self._get_client()
        client.put_object(
            self.bucket_drivers,
            object_key,
            BytesIO(image_bytes),
            length=len(image_bytes),
            content_type=content_type,
        )
        logger.info(
            "Driver reference image uploaded bucket=%s key=%s driver_id=%s",
            self.bucket_drivers,
            object_key,
            driver_id,
        )
        return object_key

    def presign_get_url(
        self,
        *,
        bucket: str,
        object_key: str | None,
        expires_seconds: int,
    ) -> str | None:
        """Return a short-lived GET URL for an object key, or None if unavailable."""
        if not object_key or not object_key.strip():
            return None
        try:
            client = self._get_client()
            return client.presigned_get_object(
                bucket,
                object_key.strip(),
                expires=timedelta(seconds=expires_seconds),
            )
        except Exception:
            logger.exception(
                "Presign failed bucket=%s key=%s",
                bucket,
                object_key,
            )
            return None

    def fetch_object_bytes(
        self,
        *,
        bucket: str,
        object_key: str | None,
    ) -> tuple[bytes, str] | None:
        """Download object bytes for BFF image proxy (browser cannot reach MinIO host)."""
        if not object_key or not object_key.strip():
            return None
        try:
            client = self._get_client()
            response = client.get_object(bucket, object_key.strip())
            try:
                data = response.read()
                content_type = response.headers.get("Content-Type") or "image/jpeg"
                return data, content_type
            finally:
                response.close()
                response.release_conn()
        except Exception:
            logger.exception(
                "MinIO get_object failed bucket=%s key=%s",
                bucket,
                object_key,
            )
            return None

    def delete_object(
        self,
        *,
        bucket: str,
        object_key: str | None,
    ) -> bool:
        """Best-effort MinIO delete; returns True when object was removed."""
        if not object_key or not object_key.strip():
            return False
        try:
            client = self._get_client()
            client.remove_object(bucket, object_key.strip())
            logger.info("Object deleted bucket=%s key=%s", bucket, object_key)
            return True
        except Exception:
            logger.exception(
                "MinIO delete failed bucket=%s key=%s",
                bucket,
                object_key,
            )
            return False
