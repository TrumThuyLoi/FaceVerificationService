"""Async audit persistence for POST /verify (PLAN Phase 2 — 2.7, 2.8)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from app.db.repository import VerifyRequestRepository
from app.db.session import get_session_factory
from app.services.image_storage_service import ImageStorageService

logger = logging.getLogger(__name__)

# Pre-check / invalid input — no orchestrator timing (AGENT.md Pattern 5).
_ZERO_PROCESSING_MS_ERROR_CODES = frozenset({"INVALID_IMAGE", "DRIVER_NOT_FOUND"})


def resolve_verify_processing_time_ms(*, error_code: str | None) -> int | None:
    """Map verify outcome to audit processing_time_ms."""
    if error_code in _ZERO_PROCESSING_MS_ERROR_CODES:
        return 0
    return None


def should_upload_verify_audit_image(*, error_code: str | None) -> bool:
    """MinIO upload only when the request is not INVALID_IMAGE (AGENT.md Pattern 5)."""
    return error_code != "INVALID_IMAGE"


def save_verify_audit_log(
    *,
    request_id: uuid.UUID,
    driver_id: str,
    input_image_path: str | None = None,
    live_score: float | None = None,
    similarity_score: float | None = None,
    final_result: str | None = None,
    error_code: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Insert verify audit row in a dedicated session (background task safe)."""
    session = get_session_factory()()
    try:
        repo = VerifyRequestRepository(session)
        repo.create(
            request_id=request_id,
            driver_id=driver_id,
            input_image_path=input_image_path,
            live_score=live_score,
            similarity_score=similarity_score,
            final_result=final_result,
            error_code=error_code,
            processing_time_ms=processing_time_ms,
        )
        session.commit()
        logger.info("Verify audit saved request_id=%s driver_id=%s", request_id, driver_id)
    except Exception:
        session.rollback()
        logger.exception("Failed to save verify audit request_id=%s", request_id)
        raise
    finally:
        session.close()


def process_verify_audit_background(
    *,
    request_id: uuid.UUID,
    driver_id: str,
    image_bytes: bytes | None = None,
    content_type: str | None = None,
    live_score: float | None = None,
    similarity_score: float | None = None,
    final_result: str | None = None,
    error_code: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Upload verify audit image (when allowed) then persist PostgreSQL audit row."""
    input_image_path: str | None = None
    if image_bytes is not None and should_upload_verify_audit_image(error_code=error_code):
        try:
            storage = ImageStorageService()
            input_image_path = storage.upload_verify_audit_image(
                request_id=request_id,
                image_bytes=image_bytes,
                content_type=content_type or "image/jpeg",
            )
        except Exception:
            logger.exception("Failed to upload verify audit image request_id=%s", request_id)

    save_verify_audit_log(
        request_id=request_id,
        driver_id=driver_id,
        input_image_path=input_image_path,
        live_score=live_score,
        similarity_score=similarity_score,
        final_result=final_result,
        error_code=error_code,
        processing_time_ms=processing_time_ms,
    )


def build_verify_audit_fields(
    *,
    driver_id: str,
    data: dict[str, Any],
    error: dict[str, str] | None,
    processing_time_ms: int | None = None,
) -> dict[str, Any]:
    """Extract audit column values from a verify API response payload."""
    error_code = error.get("code") if error else None
    resolved_ms = (
        processing_time_ms
        if processing_time_ms is not None
        else resolve_verify_processing_time_ms(error_code=error_code)
    )
    return {
        "driver_id": driver_id,
        "live_score": data.get("live_score"),
        "similarity_score": data.get("similarity_score"),
        "final_result": data.get("final_result"),
        "error_code": error_code,
        "processing_time_ms": resolved_ms,
    }
