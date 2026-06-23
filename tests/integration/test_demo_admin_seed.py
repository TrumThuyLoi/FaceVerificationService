"""Admin seed after migration 0006 (PLAN 12.1)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.models import DemoUser
from app.db.session import get_engine, get_session_factory
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_ADMIN, DEMO_ROLE_USER
from app.demo.defaults import DEMO_DEFAULT_DRIVER_PASSWORD
from app.main import create_app

pytestmark = pytest.mark.db

_DEFAULT_ADMIN_PASSWORD = "admin-change-me"


def _postgres_available() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _demo_users_has_role_column() -> bool:
    columns = {c["name"] for c in inspect(get_engine()).get_columns("demo_users")}
    return "role" in columns


@pytest.fixture(scope="module")
def require_demo_db_12_1() -> None:
    if not _postgres_available():
        pytest.skip("PostgreSQL unavailable — run alembic upgrade head")
    if not inspect(get_engine()).has_table("demo_users"):
        pytest.skip("demo_users missing — run alembic upgrade head")
    if not _demo_users_has_role_column():
        pytest.skip("demo_users.role missing — run alembic upgrade head (0006_demo_users_role)")


@pytest.fixture(scope="module")
def demo_client(require_demo_db_12_1: None) -> Iterator[TestClient]:
    os.environ["DEMO_UI_ENABLED"] = "true"
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    get_settings.cache_clear()


def test_admin_user_seeded_with_role_admin(require_demo_db_12_1: None) -> None:
    session = get_session_factory()()
    try:
        admin = session.scalar(
            select(DemoUser).where(DemoUser.username == DEMO_ADMIN_USERNAME)
        )
        assert admin is not None
        assert admin.role == DEMO_ROLE_ADMIN
    finally:
        session.close()


def _admin_password_for_test() -> str:
    password = get_settings().demo_admin_password.strip()
    if len(password) < 8:
        return _DEFAULT_ADMIN_PASSWORD
    return password


def test_admin_login_with_default_password(demo_client: TestClient) -> None:
    password = _admin_password_for_test()

    response = demo_client.post(
        "/demo/login",
        data={"username": DEMO_ADMIN_USERNAME, "password": password},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/demo"


def test_new_user_register_has_role_user(demo_client: TestClient) -> None:
    username = "D0006"
    password = DEMO_DEFAULT_DRIVER_PASSWORD
    session = get_session_factory()()
    try:
        session.execute(
            text("DELETE FROM demo_users WHERE username = :username"),
            {"username": username},
        )
        session.commit()
    finally:
        session.close()

    try:
        register = demo_client.post(
            "/demo/register",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        assert register.status_code == 303

        session = get_session_factory()()
        try:
            row = session.scalar(select(DemoUser).where(DemoUser.username == username))
            assert row is not None
            assert row.role == DEMO_ROLE_USER
            assert bcrypt.checkpw(password.encode(), row.password_hash.encode())
        finally:
            session.close()
    finally:
        session = get_session_factory()()
        try:
            session.execute(
                text("DELETE FROM demo_users WHERE username = :username"),
                {"username": username},
            )
            session.commit()
        finally:
            session.close()


def test_cannot_register_reserved_admin_username(demo_client: TestClient) -> None:
    response = demo_client.post(
        "/demo/register",
        data={"username": DEMO_ADMIN_USERNAME, "password": DEMO_DEFAULT_DRIVER_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert "Username không được sử dụng" in response.text
