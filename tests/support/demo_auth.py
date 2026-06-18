"""Helpers for demo JWT auth in tests."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.db.models import DemoUser
from app.demo.jwt_tokens import create_access_token
from app.demo.roles import DEMO_ROLE_ADMIN, DEMO_ROLE_USER


def bearer_headers_for_user(
    *,
    username: str,
    role: str = DEMO_ROLE_USER,
    user_id: int = 1,
    settings: Settings | None = None,
) -> dict[str, str]:
    settings = settings or get_settings()
    user = DemoUser(username=username, password_hash="hash", role=role)
    user.id = user_id
    token = create_access_token(user=user, settings=settings)
    return {"Authorization": f"Bearer {token}"}


def admin_bearer_headers(
    *,
    username: str = "admin",
    user_id: int = 99,
    settings: Settings | None = None,
) -> dict[str, str]:
    return bearer_headers_for_user(
        username=username,
        role=DEMO_ROLE_ADMIN,
        user_id=user_id,
        settings=settings,
    )
