"""Mandatory API contract cases V-01–V-10, R-01–R-07, H-*, A-* (docs/TESTING.md §3)."""

from __future__ import annotations

pytest_plugins = ("tests.integration.api_support",)

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Driver
from app.db.session import get_session_factory
from app.services.image_storage_service import ImageStorageService
from tests.integration.api_support import (
    API_KEY,
    FIXTURES,
    _IMPOSTOR_EMBEDDING,
    api_client,
    api_client_no_db,
    delete_drivers,
    delete_minio_object,
    delete_register_audit,
    delete_verify_audit,
    degraded_spoof_jpeg_from_fixture,
    fetch_register_audit,
    fetch_verify_audit,
    fixture_bytes,
    patch_no_face_detect,
    patch_register_vision,
    patch_verify_vision,
    require_ai_stack,
    require_minio,
    settings,
    spoof_threshold_between_live_and_degraded,
)
from tests.support.face_api_ids import FACE_API_GENERIC_DRIVER_ID

pytestmark = pytest.mark.integration


# --- Health (no DB) ---------------------------------------------------------------------------


@pytest.mark.integration_api
def test_h01_health_ok(api_client_no_db: TestClient) -> None:
    response = api_client_no_db.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["status"] == "ok"
    assert body["data"]["device"] == "cpu"


@pytest.mark.integration_api
def test_h02_health_no_api_key_required(api_client_no_db: TestClient) -> None:
    response = api_client_no_db.get("/health")
    assert response.status_code == 200
    assert response.json()["success"] is True


# --- Verify — integration_api (mock AI) -------------------------------------------------------


