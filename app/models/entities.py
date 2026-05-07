from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Creator(TimestampMixin, Base):
    __tablename__ = "creators"
    __table_args__ = (
        UniqueConstraint("sec_uid", name="uq_creators_sec_uid"),
        CheckConstraint(
            "status IN ('pending', 'fetching', 'fetched', 'partial', 'fetch_failed', 'merged')",
            name="ck_creators_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nickname: Mapped[str | None] = mapped_column(String(160), nullable=True)
    douyin_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sec_uid: Mapped[str | None] = mapped_column(String(255), nullable=True)
    merged_to: Mapped[int | None] = mapped_column(ForeignKey("creators.id"), nullable=True)
    profile_url: Mapped[str] = mapped_column(String(600))
    avatar_url: Mapped[str | None] = mapped_column(String(600), nullable=True)
    signature: Mapped[str | None] = mapped_column(Text, nullable=True)
    follower_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    following_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_favorited: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aweme_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    verify_info: Mapped[str | None] = mapped_column(String(500), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(40), nullable=True)
    niche_tags: Mapped[str] = mapped_column(Text, default="[]")
    is_beauty_fashion: Mapped[bool] = mapped_column(Boolean, default=False)
    has_ecommerce: Mapped[bool] = mapped_column(Boolean, default=False)
    female_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    female_ratio_source: Mapped[str] = mapped_column(String(40), default="unknown")
    target_match_score: Mapped[int] = mapped_column(Integer, default=0)
    target_match_reason: Mapped[str] = mapped_column(Text, default="{}")
    search_keyword: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    raw_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="pending")

    contacts: Mapped[list["Contact"]] = relationship(back_populates="creator", cascade="all, delete-orphan")
    outreach: Mapped[list["Outreach"]] = relationship(back_populates="creator", cascade="all, delete-orphan")
    video_metas: Mapped[list["VideoMeta"]] = relationship(back_populates="creator", cascade="all, delete-orphan")


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_contacts_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id"))
    contact_type: Mapped[str] = mapped_column(String(40))
    contact_value: Mapped[str] = mapped_column(String(255))
    context_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[str] = mapped_column(String(20), default="medium")
    source_field: Mapped[str] = mapped_column(String(80), default="signature")
    is_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    dedup_key: Mapped[str] = mapped_column(String(600))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    creator: Mapped[Creator] = relationship(back_populates="contacts")


class Outreach(Base):
    __tablename__ = "outreach"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id"))
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(80))
    operator: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    creator: Mapped[Creator] = relationship(back_populates="outreach")


class VideoMeta(Base):
    __tablename__ = "video_metas"
    __table_args__ = (UniqueConstraint("creator_id", "aweme_id", name="uq_video_metas_creator_aweme"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id"))
    aweme_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    desc: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[str] = mapped_column(Text, default="[]")
    mix_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    create_time: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="aweme_post_xhr")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    creator: Mapped[Creator] = relationship(back_populates="video_metas")


class ScrapflyUsage(Base):
    __tablename__ = "scrapfly_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    endpoint: Mapped[str] = mapped_column(String(80))
    cost: Mapped[int] = mapped_column(Integer, default=0)
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id"), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)


class ScrapeQueueRun(Base):
    __tablename__ = "scrape_queue_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64), unique=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    queued_count: Mapped[int] = mapped_column(Integer, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="queued")


class ScrapeQueueItem(Base):
    __tablename__ = "scrape_queue_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64))
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DiscoveryCandidate(Base):
    __tablename__ = "discovery_candidates"
    __table_args__ = (UniqueConstraint("source", "sec_uid", name="uq_discovery_candidates_source_sec_uid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(40), default="manual")
    keyword: Mapped[str] = mapped_column(String(120))
    nickname: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sec_uid: Mapped[str | None] = mapped_column(String(255), nullable=True)
    follower_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    signature_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    profile_url: Mapped[str] = mapped_column(String(600))
    search_query: Mapped[str | None] = mapped_column(String(255), nullable=True)
    search_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_card_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    promoted_to_creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id"), nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SearchTask(Base):
    __tablename__ = "search_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    keywords: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    total_found: Mapped[int] = mapped_column(Integer, default=0)
    total_scraped: Mapped[int] = mapped_column(Integer, default=0)
    total_contacts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
