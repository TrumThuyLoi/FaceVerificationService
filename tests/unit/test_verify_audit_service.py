"""Unit tests for verify audit background persistence."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from app.services.verify_audit_service import (
    build_verify_audit_fields,
    process_verify_audit_background,
    resolve_verify_processing_time_ms,
    save_verify_audit_log,
    should_upload_verify_audit_image,
)

REQUEST_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")


def test_resolve_verify_processing_time_ms_pre_check() -> None:
    assert resolve_verify_processing_time_ms(error_code="DRIVER_NOT_FOUND") == 0
    assert resolve_verify_processing_time_ms(error_code="INVALID_IMAGE") == 0


def test_resolve_verify_processing_time_ms_success_path() -> None:
    assert resolve_verify_processing_time_ms(error_code=None) is None


def test_build_verify_audit_fields_success() -> None:
    fields = build_verify_audit_fields(
        driver_id="D001",
        data={
            "driver_id": "D001",
            "final_result": "verified",
            "live_score": 0.93,
            "similarity_score": 0.71,
        },
        error=None,
    )

    assert fields == {
        "driver_id": "D001",
        "live_score": 0.93,
        "similarity_score": 0.71,
        "final_result": "verified",
        "error_code": None,
        "processing_time_ms": None,
    }


def test_should_upload_verify_audit_image() -> None:
    assert should_upload_verify_audit_image(error_code="INVALID_IMAGE") is False
    assert should_upload_verify_audit_image(error_code="DRIVER_NOT_FOUND") is True
    assert should_upload_verify_audit_image(error_code=None) is True


@patch("app.services.verify_audit_service.save_verify_audit_log")
@patch("app.services.verify_audit_service.ImageStorageService")
def test_process_verify_audit_background_uploads_then_saves(
    mock_storage_cls: MagicMock,
    mock_save: MagicMock,
) -> None:
    mock_storage_cls.return_value.upload_verify_audit_image.return_value = (
        f"2026/06/11/{REQUEST_ID}.jpg"
    )

    process_verify_audit_background(
        request_id=REQUEST_ID,
        driver_id="D001",
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
        final_result="verified",
    )

    mock_storage_cls.return_value.upload_verify_audit_image.assert_called_once()
    mock_save.assert_called_once()
    assert mock_save.call_args.kwargs["input_image_path"] == f"2026/06/11/{REQUEST_ID}.jpg"


@patch("app.services.verify_audit_service.save_verify_audit_log")
@patch("app.services.verify_audit_service.ImageStorageService")
def test_process_verify_audit_background_skips_upload_on_invalid_image(
    mock_storage_cls: MagicMock,
    mock_save: MagicMock,
) -> None:
    process_verify_audit_background(
        request_id=REQUEST_ID,
        driver_id="D001",
        image_bytes=b"\xff\xd8\xff\xd9",
        error_code="INVALID_IMAGE",
    )

    mock_storage_cls.return_value.upload_verify_audit_image.assert_not_called()
    mock_save.assert_called_once()
    assert mock_save.call_args.kwargs["input_image_path"] is None


@patch("app.services.verify_audit_service.save_verify_audit_log")
@patch("app.services.verify_audit_service.ImageStorageService")
def test_process_verify_audit_background_upload_failure_still_saves(
    mock_storage_cls: MagicMock,
    mock_save: MagicMock,
) -> None:
    mock_storage_cls.return_value.upload_verify_audit_image.side_effect = RuntimeError("minio down")

    process_verify_audit_background(
        request_id=REQUEST_ID,
        driver_id="D001",
        image_bytes=b"\xff\xd8\xff\xd9",
        final_result="verified",
    )

    mock_save.assert_called_once()
    assert mock_save.call_args.kwargs["input_image_path"] is None


def test_build_verify_audit_fields_spoof_detected() -> None:
    fields = build_verify_audit_fields(
        driver_id="D001",
        data={
            "driver_id": "D001",
            "final_result": None,
            "live_score": 0.12,
            "similarity_score": None,
        },
        error={"code": "SPOOF_DETECTED", "message": "Spoof detected"},
        processing_time_ms=55,
    )

    assert fields == {
        "driver_id": "D001",
        "live_score": 0.12,
        "similarity_score": None,
        "final_result": None,
        "error_code": "SPOOF_DETECTED",
        "processing_time_ms": 55,
    }


def test_build_verify_audit_fields_no_face_detected() -> None:
    fields = build_verify_audit_fields(
        driver_id="D001",
        data={"driver_id": "D001", "final_result": None, "live_score": None, "similarity_score": None},
        error={"code": "NO_FACE_DETECTED", "message": "No face detected"},
        processing_time_ms=42,
    )

    assert fields["error_code"] == "NO_FACE_DETECTED"
    assert fields["processing_time_ms"] == 42


def test_build_verify_audit_fields_driver_not_found() -> None:
    fields = build_verify_audit_fields(
        driver_id="D999",
        data={"driver_id": "D999", "final_result": None, "live_score": None, "similarity_score": None},
        error={"code": "DRIVER_NOT_FOUND", "message": "Driver not found"},
    )

    assert fields["error_code"] == "DRIVER_NOT_FOUND"
    assert fields["processing_time_ms"] == 0


@patch("app.services.verify_audit_service.get_session_factory")
def test_save_verify_audit_log_commits(mock_factory: MagicMock) -> None:
    session = MagicMock()
    mock_factory.return_value = MagicMock(return_value=session)

    save_verify_audit_log(
        request_id=REQUEST_ID,
        driver_id="D001",
        final_result="verified",
        live_score=0.93,
        similarity_score=0.71,
    )

    session.add.assert_called_once()
    session.commit.assert_called_once()
    session.close.assert_called_once()
