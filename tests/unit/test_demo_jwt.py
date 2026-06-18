"""Demo JWT token helpers (PLAN 12.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.db.models import DemoUser
from app.demo.jwt_tokens import DemoTokenClaims, create_access_token, decode_access_token


def _demo_user(*, user_id: int = 42, username: str = "demo_jwt_user", role: str = "user") -> DemoUser:
    user = DemoUser(username=username, password_hash="hash", role=role)
    user.id = user_id
    return user


def test_create_and_decode_access_token() -> None:
    settings = Settings.model_construct(
        demo_jwt_secret="unit-test-secret-32-bytes-minimum!!",
        demo_jwt_expire_minutes=60,
    )
    user = _demo_user(user_id=7, username="alice", role="admin")

    token = create_access_token(user=user, settings=settings)
    claims = decode_access_token(token, settings)

    assert claims == DemoTokenClaims(sub="7", username="alice", role="admin")


def test_decode_rejects_wrong_secret() -> None:
    settings = Settings.model_construct(
        demo_jwt_secret="unit-test-secret-32-bytes-minimum!!",
        demo_jwt_expire_minutes=60,
    )
    user = _demo_user()
    token = create_access_token(user=user, settings=settings)

    other = Settings.model_construct(
        demo_jwt_secret="another-test-secret-32-bytes-min!!!",
        demo_jwt_expire_minutes=60,
    )
    with pytest.raises(ValueError, match="Invalid token"):
        decode_access_token(token, other)


def test_decode_rejects_expired_token() -> None:
    settings = Settings.model_construct(
        demo_jwt_secret="unit-test-secret-32-bytes-minimum!!",
        demo_jwt_expire_minutes=60,
    )
    user = _demo_user(user_id=3)
    expired = datetime.now(UTC) - timedelta(minutes=1)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "iat": expired,
        "exp": expired,
    }
    token = jwt.encode(payload, settings.demo_jwt_secret, algorithm="HS256")

    with pytest.raises(ValueError, match="Token expired"):
        decode_access_token(token, settings)


def test_decode_rejects_missing_claims() -> None:
    settings = Settings.model_construct(
        demo_jwt_secret="unit-test-secret-32-bytes-minimum!!",
        demo_jwt_expire_minutes=60,
    )
    token = jwt.encode({"sub": "1"}, settings.demo_jwt_secret, algorithm="HS256")

    with pytest.raises(ValueError, match="Invalid token"):
        decode_access_token(token, settings)
