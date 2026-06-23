"""Demo admin delete actions (PLAN 12 admin mutations)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import Settings
from app.db.models import DemoUser, Driver
from app.demo.admin_actions import delete_demo_driver, delete_demo_user
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_USER
from tests.support.demo_auth import admin_bearer_headers, bearer_headers_for_user

_DRIVER_ID = "D0001"
_USER = "D0002"


def _driver() -> Driver:
    return Driver(
        driver_id=_DRIVER_ID,
        full_name="Delete Test",
        reference_image_path=f"{_DRIVER_ID}/reference.jpg",
        reference_embedding=[0.0] * 512,
    )


def _demo_user(*, username: str = _USER, role: str = DEMO_ROLE_USER) -> DemoUser:
    user = DemoUser(
        username=username,
        password_hash="hash",
        role=role,
        created_at=datetime(2026, 6, 19, tzinfo=UTC),
    )
    user.id = 3
    return user


def test_delete_demo_driver_not_found_raises_404() -> None:
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = None
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        delete_demo_driver(
            driver_id=_DRIVER_ID,
            driver_repository=driver_repo,
            verify_repository=MagicMock(),
            register_repository=MagicMock(),
            demo_repo=MagicMock(),
            settings=Settings.model_construct(),
            db=db,
        )
    assert exc.value.status_code == 404
    db.commit.assert_not_called()


def test_delete_demo_driver_also_deletes_linked_user() -> None:
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = _driver()
    verify_repo = MagicMock()
    verify_repo.delete_by_driver_id.return_value = 2
    register_repo = MagicMock()
    register_repo.delete_by_driver_id.return_value = 1
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = _demo_user(username=_DRIVER_ID)
    demo_repo.delete_by_username.return_value = True
    db = MagicMock()

    with patch(
        "app.demo.admin_actions.ImageStorageService.delete_object",
        return_value=True,
    ):
        result = delete_demo_driver(
            driver_id=_DRIVER_ID,
            driver_repository=driver_repo,
            verify_repository=verify_repo,
            register_repository=register_repo,
            demo_repo=demo_repo,
            settings=Settings.model_construct(),
            db=db,
        )

    assert result["user_deleted"] is True
    demo_repo.delete_by_username.assert_called_once_with(_DRIVER_ID)
    driver_repo.delete_by_driver_id.assert_called_once_with(_DRIVER_ID)
    db.commit.assert_called_once()


def test_delete_demo_driver_without_linked_user() -> None:
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = _driver()
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = None
    db = MagicMock()

    with patch(
        "app.demo.admin_actions.ImageStorageService.delete_object",
        return_value=False,
    ):
        result = delete_demo_driver(
            driver_id=_DRIVER_ID,
            driver_repository=driver_repo,
            verify_repository=MagicMock(),
            register_repository=MagicMock(),
            demo_repo=demo_repo,
            settings=Settings.model_construct(),
            db=db,
        )

    assert result["user_deleted"] is False
    demo_repo.delete_by_username.assert_not_called()


def test_delete_demo_user_blocks_admin() -> None:
    demo_repo = MagicMock()
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        delete_demo_user(
            username=DEMO_ADMIN_USERNAME,
            demo_repo=demo_repo,
            driver_repository=MagicMock(),
            verify_repository=MagicMock(),
            register_repository=MagicMock(),
            settings=Settings.model_construct(),
            db=db,
        )
    assert exc.value.status_code == 400


def test_delete_demo_user_not_found_raises_404() -> None:
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = None
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        delete_demo_user(
            username=_USER,
            demo_repo=demo_repo,
            driver_repository=MagicMock(),
            verify_repository=MagicMock(),
            register_repository=MagicMock(),
            settings=Settings.model_construct(),
            db=db,
        )
    assert exc.value.status_code == 404


def test_delete_demo_user_cascades_linked_driver() -> None:
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = _demo_user()
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = _driver()
    verify_repo = MagicMock()
    verify_repo.delete_by_driver_id.return_value = 1
    register_repo = MagicMock()
    register_repo.delete_by_driver_id.return_value = 0
    db = MagicMock()

    with patch(
        "app.demo.admin_actions.ImageStorageService.delete_object",
        return_value=True,
    ):
        result = delete_demo_user(
            username=_USER,
            demo_repo=demo_repo,
            driver_repository=driver_repo,
            verify_repository=verify_repo,
            register_repository=register_repo,
            settings=Settings.model_construct(),
            db=db,
        )

    assert result["deleted"] is True
    assert result["driver_deleted"] is True
    assert result["verify_requests_deleted"] == 1
    demo_repo.delete_by_username.assert_called_once_with(_USER)
    driver_repo.delete_by_driver_id.assert_called_once_with(_USER)
    db.commit.assert_called_once()


def test_bff_admin_delete_routes_forbid_user(demo_bff_client: TestClient) -> None:
    headers = bearer_headers_for_user(username=_USER)
    user_delete = demo_bff_client.delete(
        f"/demo/api/admin/users/{_USER}",
        headers=headers,
    )
    driver_delete = demo_bff_client.delete(
        f"/demo/api/admin/drivers/{_DRIVER_ID}",
        headers=headers,
    )
    assert user_delete.status_code == 403
    assert driver_delete.status_code == 403


def test_bff_admin_delete_user_blocks_admin_account(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.delete(
        f"/demo/api/admin/users/{DEMO_ADMIN_USERNAME}",
        headers=admin_bearer_headers(),
    )
    assert response.status_code == 400


def test_bff_admin_list_users_ok(demo_bff_client: TestClient) -> None:
    user = _demo_user()
    demo_repo = MagicMock()
    demo_repo.list_all.return_value = [user]
    driver_repo = MagicMock()
    driver_repo.exists.return_value = False

    from app.demo.deps import get_demo_user_repository

    demo_bff_client.app.dependency_overrides[get_demo_user_repository] = lambda: demo_repo
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: driver_repo

    response = demo_bff_client.get(
        "/demo/api/admin/users",
        headers=admin_bearer_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["username"] == _USER
    assert body["items"][0]["deletable"] is True
