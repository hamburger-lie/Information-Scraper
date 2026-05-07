"""add discovery source column

Revision ID: 20260428_0004
Revises: 20260428_0003
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20260428_0004"
down_revision = "20260428_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("discovery_candidates") as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(length=40), nullable=False, server_default="manual"))


def downgrade() -> None:
    with op.batch_alter_table("discovery_candidates") as batch_op:
        batch_op.drop_column("source")
