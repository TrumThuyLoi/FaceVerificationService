"""Async audit persistence for POST /drivers/register (PLAN Phase 6 — 6.5)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from app.db.repository import RegisterRequestRepository
from app.db.session import get_session_factory
from app.services.image_storage_service import ImageStorageService

logger = logging.getLogger(__name__)

_ZERO_PROCESSING_MS_ERROR_CODES = frozenset({"INVALID_IMAGE", "DRIVER_ALREADY_EXISTS"})


def resolve_register_processing_time_ms(*, error_code: str | None) -> int | None:
    """Map register outcome to audit processing_time_ms."""
    if error_code in _ZERO_PROCESSING_MS_ERROR_CODES:
        return 0
    return None


def should_upload_register_audit_image(*, error_code: str | None) -> bool:
    """MinIO upload only when the request is not INVALID_IMAGE (AGENT.md Pattern 5)."""
    return error_code != "INVALID_IMAGE"


def save_register_audit_log(
    *,
    request_id: uuid.UUID,
    driver_id: str,
    full_name: str,
    input_image_path: str | None = None,
    final_result: str | None = None,
    error_code: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Insert register audit row in a dedicated session (background task safe)."""
    session = get_session_factory()()
    try:
        repo = RegisterRequestRepository(session)
        repo.create(
            request_id=request_id,
            driver_id=driver_id,
            full_name=full_name,
            input_image_path=input_image_path,
            final_result=final_result,
            error_code=error_code,
            processing_time_ms=processing_time_ms,
        )
        session.commit()
        logger.info("Register audit saved request_id=%s driver_id=%s", request_id, driver_id)
    except Exception:
        session.rollback()
        logger.exception("Failed to save register audit request_id=%s", request_id)
        raise
    finally:
        session.close()


def process_register_audit_background(
    *,
    request_id: uuid.UUID,
    driver_id: str,
    full_name: str,
    image_bytes: bytes | None = None,
    content_type: str | None = None,
    final_result: str | None = None,
    error_code: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Upload register audit image (when allowed) then persist PostgreSQL audit row."""
    input_image_path: str | None = None
    if image_bytes is not None and should_upload_register_audit_image(error_code=error_code):
        try:
            storage = ImageStorageService()
            input_image_path = storage.upload_register_audit_image(
                request_id=request_id,
                image_bytes=image_bytes,
                content_type=content_type or "image/jpeg",
            )
        except Exception:
            logger.exception("Failed to upload register audit image request_id=%s", request_id)

    save_register_audit_log(
        request_id=request_id,
        driver_id=driver_id,
        full_name=full_name,
        input_image_path=input_image_path,
        final_result=final_result,
        error_code=error_code,
        processing_time_ms=processing_time_ms,
    )


def build_register_audit_fields(
    *,
    data: dict[str, Any],
    error: dict[str, str] | None,
    processing_time_ms: int | None = None,
) -> dict[str, Any]:
    """Extract audit column values from a register API response payload."""
    error_code = error.get("code") if error else None
    resolved_ms = (
        processing_time_ms
        if processing_time_ms is not None
        else resolve_register_processing_time_ms(error_code=error_code)
    )
    return {
        "driver_id": data.get("driver_id") or "",
        "full_name": data.get("full_name") or "",
        "final_result": "registered" if error is None else None,
        "error_code": error_code,
        "processing_time_ms": resolved_ms,
    }
