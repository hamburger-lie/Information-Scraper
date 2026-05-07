"""queue mode, status machine, and scrapfly usage tables

Revision ID: 20260428_0002
Revises: 20260427_0001
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa

revision = "20260428_0002"
down_revision = "20260427_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE creators SET status = 'pending' WHERE status IN ('pending_fetch', 'pending') OR status IS NULL")
    op.execute("UPDATE creators SET status = 'fetch_failed' WHERE status NOT IN ('pending', 'fetching', 'fetched', 'partial', 'fetch_failed', 'merged')")
    with op.batch_alter_table("creators", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("merged_to", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_creators_merged_to", "creators", ["merged_to"], ["id"])
        batch_op.alter_column("status", existing_type=sa.String(length=40), nullable=False)
        batch_op.create_check_constraint(
            "ck_creators_status",
            "status IN ('pending', 'fetching', 'fetched', 'partial', 'fetch_failed', 'merged')",
        )
    op.create_table(
        "scrapfly_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("called_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("endpoint", sa.String(80), nullable=False),
        sa.Column("cost", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id")),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "scrape_queue_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.String(64), nullable=False, unique=True),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("queued_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(40), nullable=False, server_default="queued"),
    )
    op.create_table(
        "scrape_queue_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("scrape_queue_items")
    op.drop_table("scrape_queue_runs")
    op.drop_table("scrapfly_usage")
    with op.batch_alter_table("creators", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_creators_status", type_="check")
        batch_op.drop_constraint("fk_creators_merged_to", type_="foreignkey")
        batch_op.drop_column("merged_to")
