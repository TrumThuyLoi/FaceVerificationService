"""Demo read API — profile, verify history, admin drivers (PLAN 12.5)."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote
from uuid import UUID

from app.core.config import Settings
from app.db.models import DemoUser, Driver, VerifyRequest
from app.db.repository import DriverRepository, VerifyRequestRepository
from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.repository import DemoUserRepository
from app.demo.roles import DEMO_ROLE_ADMIN, DEMO_ROLE_USER

_MAX_VERIFY_HISTORY_LIMIT = 100
_DEFAULT_VERIFY_HISTORY_LIMIT = 50


def _iso_datetime(value: datetime) -> str:
    return value.isoformat()


def _clamp_history_limit(limit: int) -> int:
    if limit < 1:
        return _DEFAULT_VERIFY_HISTORY_LIMIT
    return min(limit, _MAX_VERIFY_HISTORY_LIMIT)


def _driver_reference_proxy_url(driver_id: str) -> str:
    """Same-origin BFF path — browser loads via JWT fetch (not MinIO presign)."""
    return f"/demo/api/images/driver-reference?driver_id={quote(driver_id, safe='')}"


def _verify_input_proxy_url(request_id: UUID) -> str:
    return f"/demo/api/images/verify-input/{request_id}"


def build_me_profile(
    *,
    claims: DemoTokenClaims,
    driver_repository: DriverRepository,
    settings: Settings,
) -> dict[str, object]:
    """Extended GET /demo/api/me payload."""
    driver = driver_repository.get_by_driver_id(claims.username)

    profile: dict[str, object] = {
        "sub": claims.sub,
        "username": claims.username,
        "role": claims.role,
        "enrolled": driver is not None,
        "full_name": driver.full_name if driver is not None else None,
        "reference_image_url": None,
    }
    if driver is not None and driver.reference_image_path:
        profile["reference_image_url"] = _driver_reference_proxy_url(claims.username)
    return profile


def _serialize_verify_row(row: VerifyRequest) -> dict[str, object]:
    return {
        "request_id": str(row.request_id),
        "driver_id": row.driver_id,
        "created_at": _iso_datetime(row.created_at),
        "final_result": row.final_result,
        "live_score": row.live_score,
        "similarity_score": row.similarity_score,
        "error_code": row.error_code,
        "input_image_url": (
            _verify_input_proxy_url(row.request_id)
            if row.input_image_path
            else None
        ),
    }


def build_verify_history(
    *,
    driver_id: str,
    verify_repository: VerifyRequestRepository,
    settings: Settings,
    limit: int = _DEFAULT_VERIFY_HISTORY_LIMIT,
) -> dict[str, object]:
    rows = verify_repository.list_by_driver_id(
        driver_id,
        limit=_clamp_history_limit(limit),
    )
    return {
        "driver_id": driver_id,
        "items": [_serialize_verify_row(row) for row in rows],
    }


def _serialize_driver_summary(driver: Driver) -> dict[str, object]:
    return {
        "driver_id": driver.driver_id,
        "full_name": driver.full_name,
        "created_at": _iso_datetime(driver.created_at),
        "reference_image_url": (
            _driver_reference_proxy_url(driver.driver_id)
            if driver.reference_image_path
            else None
        ),
    }


def build_admin_driver_list(
    *,
    driver_repository: DriverRepository,
    settings: Settings,
) -> dict[str, object]:
    drivers = driver_repository.list_all()
    return {
        "items": [_serialize_driver_summary(driver) for driver in drivers],
    }


def build_admin_driver_detail(
    *,
    driver_id: str,
    driver_repository: DriverRepository,
    verify_repository: VerifyRequestRepository,
    settings: Settings,
    history_limit: int = _DEFAULT_VERIFY_HISTORY_LIMIT,
) -> dict[str, object] | None:
    driver = driver_repository.get_by_driver_id(driver_id)
    if driver is None:
        return None

    detail = _serialize_driver_summary(driver)
    detail["verify_history"] = build_verify_history(
        driver_id=driver_id,
        verify_repository=verify_repository,
        settings=settings,
        limit=history_limit,
    )["items"]
    return detail


def _serialize_demo_user_summary(
    user: DemoUser,
    *,
    driver_repository: DriverRepository,
) -> dict[str, object]:
    enrolled = (
        driver_repository.exists(user.username)
        if user.role == DEMO_ROLE_USER
        else False
    )
    return {
        "username": user.username,
        "role": user.role,
        "created_at": _iso_datetime(user.created_at),
        "enrolled": enrolled,
        "deletable": user.role != DEMO_ROLE_ADMIN,
    }


def build_admin_user_list(
    *,
    demo_repo: DemoUserRepository,
    driver_repository: DriverRepository,
) -> dict[str, object]:
    users = demo_repo.list_all()
    return {
        "items": [
            _serialize_demo_user_summary(user, driver_repository=driver_repository)
            for user in users
        ],
    }
