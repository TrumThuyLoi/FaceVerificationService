"""Rename verify_requests.spoof_score to live_score.

Revision ID: 0004_rename_live_score
Revises: 0003_create_register_requests
Create Date: 2026-06-15

"""

from typing import Sequence, Union

from alembic import op

revision: str = "0004_rename_live_score"
down_revision: Union[str, None] = "0003_create_register_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("verify_requests", "spoof_score", new_column_name="live_score")


def downgrade() -> None:
    op.alter_column("verify_requests", "live_score", new_column_name="spoof_score")
