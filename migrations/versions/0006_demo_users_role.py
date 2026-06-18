"""Add role to demo_users and seed admin account (PLAN 12.1).

Revision ID: 0006_demo_users_role
Revises: 0005_create_demo_users
Create Date: 2026-06-18

"""

from __future__ import annotations

import os
from typing import Sequence, Union

import bcrypt
import sqlalchemy as sa
from alembic import op

revision: str = "0006_demo_users_role"
down_revision: Union[str, None] = "0005_create_demo_users"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DEFAULT_ADMIN_PASSWORD = "admin-change-me"
_MIN_ADMIN_PASSWORD_LEN = 8


def _admin_password() -> str:
    raw = os.environ.get("DEMO_ADMIN_PASSWORD", _DEFAULT_ADMIN_PASSWORD).strip()
    if len(raw) < _MIN_ADMIN_PASSWORD_LEN:
        return _DEFAULT_ADMIN_PASSWORD
    return raw


def upgrade() -> None:
    op.add_column(
        "demo_users",
        sa.Column("role", sa.String(length=16), nullable=False, server_default="user"),
    )
    op.execute(sa.text("UPDATE demo_users SET role = 'user' WHERE role IS NULL"))

    admin_username = os.environ.get("DEMO_ADMIN_USERNAME", "admin").strip().lower()
    password_hash = bcrypt.hashpw(_admin_password().encode(), bcrypt.gensalt()).decode()

    bind = op.get_bind()
    exists = bind.execute(
        sa.text("SELECT 1 FROM demo_users WHERE username = :username"),
        {"username": admin_username},
    ).fetchone()
    if exists is None:
        bind.execute(
            sa.text(
                "INSERT INTO demo_users (username, password_hash, role) "
                "VALUES (:username, :password_hash, 'admin')"
            ),
            {"username": admin_username, "password_hash": password_hash},
        )


def downgrade() -> None:
    admin_username = os.environ.get("DEMO_ADMIN_USERNAME", "admin").strip().lower()
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM demo_users WHERE username = :username AND role = 'admin'"),
        {"username": admin_username},
    )
    op.drop_column("demo_users", "role")
