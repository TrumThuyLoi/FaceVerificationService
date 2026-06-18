"""POST /verify — full AI verify pipeline + async audit (PLAN Phase 7 — 7.3, 7.4)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile

from app.api.deps import get_app_settings, get_driver_repository, require_api_key
from app.core.config import Settings
from app.core.request_context import get_request_uuid
from app.db.repository import DriverRepository
from app.schemas.common import ApiResponse
from app.services.anti_spoofing import AntiSpoofing
from app.services.face_alignment import FaceAlignment
from app.services.face_detector import FaceDetector
from app.services.face_embedding import FaceEmbedding
from app.services.face_matching_service import FaceMatchingService
from app.services.face_verification_service import FaceVerificationService, VerifyOutcome
from app.services.verify_audit_service import build_verify_audit_fields, process_verify_audit_background
from app.utils.image_decode import decode_image_bytes_to_rgb
from app.utils.image_validation import validate_image_upload
from app.utils.response import build_api_response, verify_failure_data

logger = logging.getLogger(__name__)

router = APIRouter(tags=["verify"])

# Pre-check failures — audit `processing_time_ms` (PLAN 7.4).
PRECHECK_PROCESSING_TIME_MS = 0


async def _read_validated_image(image: UploadFile) -> tuple[bytes, str]:
    """Read upload bytes after validation (file pointer reset by validator)."""
    image_bytes = await image.read()
    content_type = image.content_type or "image/jpeg"
    return image_bytes, content_type


def _schedule_verify_audit(
    background_tasks: BackgroundTasks,
    *,
    request_id: uuid.UUID,
    driver_id: str,
    data: dict[str, Any],
    error: dict[str, str] | None,
    image_bytes: bytes | None = None,
    content_type: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Enqueue async MinIO upload + PostgreSQL audit after response."""
    audit_fields = build_verify_audit_fields(
        driver_id=driver_id,
        data=data,
        error=error,
        processing_time_ms=processing_time_ms,
    )
    background_tasks.add_task(
        process_verify_audit_background,
        request_id=request_id,
        image_bytes=image_bytes,
        content_type=content_type,
        **audit_fields,
    )


def _verification_service(request: Request, settings: Settings) -> FaceVerificationService:
    """Build orchestrator with process-wide models loaded at startup."""
    insightface_app = getattr(request.app.state, "insightface_app", None)
    anti_spoof_model = getattr(request.app.state, "anti_spoof_model", None)
    insightface_embedder = getattr(request.app.state, "insightface_embedder", None)
    return FaceVerificationService(
        face_detector=FaceDetector(insightface_app=insightface_app),
        anti_spoofing=AntiSpoofing(model=anti_spoof_model),
        face_alignment=FaceAlignment(),
        face_embedding=FaceEmbedding(embedder=insightface_embedder),
        face_matching=FaceMatchingService(),
        anti_spoof_threshold=settings.anti_spoof_threshold,
    )


@router.post("/verify", response_model=ApiResponse)
async def verify_driver(
    request: Request,
    background_tasks: BackgroundTasks,
    driver_id: str = Form(...),
    image: UploadFile = File(...),
    _: None = Depends(require_api_key),
    settings: Settings = Depends(get_app_settings),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> dict:
    """Accept driver photo; run detect → anti-spoof → align → embed → match."""
    request_id = get_request_uuid()
    driver_id = driver_id.strip()
    if not driver_id:
        logger.warning("Verify rejected: empty driver_id")
        data = verify_failure_data()
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        _schedule_verify_audit(
            background_tasks,
            request_id=request_id,
            driver_id=driver_id,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )
        return build_api_response(
            success=False,
            data=data,
            error=error,
            request_id=str(request_id),
        )

    if not await validate_image_upload(image, max_size_mb=settings.max_image_size_mb):
        logger.warning("Verify rejected: invalid image upload")
        data = verify_failure_data(driver_id=driver_id)
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        _schedule_verify_audit(
            background_tasks,
            request_id=request_id,
            driver_id=driver_id,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )
        return build_api_response(
            success=False,
            data=data,
            error=error,
            request_id=str(request_id),
        )

    image_bytes, content_type = await _read_validated_image(image)

    image_rgb = decode_image_bytes_to_rgb(image_bytes)
    if image_rgb is None:
        logger.warning("Verify rejected: undecodable image for driver_id=%s", driver_id)
        data = verify_failure_data(driver_id=driver_id)
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        _schedule_verify_audit(
            background_tasks,
            request_id=request_id,
            driver_id=driver_id,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )
        return build_api_response(
            success=False,
            data=data,
            error=error,
            request_id=str(request_id),
        )

    outcome = _verification_service(request, settings).verify(
        driver_id=driver_id,
        image_rgb=image_rgb,
        driver_repository=driver_repository,
    )
    return _respond_with_outcome(
        background_tasks,
        request_id=request_id,
        outcome=outcome,
        image_bytes=image_bytes,
        content_type=content_type,
    )


def _respond_with_outcome(
    background_tasks: BackgroundTasks,
    *,
    request_id: uuid.UUID,
    outcome: VerifyOutcome,
    image_bytes: bytes,
    content_type: str,
) -> dict:
    _schedule_verify_audit(
        background_tasks,
        request_id=request_id,
        driver_id=outcome.data.get("driver_id") or "",
        data=outcome.data,
        error=outcome.error,
        image_bytes=image_bytes,
        content_type=content_type,
        processing_time_ms=outcome.processing_time_ms,
    )
    return build_api_response(
        success=outcome.success,
        data=outcome.data,
        error=outcome.error,
        request_id=str(request_id),
    )
