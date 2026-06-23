"""Unified driver signup — demo_users + face enroll (PLAN 12.4b)."""

from __future__ import annotations

import logging
import uuid

from fastapi import BackgroundTasks, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.register import (
    _registration_service,
    _respond_register,
    _schedule_register_audit,
)
from app.core.config import Settings
from app.db.repository import DriverRepository
from app.demo.jwt_tokens import create_access_token
from app.demo.passwords import hash_password
from app.demo.repository import DemoUserRepository, DuplicateDemoUsernameError
from app.demo.roles import DEMO_ADMIN_USERNAME
from app.demo.validation import (
    normalize_username,
    validate_full_name,
    validate_password,
    validate_username,
)
from app.services.driver_registration_service import RegisterOutcome
from app.services.image_storage_service import ImageStorageService
from app.utils.image_decode import decode_image_bytes_to_rgb
from app.utils.image_validation import validate_image_upload

logger = logging.getLogger(__name__)


async def execute_demo_signup(
    *,
    request: Request,
    background_tasks: BackgroundTasks,
    username: str,
    password: str,
    full_name: str,
    image: UploadFile,
    settings: Settings,
    db: Session,
    demo_repo: DemoUserRepository,
    driver_repository: DriverRepository,
) -> JSONResponse:
    """Create demo user and enroll face in one request; rollback user on face failure."""
    normalized = normalize_username(username)
    full_name = full_name.strip()

    if normalized == DEMO_ADMIN_USERNAME:
        raise HTTPException(status_code=400, detail="Username không được sử dụng")
    if err := validate_username(normalized):
        raise HTTPException(status_code=400, detail=err)
    if err := validate_password(password):
        raise HTTPException(status_code=400, detail=err)
    if err := validate_full_name(full_name):
        raise HTTPException(status_code=400, detail=err)

    if demo_repo.username_exists(normalized) or driver_repository.exists(normalized):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username đã tồn tại")

    if not await validate_image_upload(image, max_size_mb=settings.max_image_size_mb):
        raise HTTPException(status_code=400, detail="Ảnh không hợp lệ")

    image_bytes = await image.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Ảnh không được để trống")
    content_type = image.content_type or "image/jpeg"

    image_rgb = decode_image_bytes_to_rgb(image_bytes)
    if image_rgb is None:
        raise HTTPException(status_code=400, detail="Ảnh không hợp lệ")

    password_hash = hash_password(password)
    try:
        user = demo_repo.create(username=normalized, password_hash=password_hash)
        db.flush()
    except DuplicateDemoUsernameError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username đã tồn tại",
        ) from exc

    request_id = uuid.uuid4()
    registration_service = _registration_service(request, settings)
    outcome = registration_service.register(
        driver_id=normalized,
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
        logger.info("Demo signup succeeded username=%s", normalized)
        _schedule_signup_register_audit(
            background_tasks,
            request_id=request_id,
            outcome=outcome,
            image_bytes=image_bytes,
            content_type=content_type,
        )
        token = create_access_token(user=user, settings=settings)
        return JSONResponse(
            content={"access_token": token, "token_type": "bearer"},
            status_code=200,
        )

    db.rollback()
    logger.info(
        "Demo signup face failed username=%s error=%s",
        normalized,
        outcome.error,
    )
    payload = _respond_register(
        background_tasks,
        request_id=request_id,
        success=False,
        data=outcome.data,
        error=outcome.error,
        image_bytes=image_bytes,
        content_type=content_type,
        processing_time_ms=outcome.processing_time_ms,
    )
    return JSONResponse(content=payload, status_code=200)


def _schedule_signup_register_audit(
    background_tasks: BackgroundTasks,
    *,
    request_id: uuid.UUID,
    outcome: RegisterOutcome,
    image_bytes: bytes,
    content_type: str,
) -> None:
    _schedule_register_audit(
        background_tasks,
        request_id=request_id,
        data=outcome.data,
        error=outcome.error,
        image_bytes=image_bytes,
        content_type=content_type,
        processing_time_ms=outcome.processing_time_ms,
    )
