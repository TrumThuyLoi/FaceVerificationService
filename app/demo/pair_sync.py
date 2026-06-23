"""Keep demo_users + drivers in sync (scripts, tests, admin delete)."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Driver
from app.db.repository import DriverRepository, RegisterRequestRepository, VerifyRequestRepository
from app.demo.defaults import DEMO_DEFAULT_DRIVER_PASSWORD
from app.demo.repository import DemoUserRepository
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_ADMIN
from app.services.image_storage_service import ImageStorageService

logger = logging.getLogger(__name__)


def _delete_linked_demo_user(
    *,
    username: str,
    demo_repo: DemoUserRepository,
) -> bool:
    if username == DEMO_ADMIN_USERNAME:
        return False
    user = demo_repo.get_by_username(username)
    if user is None or user.role == DEMO_ROLE_ADMIN:
        return False
    demo_repo.delete_by_username(username)
    return True


def _remove_driver_enrollment(
    *,
    driver_id: str,
    driver_repository: DriverRepository,
    verify_repository: VerifyRequestRepository,
    register_repository: RegisterRequestRepository,
) -> tuple[Driver | None, int, int]:
    driver = driver_repository.get_by_driver_id(driver_id)
    if driver is None:
        return None, 0, 0
    verify_deleted = verify_repository.delete_by_driver_id(driver_id)
    register_deleted = register_repository.delete_by_driver_id(driver_id)
    driver_repository.delete_by_driver_id(driver_id)
    return driver, verify_deleted, register_deleted


def purge_demo_pair(
    session: Session,
    driver_id: str,
    *,
    settings: Settings | None = None,
) -> dict[str, object]:
    """Idempotent: remove linked demo user, driver, and audit rows."""
    normalized = driver_id.strip()
    if not normalized:
        return {"driver_id": "", "purged": False}

    settings = settings or get_settings()
    driver_repository = DriverRepository(session)
    demo_repo = DemoUserRepository(session)
    verify_repository = VerifyRequestRepository(session)
    register_repository = RegisterRequestRepository(session)

    driver, verify_deleted, register_deleted = _remove_driver_enrollment(
        driver_id=normalized,
        driver_repository=driver_repository,
        verify_repository=verify_repository,
        register_repository=register_repository,
    )
    reference_path = driver.reference_image_path if driver is not None else None
    driver_deleted = driver is not None
    user_deleted = _delete_linked_demo_user(username=normalized, demo_repo=demo_repo)
    session.commit()

    minio_removed = False
    if reference_path:
        storage = ImageStorageService(settings)
        minio_removed = storage.delete_object(
            bucket=storage.bucket_for_driver_reference(),
            object_key=reference_path,
        )

    logger.info(
        "Purged demo pair driver_id=%s user_deleted=%s driver_deleted=%s",
        normalized,
        user_deleted,
        driver_deleted,
    )
    return {
        "purged": bool(user_deleted or driver_deleted or verify_deleted or register_deleted),
        "driver_id": normalized,
        "user_deleted": user_deleted,
        "driver_deleted": driver_deleted,
        "verify_requests_deleted": verify_deleted,
        "register_requests_deleted": register_deleted,
        "reference_image_removed": minio_removed,
    }


def seed_demo_pair_http(
    *,
    base_url: str,
    driver_id: str,
    image_path: Path,
    password: str = DEMO_DEFAULT_DRIVER_PASSWORD,
    full_name: str | None = None,
    timeout: float = 120.0,
) -> dict[str, object]:
    """Register via POST /demo/api/signup (demo_users + drivers together)."""
    normalized = driver_id.strip()
    if not normalized:
        raise ValueError("driver_id is required")
    if not image_path.is_file():
        raise FileNotFoundError(f"Seed image not found: {image_path}")

    display_name = full_name or f"Demo Driver {normalized}"
    url = f"{base_url.rstrip('/')}/demo/api/signup"
    with image_path.open("rb") as image_file:
        response = httpx.post(
            url,
            data={
                "username": normalized,
                "password": password,
                "full_name": display_name,
            },
            files={"image": (image_path.name, image_file, "image/jpeg")},
            headers={"Accept": "application/json"},
            timeout=timeout,
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"POST /demo/api/signup failed HTTP {response.status_code}: {response.text[:800]}"
        )
    body = response.json()
    if not body.get("access_token"):
        raise RuntimeError(f"Signup missing access_token: {body}")
    return {
        "driver_id": normalized,
        "username": normalized,
        "access_token": body["access_token"],
        "token_type": body.get("token_type", "bearer"),
    }
