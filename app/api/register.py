"""POST /drivers/register — validation, pre-check, AI pipeline, sync persist (PLAN 6)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_driver_repository, require_api_key
from app.core.config import Settings
from app.core.request_context import get_request_uuid
from app.db.repository import DriverRepository
from app.db.session import get_db
from app.schemas.common import ApiResponse
from app.services.anti_spoofing import AntiSpoofing
from app.services.driver_registration_service import DriverRegistrationService, RegisterOutcome
from app.services.face_detector import FaceDetector
from app.services.face_embedding import FaceEmbedding
from app.services.image_storage_service import ImageStorageService
from app.services.register_audit_service import (
    build_register_audit_fields,
    process_register_audit_background,
)
from app.utils.image_decode import decode_image_bytes_to_rgb
from app.utils.image_validation import validate_image_upload
from app.utils.response import build_api_response, register_failure_data

logger = logging.getLogger(__name__)

router = APIRouter(tags=["register"])

# Pre-check failures — audit `processing_time_ms` (PLAN 6.5).
PRECHECK_PROCESSING_TIME_MS = 0


async def _read_validated_image(image: UploadFile) -> tuple[bytes, str]:
    """Read upload bytes after validation (file pointer reset by validator)."""
    image_bytes = await image.read()
    content_type = image.content_type or "image/jpeg"
    return image_bytes, content_type


def _registration_service(request: Request, settings: Settings) -> DriverRegistrationService:
    """Build register orchestrator with process-wide models loaded at startup."""
    insightface_app = getattr(request.app.state, "insightface_app", None)
    anti_spoof_model = getattr(request.app.state, "anti_spoof_model", None)
    insightface_embedder = getattr(request.app.state, "insightface_embedder", None)
    return DriverRegistrationService(
        face_detector=FaceDetector(insightface_app=insightface_app),
        anti_spoofing=AntiSpoofing(model=anti_spoof_model),
        face_embedding=FaceEmbedding(embedder=insightface_embedder),
        anti_spoof_threshold=settings.anti_spoof_threshold,
    )


def _schedule_register_audit(
    background_tasks: BackgroundTasks,
    *,
    request_id: uuid.UUID,
    data: dict[str, Any],
    error: dict[str, str] | None,
    image_bytes: bytes | None = None,
    content_type: str | None = None,
    processing_time_ms: int | None = None,
) -> None:
    """Enqueue async MinIO upload + PostgreSQL audit after response."""
    audit_fields = build_register_audit_fields(
        data=data,
        error=error,
        processing_time_ms=processing_time_ms,
    )
    background_tasks.add_task(
        process_register_audit_background,
        request_id=request_id,
        image_bytes=image_bytes,
        content_type=content_type,
        **audit_fields,
    )


def _respond_register(
    background_tasks: BackgroundTasks,
    *,
    request_id: uuid.UUID,
    success: bool,
    data: dict[str, Any],
    error: dict[str, str] | None,
    image_bytes: bytes | None = None,
    content_type: str | None = None,
    processing_time_ms: int | None = None,
) -> dict:
    _schedule_register_audit(
        background_tasks,
        request_id=request_id,
        data=data,
        error=error,
        image_bytes=image_bytes,
        content_type=content_type,
        processing_time_ms=processing_time_ms,
    )
    return build_api_response(
        success=success,
        data=data,
        error=error,
        request_id=str(request_id),
    )


@router.post("/drivers/register", response_model=ApiResponse)
async def register_driver(
    request: Request,
    background_tasks: BackgroundTasks,
    driver_id: str = Form(...),
    full_name: str = Form(...),
    image: UploadFile = File(...),
    _: None = Depends(require_api_key),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
    driver_repository: DriverRepository = Depends(get_driver_repository),
) -> dict:
    """Register driver reference photo — AI pipeline + sync DB/MinIO persist on success."""
    request_id = get_request_uuid()
    driver_id = driver_id.strip()
    full_name = full_name.strip()

    if not driver_id or not full_name:
        logger.warning("Register rejected: empty driver_id or full_name")
        data = register_failure_data(
            driver_id=driver_id or None,
            full_name=full_name or None,
        )
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        return _respond_register(
            background_tasks,
            request_id=request_id,
            success=False,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )

    if not await validate_image_upload(image, max_size_mb=settings.max_image_size_mb):
        logger.warning("Register rejected: invalid image upload for driver_id=%s", driver_id)
        data = register_failure_data(driver_id=driver_id, full_name=full_name)
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        return _respond_register(
            background_tasks,
            request_id=request_id,
            success=False,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )

    image_bytes, content_type = await _read_validated_image(image)

    if driver_repository.exists(driver_id):
        logger.info("Register pre-check: driver already exists driver_id=%s", driver_id)
        data = register_failure_data(driver_id=driver_id, full_name=full_name)
        error = {"code": "DRIVER_ALREADY_EXISTS", "message": "Driver already exists"}
        return _respond_register(
            background_tasks,
            request_id=request_id,
            success=False,
            data=data,
            error=error,
            image_bytes=image_bytes,
            content_type=content_type,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )

    image_rgb = decode_image_bytes_to_rgb(image_bytes)
    if image_rgb is None:
        logger.warning("Register rejected: undecodable image for driver_id=%s", driver_id)
        data = register_failure_data(driver_id=driver_id, full_name=full_name)
        error = {"code": "INVALID_IMAGE", "message": "Invalid image file"}
        return _respond_register(
            background_tasks,
            request_id=request_id,
            success=False,
            data=data,
            error=error,
            processing_time_ms=PRECHECK_PROCESSING_TIME_MS,
        )

    registration_service = _registration_service(request, settings)
    outcome = registration_service.register(
        driver_id=driver_id,
        full_name=full_name,
        image_rgb=image_rgb,
    )

    if outcome.success:
        outcome = registration_service.persist_registration(
            outcome,
            driver_repository=driver_repository,
            image_storage=ImageStorageService(settings),
            image_bytes=image_bytes,
            content_type=content_type,
        )
        if outcome.success:
            db.commit()
            logger.info("Register persisted driver_id=%s", driver_id)
        else:
            db.rollback()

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
    outcome: RegisterOutcome,
    image_bytes: bytes,
    content_type: str,
) -> dict:
    return _respond_register(
        background_tasks,
        request_id=request_id,
        success=outcome.success,
        data=outcome.data,
        error=outcome.error,
        image_bytes=image_bytes,
        content_type=content_type,
        processing_time_ms=outcome.processing_time_ms,
    )