@pytest.mark.integration_api
def test_v06_driver_not_found(api_client: TestClient) -> None:
    response = api_client.post(
        "/verify",
        data={"driver_id": "D999-API"},
        files={"image": ("photo.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "DRIVER_NOT_FOUND"

    request_id = uuid.UUID(body["request_id"])
    try:
        row = fetch_verify_audit(request_id)
        assert row is not None
        assert row.processing_time_ms == 0
    finally:
        delete_verify_audit(request_id)


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("filename", "content_type", "payload"),
    [
        ("photo.txt", "text/plain", fixture_bytes("invalid/not_a_jpg.txt")),
        ("photo.webp", "image/webp", fixture_bytes("invalid/wrong_format.webp")),
        ("photo.jpg", "image/jpeg", fixture_bytes("invalid/oversize.jpg")),
    ],
    ids=["v07-not-image", "v08-wrong-format", "v09-oversize"],
)
def test_v07_v09_invalid_image(
    api_client: TestClient,
    filename: str,
    content_type: str,
    payload: bytes,
) -> None:
    response = api_client.post(
        "/verify",
        data={"driver_id": FACE_API_GENERIC_DRIVER_ID},
        files={"image": (filename, payload, content_type)},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"

    request_id = uuid.UUID(body["request_id"])
    try:
        row = fetch_verify_audit(request_id)
        assert row is not None
        assert row.input_image_path is None
        assert row.processing_time_ms == 0
    finally:
        delete_verify_audit(request_id)


@pytest.mark.integration_api
def test_v10_verify_unauthorized(api_client_no_db: TestClient) -> None:
    response = api_client_no_db.post(
        "/verify",
        data={"driver_id": FACE_API_GENERIC_DRIVER_ID},
        files={"image": ("photo.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


# --- Register — integration_api (mock AI) -----------------------------------------------------


@pytest.mark.integration_api
def test_r02_driver_already_exists(api_client: TestClient) -> None:
    driver_id = "API-R02"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        with patch_register_vision():
            first = api_client.post(
                "/drivers/register",
                data={"driver_id": driver_id, "full_name": "API R02"},
                files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
                headers={"X-API-Key": API_KEY},
            )
        assert first.status_code == 200
        assert first.json()["success"] is True

        duplicate = api_client.post(
            "/drivers/register",
            data={"driver_id": driver_id, "full_name": "API R02 Again"},
            files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
            headers={"X-API-Key": API_KEY},
        )
        assert duplicate.status_code == 200
        body = duplicate.json()
        assert body["success"] is False
        assert body["error"]["code"] == "DRIVER_ALREADY_EXISTS"

        request_id = uuid.UUID(body["request_id"])
        try:
            row = fetch_register_audit(request_id)
            assert row is not None
            assert row.processing_time_ms == 0
        finally:
            delete_register_audit(request_id)
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
@pytest.mark.parametrize(
    ("filename", "content_type", "payload"),
    [
        ("reference.txt", "text/plain", fixture_bytes("invalid/not_a_jpg.txt")),
        ("reference.webp", "image/webp", fixture_bytes("invalid/wrong_format.webp")),
        ("reference.jpg", "image/jpeg", fixture_bytes("invalid/oversize.jpg")),
    ],
    ids=["r06-not-image", "r06-wrong-format", "r06-oversize"],
)
def test_r06_invalid_image(
    api_client: TestClient,
    filename: str,
    content_type: str,
    payload: bytes,
) -> None:
    response = api_client.post(
        "/drivers/register",
        data={"driver_id": "API-R06", "full_name": "Invalid"},
        files={"image": (filename, payload, content_type)},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INVALID_IMAGE"

    request_id = uuid.UUID(body["request_id"])
    try:
        row = fetch_register_audit(request_id)
        assert row is not None
        assert row.input_image_path is None
        assert row.processing_time_ms == 0
    finally:
        delete_register_audit(request_id)


@pytest.mark.integration_api
def test_r07_register_unauthorized(api_client_no_db: TestClient) -> None:
    response = api_client_no_db.post(
        "/drivers/register",
        data={"driver_id": "API-R07", "full_name": "No Key"},
        files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


# --- Audit — integration_api ------------------------------------------------------------------


@pytest.mark.integration_api
def test_a01_verify_audit_row(api_client: TestClient) -> None:
    driver_id = "API-A01"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        session.add(
            Driver(
                driver_id=driver_id,
                full_name="Audit Verify",
                reference_image_path=f"{driver_id}/reference.jpg",
                reference_embedding=[1.0] + [0.0] * 511,
            )
        )
        session.commit()

        with patch_verify_vision():
            response = api_client.post(
                "/verify",
                data={"driver_id": driver_id},
                files={"image": ("photo.jpg", fixture_bytes("verify_face.jpg"), "image/jpeg")},
                headers={"X-API-Key": API_KEY},
            )
        body = response.json()
        request_id = uuid.UUID(body["request_id"])
        try:
            row = fetch_verify_audit(request_id)
            assert row is not None
            assert row.driver_id == driver_id
        finally:
            delete_verify_audit(request_id)
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_a01_register_audit_row(api_client: TestClient) -> None:
    driver_id = "API-A01R"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        with patch_register_vision():
            response = api_client.post(
                "/drivers/register",
                data={"driver_id": driver_id, "full_name": "Audit Register"},
                files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
                headers={"X-API-Key": API_KEY},
            )
        body = response.json()
        assert body["success"] is True
        request_id = uuid.UUID(body["request_id"])
        try:
            row = fetch_register_audit(request_id)
            assert row is not None
            assert row.driver_id == driver_id
            assert row.final_result == "registered"
        finally:
            delete_register_audit(request_id)
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_a03_driver_not_found_uploads_minio(
    api_client: TestClient,
    settings,
    require_minio: None,
) -> None:
    response = api_client.post(
        "/verify",
        data={"driver_id": "D404-A03"},
        files={"image": ("photo.jpg", fixture_bytes("verify_face.jpg"), "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    body = response.json()
    assert body["error"]["code"] == "DRIVER_NOT_FOUND"
    request_id = uuid.UUID(body["request_id"])

    storage = ImageStorageService(settings)
    try:
        row = fetch_verify_audit(request_id)
        assert row is not None
        assert row.input_image_path is not None
        stat = storage._get_client().stat_object(storage.bucket_verify, row.input_image_path)
        assert stat.size == len(fixture_bytes("verify_face.jpg"))
    finally:
        row = fetch_verify_audit(request_id)
        if row and row.input_image_path:
            delete_minio_object(settings, storage.bucket_verify, row.input_image_path)
        delete_verify_audit(request_id)


# --- AI stack availability — require_ai_stack fixture in api_support.py -----------------------


def _register_driver(api_client: TestClient, *, driver_id: str, image_path: str) -> None:
    response = api_client.post(
        "/drivers/register",
        data={"driver_id": driver_id, "full_name": f"Driver {driver_id}"},
        files={"image": (Path(image_path).name, fixture_bytes(image_path), "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True, body


def _verify(api_client: TestClient, *, driver_id: str, image_path: str) -> dict:
    response = api_client.post(
        "/verify",
        data={"driver_id": driver_id},
        files={"image": (Path(image_path).name, fixture_bytes(image_path), "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 200
    return response.json()


# --- Verify / Register — integration_ai (real models) -----------------------------------------


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_v01_genuine_verified(api_client: TestClient, require_ai_stack: None) -> None:
    driver_id = "API-V01"
    session = get_session_factory()()
    thresholds = get_settings()
    try:
        delete_drivers(session, driver_id)
        _register_driver(api_client, driver_id=driver_id, image_path="genuine/t001_reference.jpg")
        body = _verify(api_client, driver_id=driver_id, image_path="genuine/t001_probe.jpg")
        assert body["success"] is True
        assert body["data"]["final_result"] == "verified"
        assert body["data"]["similarity_score"] >= thresholds.face_match_threshold
        assert body["data"]["live_score"] >= thresholds.anti_spoof_threshold
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_v02_impostor_not_match(api_client: TestClient, require_ai_stack: None) -> None:
    driver_id = "API-V02"
    session = get_session_factory()()
    thresholds = get_settings()
    try:
        delete_drivers(session, driver_id)
        _register_driver(api_client, driver_id=driver_id, image_path="genuine/t001_reference.jpg")
        body = _verify(api_client, driver_id=driver_id, image_path="impostor/t002_as_t001_probe.jpg")
        assert body["success"] is True
        assert body["data"]["final_result"] == "not_match"
        assert body["data"]["similarity_score"] < thresholds.face_match_threshold
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_v03_no_face(api_client: TestClient, require_ai_stack: None) -> None:
    driver_id = "API-V03"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        _register_driver(api_client, driver_id=driver_id, image_path="genuine/t001_reference.jpg")
        body = _verify(api_client, driver_id=driver_id, image_path="no_face/blank_640x480.jpg")
        assert body["success"] is False
        assert body["error"]["code"] == "NO_FACE_DETECTED"
        assert body["data"]["similarity_score"] is None
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_v04_multi_face_does_not_error(api_client: TestClient, require_ai_stack: None) -> None:
    driver_id = "API-V04"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        _register_driver(api_client, driver_id=driver_id, image_path="genuine/t001_reference.jpg")
        body = _verify(api_client, driver_id=driver_id, image_path="multi_face/t001_t002_side_by_side.jpg")
        assert body["success"] in {True, False}
        if body["success"]:
            assert body["data"]["final_result"] in {"verified", "not_match"}
        else:
            assert body["error"]["code"] in {"NO_FACE_DETECTED", "SPOOF_DETECTED", "ALIGNMENT_FAILED", "EMBEDDING_FAILED"}
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_v05_spoof_detected(
    api_client: TestClient,
    require_ai_stack: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver_id = "API-V05"
    reference = "genuine/t001_reference.jpg"
    spoof_bytes = degraded_spoof_jpeg_from_fixture(reference)
    monkeypatch.setenv("API_KEY", API_KEY)

    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        threshold = spoof_threshold_between_live_and_degraded(reference, app=api_client.app)
        monkeypatch.setenv("ANTI_SPOOF_THRESHOLD", str(threshold))
        get_settings.cache_clear()
        _register_driver(api_client, driver_id=driver_id, image_path=reference)
        response = api_client.post(
            "/verify",
            data={"driver_id": driver_id},
            files={"image": ("spoof.jpg", spoof_bytes, "image/jpeg")},
            headers={"X-API-Key": API_KEY},
        )
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "SPOOF_DETECTED"
        assert body["data"]["similarity_score"] is None
        assert body["data"]["live_score"] < threshold
    finally:
        delete_drivers(session, driver_id)
        session.close()
        get_settings.cache_clear()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_r01_register_success(api_client: TestClient, require_ai_stack: None) -> None:
    driver_id = "API-R01"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        response = api_client.post(
            "/drivers/register",
            data={"driver_id": driver_id, "full_name": "Register OK"},
            files={
                "image": (
                    "reference.jpg",
                    fixture_bytes("genuine/t001_reference.jpg"),
                    "image/jpeg",
                )
            },
            headers={"X-API-Key": API_KEY},
        )
        body = response.json()
        assert body["success"] is True
        assert body["data"]["reference_image_path"] == f"{driver_id}/reference.jpg"

        row = session.scalar(select(Driver).where(Driver.driver_id == driver_id))
        assert row is not None
        assert len(row.reference_embedding) == 512
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_r03_register_no_face(api_client: TestClient, require_ai_stack: None) -> None:
    response = api_client.post(
        "/drivers/register",
        data={"driver_id": "API-R03", "full_name": "No Face"},
        files={"image": ("reference.jpg", fixture_bytes("no_face/blank_640x480.jpg"), "image/jpeg")},
        headers={"X-API-Key": API_KEY},
    )
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "NO_FACE_DETECTED"


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_r04_register_multi_face(api_client: TestClient, require_ai_stack: None) -> None:
    """Largest face is processed — success depends on live score on composite image."""
    driver_id = "API-R04"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        response = api_client.post(
            "/drivers/register",
            data={"driver_id": driver_id, "full_name": "Multi Face"},
            files={
                "image": (
                    "reference.jpg",
                    fixture_bytes("multi_face/t001_t002_side_by_side.jpg"),
                    "image/jpeg",
                )
            },
            headers={"X-API-Key": API_KEY},
        )
        body = response.json()
        assert response.status_code == 200
        if body["success"]:
            assert body["data"]["reference_image_path"] == f"{driver_id}/reference.jpg"
        else:
            assert body["error"]["code"] in {"SPOOF_DETECTED", "NO_FACE_DETECTED", "ALIGNMENT_FAILED", "EMBEDDING_FAILED"}
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_ai
@pytest.mark.dataset
def test_r05_register_spoof(
    api_client: TestClient,
    require_ai_stack: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver_id = "API-R05"
    reference = "genuine/t001_reference.jpg"
    spoof_bytes = degraded_spoof_jpeg_from_fixture(reference)
    monkeypatch.setenv("API_KEY", API_KEY)

    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        threshold = spoof_threshold_between_live_and_degraded(reference, app=api_client.app)
        monkeypatch.setenv("ANTI_SPOOF_THRESHOLD", str(threshold))
        get_settings.cache_clear()
        response = api_client.post(
            "/drivers/register",
            data={"driver_id": driver_id, "full_name": "Spoof"},
            files={"image": ("reference.jpg", spoof_bytes, "image/jpeg")},
            headers={"X-API-Key": API_KEY},
        )
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "SPOOF_DETECTED"
    finally:
        delete_drivers(session, driver_id)
        session.close()
        get_settings.cache_clear()


# --- Mocked verify paths covered by audit tests (A-02, A-04) ----------------------------------
# test_v07_v09_invalid_image → A-02; test_v06 → A-04


@pytest.mark.integration_api
def test_v02_not_match_mocked(api_client: TestClient) -> None:
    """V-02 via mock embeddings — integration-api job without fixture PII."""
    driver_id = "API-V02M"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        session.add(
            Driver(
                driver_id=driver_id,
                full_name="Mock Impostor",
                reference_image_path=f"{driver_id}/reference.jpg",
                reference_embedding=[1.0] + [0.0] * 511,
            )
        )
        session.commit()

        with patch_verify_vision(embedding=_IMPOSTOR_EMBEDDING):
            body = _verify(api_client, driver_id=driver_id, image_path="minimal.jpg")
        assert body["success"] is True
        assert body["data"]["final_result"] == "not_match"
        assert body["data"]["similarity_score"] < get_settings().face_match_threshold
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_v03_no_face_mocked(api_client: TestClient) -> None:
    driver_id = "API-V03M"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        session.add(
            Driver(
                driver_id=driver_id,
                full_name="Mock No Face",
                reference_image_path=f"{driver_id}/reference.jpg",
                reference_embedding=[1.0] + [0.0] * 511,
            )
        )
        session.commit()
        with patch_no_face_detect():
            body = _verify(api_client, driver_id=driver_id, image_path="minimal.jpg")
        assert body["success"] is False
        assert body["error"]["code"] == "NO_FACE_DETECTED"
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_v05_spoof_mocked(api_client: TestClient) -> None:
    driver_id = "API-V05M"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        session.add(
            Driver(
                driver_id=driver_id,
                full_name="Mock Spoof",
                reference_image_path=f"{driver_id}/reference.jpg",
                reference_embedding=[1.0] + [0.0] * 511,
            )
        )
        session.commit()
        with patch_verify_vision(live_score=0.05):
            body = _verify(api_client, driver_id=driver_id, image_path="minimal.jpg")
        assert body["success"] is False
        assert body["error"]["code"] == "SPOOF_DETECTED"
        assert body["data"]["similarity_score"] is None
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_r01_register_success_mocked(api_client: TestClient) -> None:
    driver_id = "API-R01M"
    session = get_session_factory()()
    try:
        delete_drivers(session, driver_id)
        with patch_register_vision():
            response = api_client.post(
                "/drivers/register",
                data={"driver_id": driver_id, "full_name": "Mock Register"},
                files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
                headers={"X-API-Key": API_KEY},
            )
        body = response.json()
        assert body["success"] is True
        assert body["data"]["reference_image_path"] == f"{driver_id}/reference.jpg"
        row = session.scalar(select(Driver).where(Driver.driver_id == driver_id))
        assert row is not None
        assert len(row.reference_embedding) == 512
    finally:
        delete_drivers(session, driver_id)
        session.close()


@pytest.mark.integration_api
def test_r03_register_no_face_mocked(api_client: TestClient) -> None:
    with patch_no_face_detect():
        response = api_client.post(
            "/drivers/register",
            data={"driver_id": "API-R03M", "full_name": "No Face"},
            files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
            headers={"X-API-Key": API_KEY},
        )
    assert response.json()["error"]["code"] == "NO_FACE_DETECTED"


@pytest.mark.integration_api
def test_r05_register_spoof_mocked(api_client: TestClient) -> None:
    with patch_register_vision(live_score=0.05):
        response = api_client.post(
            "/drivers/register",
            data={"driver_id": "API-R05M", "full_name": "Spoof"},
            files={"image": ("reference.jpg", fixture_bytes("minimal.jpg"), "image/jpeg")},
            headers={"X-API-Key": API_KEY},
        )
    assert response.json()["error"]["code"] == "SPOOF_DETECTED"
