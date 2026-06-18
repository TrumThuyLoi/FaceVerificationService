"""Unit tests for register audit background persistence."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from app.services.register_audit_service import (
    build_register_audit_fields,
    process_register_audit_background,
    resolve_register_processing_time_ms,
    save_register_audit_log,
    should_upload_register_audit_image,
)

REQUEST_ID = uuid.UUID("66666666-6666-4666-8666-666666666666")


def test_resolve_register_processing_time_ms_pre_check() -> None:
    assert resolve_register_processing_time_ms(error_code="DRIVER_ALREADY_EXISTS") == 0
    assert resolve_register_processing_time_ms(error_code="INVALID_IMAGE") == 0


def test_resolve_register_processing_time_ms_pipeline() -> None:
    assert resolve_register_processing_time_ms(error_code="SPOOF_DETECTED") is None


def test_build_register_audit_fields_success() -> None:
    fields = build_register_audit_fields(
        data={
            "driver_id": "D001",
            "full_name": "Nguyen Van A",
            "reference_image_path": "D001/reference.jpg",
        },
        error=None,
        processing_time_ms=55,
    )

    assert fields == {
        "driver_id": "D001",
        "full_name": "Nguyen Van A",
        "final_result": "registered",
        "error_code": None,
        "processing_time_ms": 55,
    }


def test_build_register_audit_fields_driver_already_exists() -> None:
    fields = build_register_audit_fields(
        data={
            "driver_id": "D001",
            "full_name": "Nguyen Van A",
            "reference_image_path": None,
        },
        error={"code": "DRIVER_ALREADY_EXISTS", "message": "Driver already exists"},
    )

    assert fields["error_code"] == "DRIVER_ALREADY_EXISTS"
    assert fields["final_result"] is None
    assert fields["processing_time_ms"] == 0


def test_should_upload_register_audit_image() -> None:
    assert should_upload_register_audit_image(error_code="INVALID_IMAGE") is False
    assert should_upload_register_audit_image(error_code="DRIVER_ALREADY_EXISTS") is True
    assert should_upload_register_audit_image(error_code=None) is True


@patch("app.services.register_audit_service.save_register_audit_log")
@patch("app.services.register_audit_service.ImageStorageService")
def test_process_register_audit_background_uploads_then_saves(
    mock_storage_cls: MagicMock,
    mock_save: MagicMock,
) -> None:
    mock_storage_cls.return_value.upload_register_audit_image.return_value = (
        f"2026/06/11/{REQUEST_ID}.jpg"
    )

    process_register_audit_background(
        request_id=REQUEST_ID,
        driver_id="D001",
        full_name="Nguyen Van A",
        image_bytes=b"\xff\xd8\xff\xd9",
        content_type="image/jpeg",
        final_result="registered",
    )

    mock_storage_cls.return_value.upload_register_audit_image.assert_called_once()
    mock_save.assert_called_once()
    assert mock_save.call_args.kwargs["input_image_path"] == f"2026/06/11/{REQUEST_ID}.jpg"


@patch("app.services.register_audit_service.save_register_audit_log")
@patch("app.services.register_audit_service.ImageStorageService")
def test_process_register_audit_background_skips_upload_on_invalid_image(
    mock_storage_cls: MagicMock,
    mock_save: MagicMock,
) -> None:
    process_register_audit_background(
        request_id=REQUEST_ID,
        driver_id="D001",
        full_name="Nguyen Van A",
        image_bytes=b"\xff\xd8\xff\xd9",
        error_code="INVALID_IMAGE",
    )

    mock_storage_cls.return_value.upload_register_audit_image.assert_not_called()
    mock_save.assert_called_once()
    assert mock_save.call_args.kwargs["input_image_path"] is None


@patch("app.services.register_audit_service.get_session_factory")
def test_save_register_audit_log_commits(mock_factory: MagicMock) -> None:
    session = MagicMock()
    mock_factory.return_value = MagicMock(return_value=session)

    save_register_audit_log(
        request_id=REQUEST_ID,
        driver_id="D001",
        full_name="Nguyen Van A",
        final_result="registered",
        processing_time_ms=42,
    )

    session.add.assert_called_once()
    session.commit.assert_called_once()
    session.close.assert_called_once()
