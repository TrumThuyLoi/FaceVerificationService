"""Shared helpers for integration API contract tests (docs/TESTING.md §3)."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from collections.abc import Iterator

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.insightface_embedder_loader import EMBEDDING_DIM
from app.db.models import Driver, RegisterRequest, VerifyRequest
from app.db.session import get_engine, get_session_factory
from app.main import create_app
from app.services.face_detector import FaceDetection, NoFaceDetectedError
from app.services.image_storage_service import ImageStorageService

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "images"
API_KEY = "test-api-key"

MOCK_FACE = FaceDetection(
    bbox=(100.0, 80.0, 200.0, 220.0),
    confidence=0.99,
    landmarks=np.zeros((5, 2), dtype=np.float32),
)
_ALIGNED_FACE = np.zeros((112, 112, 3), dtype=np.uint8)
_MOCK_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_MOCK_EMBEDDING[0] = 1.0
_IMPOSTOR_EMBEDDING = np.zeros(EMBEDDING_DIM, dtype=np.float32)
_IMPOSTOR_EMBEDDING[1] = 1.0


def fixture_bytes(relative: str) -> bytes:
    return (FIXTURES / relative).read_bytes()


def degraded_spoof_jpeg_from_fixture(relative: str) -> bytes:
    """Synthetic print/screen replay for anti-spoof regression."""
    import cv2

    image_bgr = cv2.imdecode(np.frombuffer(fixture_bytes(relative), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image_bgr is not None
    image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    blurred = cv2.GaussianBlur(image_rgb, (21, 21), 0)
    ok, encoded = cv2.imencode(
        ".jpg",
        cv2.cvtColor(blurred, cv2.COLOR_RGB2BGR),
        [int(cv2.IMWRITE_JPEG_QUALITY), 15],
    )
    assert ok
    return encoded.tobytes()


def _ai_stack_available() -> bool:
    cfg = get_settings()
    buffalo = cfg.insightface_buffalo_l_path
    anti_spoof = cfg.anti_spoof_model_path.replace("/app/", f"{REPO_ROOT}/") if cfg.anti_spoof_model_path.startswith("/app/") else cfg.anti_spoof_model_path
    return (
        FIXTURES.joinpath("genuine/t001_reference.jpg").is_file()
        and Path(buffalo).is_dir()
        and Path(anti_spoof).is_file()
    )


def spoof_threshold_between_live_and_degraded(reference_relative: str, *, app) -> float:
    """Return ANTI_SPOOF_THRESHOLD strictly between live and degraded scores."""
    import cv2

    from app.services.anti_spoofing import AntiSpoofing
    from app.services.face_detector import FaceDetector

    image_bgr = cv2.imdecode(
        np.frombuffer(fixture_bytes(reference_relative), dtype=np.uint8),
        cv2.IMREAD_COLOR,
    )
    assert image_bgr is not None
    image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    degraded_rgb = cv2.cvtColor(
        cv2.imdecode(np.frombuffer(degraded_spoof_jpeg_from_fixture(reference_relative), np.uint8), cv2.IMREAD_COLOR),
        cv2.COLOR_BGR2RGB,
    )

    detector = FaceDetector(insightface_app=getattr(app.state, "insightface_app", None))
    anti_spoof = AntiSpoofing(model=getattr(app.state, "anti_spoof_model", None))
    live_face = detector.detect_largest(image_rgb)
    spoof_face = detector.detect_largest(degraded_rgb)
    live_score = anti_spoof.score_face(image_rgb, live_face)
    degraded_score = anti_spoof.score_face(degraded_rgb, spoof_face)
    assert live_score > degraded_score
    return (live_score + degraded_score) / 2


def postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def audit_tables_exist() -> bool:
    inspector = inspect(get_engine())
    return inspector.has_table("drivers") and inspector.has_table("verify_requests")


def minio_available(settings: Settings) -> bool:
    try:
        storage = ImageStorageService(settings)
        client = storage._get_client()
        for bucket in (storage.bucket_verify, storage.bucket_register, storage.bucket_drivers):
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket)
        return True
    except Exception:
        return False


def delete_drivers(session: Session, *driver_ids: str) -> None:
    """Delete driver rows only — face API contract tests (not demo_users sync)."""
    if not driver_ids:
        return
    session.execute(delete(Driver).where(Driver.driver_id.in_(driver_ids)))
    session.commit()


def purge_demo_pairs(session: Session, *driver_ids: str) -> None:
    """Delete demo_users + drivers + audit for each id (demo flow cleanup)."""
    from app.demo.pair_sync import purge_demo_pair

    settings = get_settings()
    for driver_id in driver_ids:
        purge_demo_pair(session, driver_id, settings=settings)


def delete_verify_audit(request_id: uuid.UUID) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(VerifyRequest).where(VerifyRequest.request_id == request_id))
        session.commit()
    finally:
        session.close()


def delete_register_audit(request_id: uuid.UUID) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(RegisterRequest).where(RegisterRequest.request_id == request_id))
        session.commit()
    finally:
        session.close()


def fetch_verify_audit(request_id: uuid.UUID) -> VerifyRequest | None:
    session = get_session_factory()()
    try:
        return session.scalar(select(VerifyRequest).where(VerifyRequest.request_id == request_id))
    finally:
        session.close()


def fetch_register_audit(request_id: uuid.UUID) -> RegisterRequest | None:
    session = get_session_factory()()
    try:
        return session.scalar(select(RegisterRequest).where(RegisterRequest.request_id == request_id))
    finally:
        session.close()


def delete_minio_object(settings: Settings, bucket: str, object_key: str) -> None:
    try:
        ImageStorageService(settings)._get_client().remove_object(bucket, object_key)
    except Exception:
        pass


@contextmanager
def patch_verify_vision(*, live_score: float = 0.93, embedding: np.ndarray | None = None):
    vector = _MOCK_EMBEDDING.copy() if embedding is None else embedding.copy()
    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=MOCK_FACE,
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
            return_value=vector,
        ),
    ):
        yield


@contextmanager
def patch_register_vision(*, live_score: float = 0.93):
    with (
        patch(
            "app.services.face_detector.FaceDetector.detect_largest",
            return_value=MOCK_FACE,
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
            return_value=_MOCK_EMBEDDING.copy(),
        ),
    ):
        yield


@contextmanager
def patch_no_face_detect():
    with patch(
        "app.services.face_detector.FaceDetector.detect_largest",
        side_effect=NoFaceDetectedError(),
    ):
        yield


@pytest.fixture(scope="module")
def require_api_db() -> None:
    if not postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not audit_tables_exist():
        pytest.skip("Audit tables missing — run alembic upgrade head")


@pytest.fixture(scope="module")
def settings(require_api_db: None) -> Settings:
    return get_settings()


@pytest.fixture(scope="module")
def require_minio(settings: Settings) -> None:
    if not minio_available(settings):
        pytest.skip("MinIO unavailable — run docker compose up minio and ./scripts/init-minio.sh")


@pytest.fixture(scope="module")
def require_ai_stack() -> None:
    if not _ai_stack_available():
        pytest.skip("AI models or genuine fixtures missing — run fetch_models.py")


@pytest.fixture(scope="module")
def _shared_api_client() -> Iterator[TestClient]:
    """One FastAPI lifespan per integration API module — avoids duplicate model loads."""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("API_KEY", API_KEY)
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def api_client(_shared_api_client: TestClient, require_api_db: None) -> TestClient:
    return _shared_api_client


@pytest.fixture(scope="module")
def api_client_no_db(_shared_api_client: TestClient) -> TestClient:
    return _shared_api_client
