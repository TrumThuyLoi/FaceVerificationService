"""Demo JWT access tokens (PLAN 12.2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import Settings
from app.db.models import DemoUser

_ALGORITHM = "HS256"


@dataclass(frozen=True, slots=True)
class DemoTokenClaims:
    """Decoded demo JWT payload."""

    sub: str
    username: str
    role: str


def create_access_token(*, user: DemoUser, settings: Settings) -> str:
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=settings.demo_jwt_expire_minutes)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.demo_jwt_secret, algorithm=_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> DemoTokenClaims:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.demo_jwt_secret,
            algorithms=[_ALGORITHM],
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("Invalid token") from exc

    sub = payload.get("sub")
    username = payload.get("username")
    role = payload.get("role")
    if not isinstance(sub, str) or not sub:
        raise ValueError("Invalid token")
    if not isinstance(username, str) or not username:
        raise ValueError("Invalid token")
    if not isinstance(role, str) or not role:
        raise ValueError("Invalid token")

    return DemoTokenClaims(sub=sub, username=username, role=role)
