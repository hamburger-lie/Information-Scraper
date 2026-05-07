"""initial schema for local douyin outreach tool

Revision ID: 20260427_0001
Revises:
Create Date: 2026-04-27
"""

from alembic import op
import sqlalchemy as sa

revision = "20260427_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creators",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nickname", sa.String(160)),
        sa.Column("douyin_id", sa.String(120)),
        sa.Column("sec_uid", sa.String(255)),
        sa.Column("merged_to", sa.Integer(), sa.ForeignKey("creators.id")),
        sa.Column("profile_url", sa.String(600), nullable=False),
        sa.Column("avatar_url", sa.String(600)),
        sa.Column("signature", sa.Text()),
        sa.Column("follower_count", sa.Integer()),
        sa.Column("following_count", sa.Integer()),
        sa.Column("total_favorited", sa.Integer()),
        sa.Column("aweme_count", sa.Integer()),
        sa.Column("region", sa.String(120)),
        sa.Column("verify_info", sa.String(500)),
        sa.Column("niche_tags", sa.Text()),
        sa.Column("is_beauty_fashion", sa.Boolean()),
        sa.Column("has_ecommerce", sa.Boolean()),
        sa.Column("female_ratio", sa.Float()),
        sa.Column("female_ratio_source", sa.String(40)),
        sa.Column("target_match_score", sa.Integer()),
        sa.Column("target_match_reason", sa.Text()),
        sa.Column("raw_snapshot_json", sa.Text()),
        sa.Column("scraped_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("sec_uid", name="uq_creators_sec_uid"),
        sa.CheckConstraint("status IN ('pending', 'fetching', 'fetched', 'partial', 'fetch_failed', 'merged')", name="ck_creators_status"),
    )
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id"), nullable=False),
        sa.Column("contact_type", sa.String(40), nullable=False),
        sa.Column("contact_value", sa.String(255), nullable=False),
        sa.Column("context_snippet", sa.Text()),
        sa.Column("confidence", sa.String(20)),
        sa.Column("source_field", sa.String(80)),
        sa.Column("is_valid", sa.Boolean()),
        sa.Column("dedup_key", sa.String(600), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("dedup_key", name="uq_contacts_dedup_key"),
    )
    op.create_table(
        "outreach",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id"), nullable=False),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("contacts.id")),
        sa.Column("channel", sa.String(80), nullable=False),
        sa.Column("operator", sa.String(120)),
        sa.Column("contacted_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(40)),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "video_metas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id"), nullable=False),
        sa.Column("aweme_id", sa.String(120)),
        sa.Column("desc", sa.Text(), nullable=False),
        sa.Column("hashtags", sa.Text(), nullable=False),
        sa.Column("mix_name", sa.String(255)),
        sa.Column("create_time", sa.Integer()),
        sa.Column("source", sa.String(40)),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("creator_id", "aweme_id", name="uq_video_metas_creator_aweme"),
    )
    op.create_table(
        "scrapfly_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("called_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("endpoint", sa.String(80), nullable=False),
        sa.Column("cost", sa.Integer(), nullable=False),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id")),
        sa.Column("success", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "scrape_queue_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.String(64), nullable=False, unique=True),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("queued_count", sa.Integer(), nullable=False),
        sa.Column("processed_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
    )
    op.create_table(
        "scrape_queue_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("creator_id", sa.Integer(), sa.ForeignKey("creators.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("scrape_queue_items")
    op.drop_table("scrape_queue_runs")
    op.drop_table("scrapfly_usage")
    op.drop_table("video_metas")
    op.drop_table("outreach")
    op.drop_table("contacts")
    op.drop_table("creators")
