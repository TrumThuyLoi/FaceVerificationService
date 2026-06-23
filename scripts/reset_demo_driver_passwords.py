#!/usr/bin/env python3
"""Reset password for all demo driver accounts (role=user) to the dev default.

Admin account is unchanged — use scripts/reset_demo_admin.py for admin.

Usage (from repo root):
  PYTHONPATH=. python scripts/reset_demo_driver_passwords.py
  DEMO_DEFAULT_DRIVER_PASSWORD='12345678' PYTHONPATH=. python scripts/reset_demo_driver_passwords.py

Default password: app.demo.defaults.DEMO_DEFAULT_DRIVER_PASSWORD (12345678).
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.demo.defaults import DEMO_DEFAULT_DRIVER_PASSWORD
from app.demo.passwords import hash_password, verify_password
from app.demo.roles import DEMO_ROLE_USER
from app.db.models import DemoUser
from app.db.session import get_session_factory

_MIN_PASSWORD_LEN = 8


def _resolve_password() -> str:
    raw = os.environ.get("DEMO_DEFAULT_DRIVER_PASSWORD", DEMO_DEFAULT_DRIVER_PASSWORD).strip()
    if len(raw) < _MIN_PASSWORD_LEN:
        print(
            f"Password must be at least {_MIN_PASSWORD_LEN} characters.",
            file=sys.stderr,
        )
        sys.exit(1)
    return raw


def main() -> None:
    get_settings.cache_clear()
    password = _resolve_password()
    password_hash = hash_password(password)

    session = get_session_factory()()
    try:
        users = list(
            session.scalars(
                select(DemoUser).where(DemoUser.role == DEMO_ROLE_USER).order_by(DemoUser.username)
            )
        )
        if not users:
            print("No demo_users with role=user — nothing to reset.")
            return

        for user in users:
            user.password_hash = password_hash

        session.commit()

        for user in users:
            if not verify_password(password, user.password_hash):
                print(f"Verify failed after reset for {user.username!r}", file=sys.stderr)
                sys.exit(1)

        print(f"Reset password for {len(users)} driver account(s) to default ({len(password)} chars).")
        for user in users:
            print(f"  - {user.username}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
