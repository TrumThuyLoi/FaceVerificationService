"""Create verify_requests audit table.

Revision ID: 0002_create_verify_requests
Revises: 0001_create_drivers
Create Date: 2026-06-11

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_create_verify_requests"
down_revision: Union[str, None] = "0001_create_drivers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "verify_requests",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("driver_id", sa.String(length=64), nullable=False),
        sa.Column("input_image_path", sa.String(length=512), nullable=True),
        sa.Column("spoof_score", sa.Float(), nullable=True),
        sa.Column("similarity_score", sa.Float(), nullable=True),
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
        sa.UniqueConstraint("request_id", name="uq_verify_requests_request_id"),
    )
    op.create_index(
        "idx_verify_requests_driver_id",
        "verify_requests",
        ["driver_id"],
        unique=False,
    )
    op.create_index(
        "idx_verify_requests_created_at",
        "verify_requests",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_verify_requests_created_at", table_name="verify_requests")
    op.drop_index("idx_verify_requests_driver_id", table_name="verify_requests")
    op.drop_table("verify_requests")
