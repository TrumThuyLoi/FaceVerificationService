"""Demo user roles (PLAN 12.1)."""

from __future__ import annotations

from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_ADMIN, DEMO_ROLE_USER


def test_demo_role_constants() -> None:
    assert DEMO_ROLE_USER == "user"
    assert DEMO_ROLE_ADMIN == "admin"
    assert DEMO_ADMIN_USERNAME == "admin"
