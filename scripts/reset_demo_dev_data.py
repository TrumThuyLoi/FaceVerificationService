#!/usr/bin/env python3
"""Wipe demo dev data — keep admin only (PLAN 12 clean dev, hướng 1).

Removes:
  - demo_users with role=user (orphan web accounts)
  - all drivers (test enrollments: D0001, D0002, LATENCY_PROFILE, …)
  - verify_requests + register_requests audit rows

Keeps:
  - demo_users admin (seed account)

Does NOT touch MinIO objects — dev test images may remain in buckets.

After run: sign up drivers via /demo/register (signup gộp) so
demo_users.username == drivers.driver_id in one step.

Usage (from repo root):
  PYTHONPATH=. python scripts/reset_demo_dev_data.py
  PYTHONPATH=. python scripts/reset_demo_dev_data.py --yes   # skip confirm

Then (optional):
  PYTHONPATH=. python scripts/reset_demo_admin.py
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.demo.roles import DEMO_ADMIN_USERNAME, DEMO_ROLE_USER
from app.db.models import DemoUser, Driver, RegisterRequest, VerifyRequest
from app.db.session import get_session_factory

_MIN_PASSWORD_LEN = 8


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reset demo dev DB (keep admin).")
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip confirmation prompt.",
    )
    return parser.parse_args()


def _confirm() -> bool:
    print(
        "This will DELETE all drivers, all demo user accounts except admin,\n"
        "and all verify/register audit rows. MinIO files are NOT removed.\n"
        "Continue? [y/N] ",
        end="",
        flush=True,
    )
    try:
        answer = input().strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def main() -> None:
    args = _parse_args()
    get_settings.cache_clear()

    session = get_session_factory()()
    try:
        user_count = session.scalar(
            select(func.count())
            .select_from(DemoUser)
            .where(DemoUser.role == DEMO_ROLE_USER)
        )
        driver_count = session.scalar(select(func.count()).select_from(Driver))
        verify_count = session.scalar(select(func.count()).select_from(VerifyRequest))
        register_count = session.scalar(select(func.count()).select_from(RegisterRequest))

        print("Current counts:")
        print(f"  demo_users (role=user): {user_count or 0}")
        print(f"  drivers:                {driver_count or 0}")
        print(f"  verify_requests:        {verify_count or 0}")
        print(f"  register_requests:      {register_count or 0}")
        admin = session.scalar(
            select(DemoUser).where(DemoUser.username == DEMO_ADMIN_USERNAME)
        )
        print(f"  admin kept:             {admin is not None}")

        if not args.yes and not _confirm():
            print("Aborted.")
            return

        session.execute(delete(VerifyRequest))
        session.execute(delete(RegisterRequest))
        session.execute(delete(Driver))
        session.execute(delete(DemoUser).where(DemoUser.role == DEMO_ROLE_USER))
        session.commit()

        print("Done. demo dev data wiped (admin preserved).")
        print("Next: /demo/register — signup (username = driver_id, ví dụ D0001).")
    except Exception as exc:
        session.rollback()
        print(f"Reset failed: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        session.close()


if __name__ == "__main__":
    main()
