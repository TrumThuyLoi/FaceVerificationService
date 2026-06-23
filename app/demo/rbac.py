"""Demo BFF RBAC — driver_id binding for user vs admin (PLAN 12.3)."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.db.repository import DriverRepository
from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.roles import DEMO_ROLE_ADMIN, DEMO_ROLE_USER


def assert_demo_admin(claims: DemoTokenClaims) -> None:
    """Restrict route to seed admin (PLAN 12.5)."""
    if claims.role != DEMO_ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin only",
        )


def resolve_register_driver_id(
    *,
    claims: DemoTokenClaims,
    client_driver_id: str | None,
) -> str:
    """User: driver_id = JWT username (ignore client). Admin: driver_id from form."""
    if claims.role == DEMO_ROLE_ADMIN:
        if client_driver_id is None or not client_driver_id.strip():
            raise HTTPException(status_code=400, detail="driver_id is required")
        return client_driver_id.strip()
    return claims.username


def assert_user_may_register(
    *,
    claims: DemoTokenClaims,
    driver_id: str,
    driver_repository: DriverRepository,
) -> None:
    if claims.role == DEMO_ROLE_USER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Driver enrollment is only available during signup",
        )


def resolve_verify_driver_id(
    *,
    claims: DemoTokenClaims,
    client_driver_id: str | None,
) -> str:
    """User: force username; 403 if client sends a different driver_id. Admin: from form."""
    if claims.role == DEMO_ROLE_ADMIN:
        if client_driver_id is None or not client_driver_id.strip():
            raise HTTPException(status_code=400, detail="driver_id is required")
        return client_driver_id.strip()

    normalized_client = (client_driver_id or "").strip()
    if normalized_client and normalized_client != claims.username:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="driver_id must match your username",
        )
    return claims.username


def assert_user_may_verify(
    *,
    claims: DemoTokenClaims,
    driver_id: str,
    driver_repository: DriverRepository,
) -> None:
    if claims.role != DEMO_ROLE_USER:
        return
    if not driver_repository.exists(driver_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Face enrollment required before verify",
        )
