"""Demo read API helpers (PLAN 12.5)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_driver_repository
from app.core.config import Settings
from app.db.models import DemoUser, Driver, VerifyRequest
from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.read import (
    build_admin_driver_detail,
    build_admin_driver_list,
    build_me_profile,
    build_verify_history,
)
from tests.support.demo_auth import admin_bearer_headers, bearer_headers_for_user

_USER = "read_user_12_5"


def _claims(*, username: str = _USER, role: str = "user") -> DemoTokenClaims:
    return DemoTokenClaims(sub="1", username=username, role=role)


def _settings() -> Settings:
    return Settings.model_construct(demo_presign_expire_seconds=120)


def _driver(*, driver_id: str = _USER) -> Driver:
    return Driver(
        driver_id=driver_id,
        full_name="Read Test Driver",
        reference_image_path=f"{driver_id}/reference.jpg",
        reference_embedding=[0.0] * 512,
        created_at=datetime(2026, 6, 19, tzinfo=UTC),
        updated_at=datetime(2026, 6, 19, tzinfo=UTC),
    )


def test_build_me_profile_not_enrolled() -> None:
    repo = MagicMock()
    repo.get_by_driver_id.return_value = None

    profile = build_me_profile(
        claims=_claims(),
        driver_repository=repo,
        settings=_settings(),
    )

    assert profile["enrolled"] is False
    assert profile["full_name"] is None
    assert profile["reference_image_url"] is None


def test_build_me_profile_enrolled_returns_proxy_url() -> None:
    repo = MagicMock()
    repo.get_by_driver_id.return_value = _driver()

    profile = build_me_profile(
        claims=_claims(),
        driver_repository=repo,
        settings=_settings(),
    )

    assert profile["enrolled"] is True
    assert profile["full_name"] == "Read Test Driver"
    assert profile["reference_image_url"] == (
        f"/demo/api/images/driver-reference?driver_id={_USER}"
    )


def test_build_verify_history_serializes_rows() -> None:
    request_id = uuid4()
    row = VerifyRequest(
        request_id=request_id,
        driver_id=_USER,
        input_image_path="2026/06/19/abc.jpg",
        live_score=0.91,
        similarity_score=0.88,
        final_result="verified",
        error_code=None,
        processing_time_ms=42,
        created_at=datetime(2026, 6, 19, 12, 0, tzinfo=UTC),
    )
    verify_repo = MagicMock()
    verify_repo.list_by_driver_id.return_value = [row]

    payload = build_verify_history(
        driver_id=_USER,
        verify_repository=verify_repo,
        settings=_settings(),
        limit=10,
    )

    assert payload["driver_id"] == _USER
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert item["final_result"] == "verified"
    assert item["input_image_url"] == f"/demo/api/images/verify-input/{request_id}"


def test_build_admin_driver_detail_missing_returns_none() -> None:
    driver_repo = MagicMock()
    driver_repo.get_by_driver_id.return_value = None

    assert (
        build_admin_driver_detail(
            driver_id="missing",
            driver_repository=driver_repo,
            verify_repository=MagicMock(),
            settings=_settings(),
        )
        is None
    )


def test_build_admin_driver_list() -> None:
    driver_repo = MagicMock()
    driver_repo.list_all.return_value = [_driver(driver_id="D0001")]

    payload = build_admin_driver_list(
        driver_repository=driver_repo,
        settings=_settings(),
    )

    assert len(payload["items"]) == 1
    assert payload["items"][0]["driver_id"] == "D0001"
    assert payload["items"][0]["reference_image_url"] == (
        "/demo/api/images/driver-reference?driver_id=D0001"
    )


def test_build_admin_user_list_marks_admin_non_deletable() -> None:
    from app.demo.read import build_admin_user_list

    admin = DemoUser(
        username="admin",
        password_hash="hash",
        role="admin",
        created_at=datetime(2026, 6, 19, tzinfo=UTC),
    )
    user = DemoUser(
        username="D0001",
        password_hash="hash",
        role="user",
        created_at=datetime(2026, 6, 19, tzinfo=UTC),
    )
    demo_repo = MagicMock()
    demo_repo.list_all.return_value = [admin, user]
    driver_repo = MagicMock()
    driver_repo.exists.return_value = True

    payload = build_admin_user_list(
        demo_repo=demo_repo,
        driver_repository=driver_repo,
    )

    assert payload["items"][0]["deletable"] is False
    assert payload["items"][1]["enrolled"] is True
    assert payload["items"][1]["deletable"] is True


def test_bff_demo_config_returns_thresholds(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.get("/demo/api/config")
    assert response.status_code == 200
    body = response.json()
    assert "anti_spoof_threshold" in body
    assert "face_match_threshold" in body
    assert body["similarity_score_min"] == -1.0
    assert body["live_score_max"] == 1.0


def test_bff_me_includes_enrollment_fields(demo_bff_client: TestClient) -> None:
    driver = _driver()
    mock_repo = MagicMock()
    mock_repo.get_by_driver_id.return_value = driver
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    response = demo_bff_client.get(
        "/demo/api/me",
        headers=bearer_headers_for_user(username=_USER),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["enrolled"] is True
    assert body["full_name"] == "Read Test Driver"
    assert body["reference_image_url"] == (
        f"/demo/api/images/driver-reference?driver_id={_USER}"
    )


def test_bff_driver_reference_image_streams_bytes(demo_bff_client: TestClient) -> None:
    from unittest.mock import patch

    driver = _driver()
    mock_repo = MagicMock()
    mock_repo.get_by_driver_id.return_value = driver
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    with patch(
        "app.demo.bff.ImageStorageService.fetch_object_bytes",
        return_value=(b"jpeg-bytes", "image/jpeg"),
    ):
        response = demo_bff_client.get(
            f"/demo/api/images/driver-reference?driver_id={_USER}",
            headers=bearer_headers_for_user(username=_USER),
        )

    assert response.status_code == 200
    assert response.content == b"jpeg-bytes"
    assert response.headers["content-type"].startswith("image/jpeg")


def test_bff_admin_routes_forbid_user(demo_bff_client: TestClient) -> None:
    response = demo_bff_client.get(
        "/demo/api/admin/drivers",
        headers=bearer_headers_for_user(username=_USER),
    )
    assert response.status_code == 403


def test_bff_admin_list_drivers_ok(demo_bff_client: TestClient) -> None:
    mock_repo = MagicMock()
    mock_repo.list_all.return_value = []
    demo_bff_client.app.dependency_overrides[get_driver_repository] = lambda: mock_repo

    response = demo_bff_client.get(
        "/demo/api/admin/drivers",
        headers=admin_bearer_headers(),
    )
    assert response.status_code == 200
    assert response.json()["items"] == []
