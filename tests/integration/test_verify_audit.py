"""Integration tests — POST /verify audit + MinIO verify image upload."""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from unittest.mock import patch

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.db.models import Driver, VerifyRequest
from app.db.repository import DriverRepository
from app.db.session import get_engine, get_session_factory
from app.main import create_app
from app.services.face_detector import FaceDetection
from app.services.image_storage_service import ImageStorageService
from tests.conftest import VERIFY_FACE_JPEG

pytestmark = [pytest.mark.integration, pytest.mark.db]

API_KEY = "test-api-key"
OBJECT_KEY_PATTERN = re.compile(
    r"^\d{4}/\d{2}/\d{2}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$"
)

_MOCK_FACE = FaceDetection(
    bbox=(100.0, 80.0, 200.0, 220.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_PROBE_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_PROBE_EMBEDDING[0] = 1.0
_AUDIT_DRIVER_ID = "D001"


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _verify_requests_table_exists() -> bool:
    return inspect(get_engine()).has_table("verify_requests")


def _minio_available(settings: Settings) -> bool:
    try:
        storage = ImageStorageService(settings)
        client = storage._get_client()
        if not client.bucket_exists(storage.bucket_verify):
            client.make_bucket(storage.bucket_verify)
        return True
    except Exception:
        return False


@pytest.fixture(scope="module")
def require_verify_audit_db() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not _verify_requests_table_exists():
        pytest.skip("verify_requests missing — run alembic upgrade head")


@pytest.fixture(scope="module")
def settings(require_verify_audit_db: None) -> Settings:
    return get_settings()


@pytest.fixture(scope="module")
def require_minio(settings: Settings) -> None:
    if not _minio_available(settings):
        pytest.skip("MinIO unavailable — run docker compose up minio and set MINIO_* in .env")


@pytest.fixture
def client_with_db(require_verify_audit_db: None, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


@pytest.fixture
def seeded_verify_driver(require_verify_audit_db: None) -> list[float]:
    """Insert D001 with reference embedding matching mocked probe vector."""
    reference = _PROBE_EMBEDDING.tolist()
    session = get_session_factory()()
    try:
        session.execute(delete(Driver).where(Driver.driver_id == _AUDIT_DRIVER_ID))
        DriverRepository(session).create(
            driver_id=_AUDIT_DRIVER_ID,
            full_name="Verify Audit Test",
            reference_image_path=f"{_AUDIT_DRIVER_ID}/reference.jpg",
            reference_embedding=reference,
        )
        session.commit()
        yield reference
    finally:
        session.execute(delete(Driver).where(Driver.driver_id == _AUDIT_DRIVER_ID))
        session.commit()
        session.close()


@contextmanager
def _patch_verify_vision(*, live_score: float = 0.93):
    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=_MOCK_FACE,
        ),
        patch(
            "app.services.anti_spoofing.AntiSpoofing.score_face",
            return_value=live_score,
        ),
        patch(
            "app.services.face_alignment.FaceAlignment.align_face",
            return_value=_ALIGNED_FACE,
        ),
        patch(
            "app.services.face_embedding.FaceEmbedding.embed",
            return_value=_PROBE_EMBEDDING.copy(),
        ),
    ):
        yield


def _delete_audit_row(request_id: uuid.UUID) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == request_id))
        session.commit()
    finally:
        session.close()


def _delete_minio_object(settings: Settings, object_key: str) -> None:
    storage = ImageStorageService(settings)
    client = storage._get_client()
    try:
        client.remove_object(storage.bucket_verify, object_key)
    except Exception:
        pass


def _post_verify(client: TestClient, *, driver_id: str, image: bytes = VERIFY_FACE_JPEG) -> dict:
    response = client.post(
        "/verify",
        data={"driver_id": driver_id},
        files={"image": ("photo.jpg", image, "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    return response.json()


def test_verify_success_writes_audit_row(
    client_with_db: TestClient,
    seeded_verify_driver: list[float],
) -> None:
    with _patch_verify_vision():
        body = _post_verify(client_with_db, driver_id=_AUDIT_DRIVER_ID)
    request_id = uuid.UUID(body["request_id"])

    try:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()

        assert row is not None
        assert row.driver_id == _AUDIT_DRIVER_ID
        assert row.final_result == "verified"
        assert row.live_score == 0.93
        assert row.similarity_score == pytest.approx(1.0)
        assert row.error_code is None
        assert row.processing_time_ms is not None
        assert row.processing_time_ms >= 0
    finally:
        _delete_audit_row(request_id)


def test_verify_driver_not_found_writes_audit_row(client_with_db: TestClient) -> None:
    body = _post_verify(client_with_db, driver_id="D999")
    assert body["error"]["code"] == "DRIVER_NOT_FOUND"
    request_id = uuid.UUID(body["request_id"])

    try:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()

        assert row is not None
        assert row.driver_id == "D999"
        assert row.error_code == "DRIVER_NOT_FOUND"
        assert row.processing_time_ms == 0
    finally:
        _delete_audit_row(request_id)


def test_verify_success_uploads_image_to_minio(
    client_with_db: TestClient,
    settings: Settings,
    require_minio: None,
    seeded_verify_driver: list[float],
) -> None:
    with _patch_verify_vision():
        body = _post_verify(client_with_db, driver_id=_AUDIT_DRIVER_ID)
    request_id = uuid.UUID(body["request_id"])

    try:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()

        assert row is not None
        assert row.input_image_path is not None
        assert OBJECT_KEY_PATTERN.match(row.input_image_path)
        assert str(request_id) in row.input_image_path

        storage = ImageStorageService(settings)
        stat = storage._get_client().stat_object(storage.bucket_verify, row.input_image_path)
        assert stat.size == len(VERIFY_FACE_JPEG)
    finally:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()
        if row and row.input_image_path:
            _delete_minio_object(settings, row.input_image_path)
        _delete_audit_row(request_id)


def test_verify_spoof_detected_writes_audit_row(
    client_with_db: TestClient,
    seeded_verify_driver: list[float],
) -> None:
    with _patch_verify_vision(live_score=0.12):
        body = _post_verify(client_with_db, driver_id=_AUDIT_DRIVER_ID)

    assert body["success"] is False
    assert body["error"]["code"] == "SPOOF_DETECTED"
    assert body["data"]["live_score"] == 0.12
    request_id = uuid.UUID(body["request_id"])

    try:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()

        assert row is not None
        assert row.driver_id == "D001"
        assert row.final_result is None
        assert row.live_score == 0.12
        assert row.similarity_score is None
        assert row.error_code == "SPOOF_DETECTED"
        assert row.processing_time_ms is not None
        assert row.processing_time_ms >= 0
    finally:
        _delete_audit_row(request_id)


def test_verify_invalid_image_skips_minio_upload(client_with_db: TestClient) -> None:
    response = client_with_db.post(
        "/verify",
        data={"driver_id": "D001"},
        files={"image": ("photo.txt", b"not-an-image", "text/plain")},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["error"]["code"] == "INVALID_IMAGE"
    request_id = uuid.UUID(body["request_id"])

    try:
        session = get_session_factory()()
        row = session.scalar(
            select(VerifyRequest).where(VerifyRequest.request_id == request_id)
        )
        session.close()

        assert row is not None
        assert row.input_image_path is None
        assert row.processing_time_ms == 0
    finally:
        _delete_audit_row(request_id)
