"""add bing discovery fields

Revision ID: 20260428_0005
Revises: 20260428_0004
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20260428_0005"
down_revision = "20260428_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("discovery_candidates") as batch_op:
        batch_op.add_column(sa.Column("search_query", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("search_snippet", sa.Text(), nullable=True))
        batch_op.create_unique_constraint(
            "uq_discovery_candidates_source_sec_uid",
            ["source", "sec_uid"],
        )


def downgrade() -> None:
    with op.batch_alter_table("discovery_candidates") as batch_op:
        batch_op.drop_constraint("uq_discovery_candidates_source_sec_uid", type_="unique")
        batch_op.drop_column("search_snippet")
        batch_op.drop_column("search_query")
