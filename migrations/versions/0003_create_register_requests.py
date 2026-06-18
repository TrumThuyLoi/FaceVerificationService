"""Create register_requests audit table.

Revision ID: 0003_create_register_requests
Revises: 0002_create_verify_requests
Create Date: 2026-06-11

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_create_register_requests"
down_revision: Union[str, None] = "0002_create_verify_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "register_requests",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("driver_id", sa.String(length=64), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("input_image_path", sa.String(length=512), nullable=True),
        sa.Column("final_result", sa.String(length=32), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("processing_time_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id", name="uq_register_requests_request_id"),
    )
    op.create_index(
        "idx_register_requests_driver_id",
        "register_requests",
        ["driver_id"],
        unique=False,
    )
    op.create_index(
        "idx_register_requests_created_at",
        "register_requests",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_register_requests_created_at", table_name="register_requests")
    op.drop_index("idx_register_requests_driver_id", table_name="register_requests")
    op.drop_table("register_requests")
