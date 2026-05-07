"""add discovery candidates table

Revision ID: 20260428_0003
Revises: 20260428_0002
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20260428_0003"
down_revision = "20260428_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discovery_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("keyword", sa.String(length=120), nullable=False),
        sa.Column("nickname", sa.String(length=160)),
        sa.Column("sec_uid", sa.String(length=255)),
        sa.Column("follower_text", sa.String(length=120)),
        sa.Column("signature_preview", sa.Text()),
        sa.Column("profile_url", sa.String(length=600), nullable=False),
        sa.Column("raw_card_json", sa.Text()),
        sa.Column("promoted_to_creator_id", sa.Integer(), sa.ForeignKey("creators.id")),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("discovery_candidates")
