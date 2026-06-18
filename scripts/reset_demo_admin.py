#!/usr/bin/env python3
"""Create or reset demo admin user (PLAN 12.1).

Migration 0006 only seeds admin when the row is missing at upgrade time.
If admin was deleted later, run this script.

Usage (from repo root):
  PYTHONPATH=. python scripts/reset_demo_admin.py
  DEMO_ADMIN_PASSWORD='new-secret' PYTHONPATH=. python scripts/reset_demo_admin.py

Reads DEMO_ADMIN_USERNAME / DEMO_ADMIN_PASSWORD from `.env` via Settings.
"""

from __future__ import annotations

import sys

from sqlalchemy import select, text

from app.core.config import get_settings
from app.demo.passwords import hash_password, verify_password
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_ADMIN
from app.db.models import DemoUser
from app.db.session import get_session_factory

_DEFAULT_PASSWORD = "admin-change-me"
_MIN_PASSWORD_LEN = 8


def _resolve_password() -> str:
    raw = get_settings().demo_admin_password.strip()
    if len(raw) < _MIN_PASSWORD_LEN:
        print(
            f"DEMO_ADMIN_PASSWORD must be at least {_MIN_PASSWORD_LEN} characters.",
            file=sys.stderr,
        )
        sys.exit(1)
    return raw


def _resolve_username() -> str:
    return get_settings().demo_admin_username.strip().lower()


def main() -> None:
    get_settings.cache_clear()
    username = _resolve_username()
    password = _resolve_password()
    password_hash = hash_password(password)

    session = get_session_factory()()
    try:
        existing = session.scalar(select(DemoUser).where(DemoUser.username == username))
        if existing is None:
            session.execute(
                text(
                    "INSERT INTO demo_users (username, password_hash, role) "
                    "VALUES (:username, :password_hash, :role)"
                ),
                {
                    "username": username,
                    "password_hash": password_hash,
                    "role": DEMO_ROLE_ADMIN,
                },
            )
            session.commit()
            print(f"Created demo admin username={username!r} role=admin")
            return

        if existing.role != DEMO_ROLE_ADMIN:
            print(
                f"User {username!r} exists but role={existing.role!r} (expected admin).",
                file=sys.stderr,
            )
            sys.exit(1)

        existing.password_hash = password_hash
        session.commit()
        if not verify_password(password, existing.password_hash):
            print("Password update failed verification.", file=sys.stderr)
            sys.exit(1)
        print(f"Reset password for demo admin username={username!r}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
