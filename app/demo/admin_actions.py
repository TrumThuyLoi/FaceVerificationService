"""Demo admin mutations — delete users and drivers (kept in sync)."""

from __future__ import annotations

import logging

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.repository import DriverRepository, RegisterRequestRepository, VerifyRequestRepository
from app.demo.pair_sync import _delete_linked_demo_user, _remove_driver_enrollment
from app.demo.repository import DemoUserRepository
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_ADMIN
from app.services.image_storage_service import ImageStorageService

logger = logging.getLogger(__name__)


def delete_demo_driver(
    *,
    driver_id: str,
    driver_repository: DriverRepository,
    verify_repository: VerifyRequestRepository,
    register_repository: RegisterRequestRepository,
    demo_repo: DemoUserRepository,
    settings: Settings,
    db: Session,
) -> dict[str, object]:
    """Remove driver, audit rows, linked demo user, and best-effort MinIO ref."""
    normalized = driver_id.strip()
    if not normalized:
        raise HTTPException(status_code=400, detail="driver_id is required")

    driver, verify_deleted, register_deleted = _remove_driver_enrollment(
        driver_id=normalized,
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        register_repository=register_repository,
    )
    if driver is None:
        raise HTTPException(status_code=404, detail="Driver not found")

    reference_path = driver.reference_image_path
    user_deleted = _delete_linked_demo_user(username=normalized, demo_repo=demo_repo)
    db.commit()

    storage = ImageStorageService(settings)
    minio_removed = storage.delete_object(
        bucket=storage.bucket_for_driver_reference(),
        object_key=reference_path,
    )

    logger.info(
        "Admin deleted driver driver_id=%s user_deleted=%s verify_rows=%s register_rows=%s minio=%s",
        normalized,
        user_deleted,
        verify_deleted,
        register_deleted,
        minio_removed,
    )
    return {
        "deleted": True,
        "driver_id": normalized,
        "user_deleted": user_deleted,
        "verify_requests_deleted": verify_deleted,
        "register_requests_deleted": register_deleted,
        "reference_image_removed": minio_removed,
    }


def delete_demo_user(
    *,
    username: str,
    demo_repo: DemoUserRepository,
    driver_repository: DriverRepository,
    verify_repository: VerifyRequestRepository,
    register_repository: RegisterRequestRepository,
    settings: Settings,
    db: Session,
) -> dict[str, object]:
    """Remove demo user and linked driver enrollment (username = driver_id)."""
    normalized = username.strip()
    if not normalized:
        raise HTTPException(status_code=400, detail="username is required")
    if normalized == DEMO_ADMIN_USERNAME:
        raise HTTPException(status_code=400, detail="Cannot delete admin account")

    user = demo_repo.get_by_username(normalized)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role == DEMO_ROLE_ADMIN:
        raise HTTPException(status_code=400, detail="Cannot delete admin account")

    driver, verify_deleted, register_deleted = _remove_driver_enrollment(
        driver_id=normalized,
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        register_repository=register_repository,
    )
    reference_path = driver.reference_image_path if driver is not None else None
    driver_deleted = driver is not None

    demo_repo.delete_by_username(normalized)
    db.commit()

    minio_removed = False
    if driver_deleted:
        storage = ImageStorageService(settings)
        minio_removed = storage.delete_object(
            bucket=storage.bucket_for_driver_reference(),
            object_key=reference_path,
        )

    logger.info(
        "Admin deleted demo user username=%s driver_deleted=%s verify_rows=%s register_rows=%s minio=%s",
        normalized,
        driver_deleted,
        verify_deleted,
        register_deleted,
        minio_removed,
    )
    return {
        "deleted": True,
        "username": normalized,
        "driver_deleted": driver_deleted,
        "verify_requests_deleted": verify_deleted,
        "register_requests_deleted": register_deleted,
        "reference_image_removed": minio_removed,
    }
