"""demo_users + drivers pair sync (scripts/tests)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Driver
from app.demo.pair_sync import purge_demo_pair


def _driver(driver_id: str = "D0001") -> Driver:
    return Driver(
        driver_id=driver_id,
        full_name="Pair Sync Test",
        reference_image_path=f"{driver_id}/reference.jpg",
        reference_embedding=[0.0] * 512,
    )


def test_purge_demo_pair_deletes_user_and_driver() -> None:
    session = MagicMock(spec=Session)
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = _driver()
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = MagicMock(role="user")
    demo_repo.delete_by_username.return_value = True
    verify_repo = MagicMock()
    verify_repo.delete_by_driver_id.return_value = 2
    register_repo = MagicMock()
    register_repo.delete_by_driver_id.return_value = 1

    with (
        patch("app.demo.pair_sync.DriverRepository", return_value=driver_repo),
        patch("app.demo.pair_sync.DemoUserRepository", return_value=demo_repo),
        patch("app.demo.pair_sync.VerifyRequestRepository", return_value=verify_repo),
        patch("app.demo.pair_sync.RegisterRequestRepository", return_value=register_repo),
        patch("app.demo.pair_sync.ImageStorageService.delete_object", return_value=True),
    ):
        result = purge_demo_pair(session, "D0001", settings=Settings.model_construct())

    assert result["user_deleted"] is True
    assert result["driver_deleted"] is True
    assert result["verify_requests_deleted"] == 2
    session.commit.assert_called_once()


def test_purge_demo_pair_idempotent_when_missing() -> None:
    session = MagicMock(spec=Session)
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = None
    demo_repo = MagicMock()
    demo_repo.get_by_username.return_value = None

    with (
        patch("app.demo.pair_sync.DriverRepository", return_value=driver_repo),
        patch("app.demo.pair_sync.DemoUserRepository", return_value=demo_repo),
        patch("app.demo.pair_sync.VerifyRequestRepository", return_value=MagicMock()),
        patch("app.demo.pair_sync.RegisterRequestRepository", return_value=MagicMock()),
    ):
        result = purge_demo_pair(session, "D999", settings=Settings.model_construct())

    assert result["purged"] is False
    assert result["driver_deleted"] is False
    assert result["user_deleted"] is False
