"""Demo RBAC helpers (PLAN 12.3)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.demo.jwt_tokens import DemoTokenClaims
from app.demo.rbac import (
    assert_user_may_register,
    assert_user_may_verify,
    resolve_register_driver_id,
    resolve_verify_driver_id,
)
from app.demo.roles import DEMO_ROLE_ADMIN, DEMO_ROLE_USER


def _claims(*, username: str = "alice", role: str = DEMO_ROLE_USER) -> DemoTokenClaims:
    return DemoTokenClaims(sub="1", username=username, role=role)


def test_user_register_ignores_client_driver_id() -> None:
    driver_id = resolve_register_driver_id(
        claims=_claims(username="D0001"),
        client_driver_id="D999",
    )
    assert driver_id == "D0001"


def test_admin_register_requires_driver_id() -> None:
    with pytest.raises(HTTPException) as exc:
        resolve_register_driver_id(
            claims=_claims(username="admin", role=DEMO_ROLE_ADMIN),
            client_driver_id=None,
        )
    assert exc.value.status_code == 400


def test_user_register_via_bff_forbidden() -> None:
    repo = MagicMock()
    with pytest.raises(HTTPException) as exc:
        assert_user_may_register(
            claims=_claims(username="D0001"),
            driver_id="D0001",
            driver_repository=repo,
        )
    assert exc.value.status_code == 403


def test_user_verify_wrong_driver_id_raises_403() -> None:
    with pytest.raises(HTTPException) as exc:
        resolve_verify_driver_id(
            claims=_claims(username="D0001"),
            client_driver_id="D0002",
        )
    assert exc.value.status_code == 403


def test_user_verify_without_enrollment_raises_403() -> None:
    repo = MagicMock()
    repo.exists.return_value = False
    with pytest.raises(HTTPException) as exc:
        assert_user_may_verify(
            claims=_claims(username="D0001"),
            driver_id="D0001",
            driver_repository=repo,
        )
    assert exc.value.status_code == 403


def test_admin_verify_accepts_any_driver_id() -> None:
    driver_id = resolve_verify_driver_id(
        claims=_claims(username="admin", role=DEMO_ROLE_ADMIN),
        client_driver_id="D0001",
    )
    assert driver_id == "D0001"


def test_assert_demo_admin_rejects_user() -> None:
    from app.demo.rbac import assert_demo_admin

    with pytest.raises(HTTPException) as exc:
        assert_demo_admin(_claims(username="alice", role=DEMO_ROLE_USER))
    assert exc.value.status_code == 403
