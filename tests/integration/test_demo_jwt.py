"""Demo JWT login + Bearer auth (PLAN 12.2)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.models import DemoUser
from app.db.session import get_engine, get_session_factory
from app.main import create_app

pytestmark = pytest.mark.db

_DEMO_USERNAME = "demo_jwt_user_12_2"
_DEMO_PASSWORD = "demo-pass-123"


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _demo_users_table_exists() -> bool:
    return inspect(get_engine()).has_table("demo_users")


@pytest.fixture(scope="module")
def require_demo_db() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not _demo_users_table_exists():
        pytest.skip("demo_users missing — run alembic upgrade head")


@pytest.fixture(scope="module")
def demo_jwt_client(require_demo_db: None) -> Iterator[TestClient]:
    import os

    _delete_demo_user(_DEMO_USERNAME)
    os.environ["DEMO_UI_ENABLED"] = "true"
    os.environ["DEMO_JWT_SECRET"] = "test-jwt-secret-for-integration-32b!"
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    _delete_demo_user(_DEMO_USERNAME)
    get_settings.cache_clear()


def _delete_demo_user(username: str) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(DemoUser).where(DemoUser.username == username))
        session.commit()
    finally:
        session.close()


def _register_user(client: TestClient) -> None:
    _delete_demo_user(_DEMO_USERNAME)
    response = client.post(
        "/demo/register",
        data={"username": _DEMO_USERNAME, "password": _DEMO_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303


def _login_json(client: TestClient) -> str:
    response = client.post(
        "/demo/login",
        json={"username": _DEMO_USERNAME, "password": _DEMO_PASSWORD},
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert isinstance(payload["access_token"], str)
    assert payload["access_token"]
    return payload["access_token"]


def test_login_json_returns_access_token_with_claims(demo_jwt_client: TestClient) -> None:
    from sqlalchemy import select

    _register_user(demo_jwt_client)
    token = _login_json(demo_jwt_client)
    settings = get_settings()

    session = get_session_factory()()
    try:
        row = session.scalar(select(DemoUser).where(DemoUser.username == _DEMO_USERNAME))
        assert row is not None
        expected_sub = str(row.id)
    finally:
        session.close()

    decoded = jwt.decode(token, settings.demo_jwt_secret, algorithms=["HS256"])
    assert decoded["sub"] == expected_sub
    assert decoded["username"] == _DEMO_USERNAME
    assert decoded["role"] == "user"


def test_bearer_me_returns_claims(demo_jwt_client: TestClient) -> None:
    _register_user(demo_jwt_client)
    token = _login_json(demo_jwt_client)

    me = demo_jwt_client.get(
        "/demo/api/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me.status_code == 200
    payload = me.json()
    assert payload["username"] == _DEMO_USERNAME
    assert payload["role"] == "user"
    assert payload["sub"]


def test_me_without_token_returns_401(demo_jwt_client: TestClient) -> None:
    response = demo_jwt_client.get("/demo/api/me")
    assert response.status_code == 401


def test_me_with_expired_token_returns_401(demo_jwt_client: TestClient) -> None:
    _register_user(demo_jwt_client)
    settings = get_settings()

    from sqlalchemy import select

    session = get_session_factory()()
    try:
        row = session.scalar(select(DemoUser).where(DemoUser.username == _DEMO_USERNAME))
        assert row is not None
        expired = datetime.now(UTC) - timedelta(minutes=5)
        token = jwt.encode(
            {
                "sub": str(row.id),
                "username": row.username,
                "role": row.role,
                "iat": expired,
                "exp": expired,
            },
            settings.demo_jwt_secret,
            algorithm="HS256",
        )
    finally:
        session.close()

    response = demo_jwt_client.get(
        "/demo/api/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401


def test_form_login_still_redirects_without_json_accept(demo_jwt_client: TestClient) -> None:
    _register_user(demo_jwt_client)
    response = demo_jwt_client.post(
        "/demo/login",
        data={"username": _DEMO_USERNAME, "password": _DEMO_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/demo"
