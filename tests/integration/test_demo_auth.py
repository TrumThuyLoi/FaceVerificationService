"""Demo auth with PostgreSQL (PLAN 11.1)."""

from __future__ import annotations

from collections.abc import Iterator

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.models import DemoUser
from app.db.session import get_engine, get_session_factory
from app.main import create_app

pytestmark = pytest.mark.db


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
def demo_client(require_demo_db: None) -> Iterator[TestClient]:
    import os

    os.environ["DEMO_UI_ENABLED"] = "true"
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    get_settings.cache_clear()


def _delete_demo_user(username: str) -> None:
    session = get_session_factory()()
    try:
        session.execute(delete(DemoUser).where(DemoUser.username == username))
        session.commit()
    finally:
        session.close()


def test_register_and_login_flow(demo_client: TestClient) -> None:
    username = "demo_user_11_1"
    password = "demo-pass-123"
    _delete_demo_user(username)
    try:
        register = demo_client.post(
            "/demo/register",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert register.status_code == 303
        assert register.headers["location"] == "/demo/login"

        session = get_session_factory()()
        try:
            row = session.scalar(select(DemoUser).where(DemoUser.username == username))
            assert row is not None
            assert row.password_hash != password
            assert bcrypt.checkpw(password.encode(), row.password_hash.encode())
        finally:
            session.close()

        bad_login = demo_client.post(
            "/demo/login",
            data={"username": username, "password": "wrong-password"},
            follow_redirects=False,
        )
        assert bad_login.status_code == 401
        assert "Sai username hoặc password" in bad_login.text

        good_login = demo_client.post(
            "/demo/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert good_login.status_code == 303
        assert good_login.headers["location"] == "/demo"
    finally:
        _delete_demo_user(username)


def test_register_duplicate_username(demo_client: TestClient) -> None:
    username = "demo_dup_user"
    password = "demo-pass-123"
    _delete_demo_user(username)
    try:
        first = demo_client.post(
            "/demo/register",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert first.status_code == 303

        duplicate = demo_client.post(
            "/demo/register",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert duplicate.status_code == 409
        assert "Username đã tồn tại" in duplicate.text
    finally:
        _delete_demo_user(username)
