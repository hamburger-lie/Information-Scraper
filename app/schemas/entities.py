from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CreatorSeed(BaseModel):
    profile_url: str
    sec_uid: str | None = None
    douyin_id: str | None = None


class CreatorBulkCreate(BaseModel):
    items: list[CreatorSeed] | None = None
    profile_urls: list[str] | None = None


class CreatorRead(BaseModel):
    id: int
    nickname: str | None = None
    douyin_id: str | None = None
    sec_uid: str | None = None
    merged_to: int | None = None
    profile_url: str
    signature: str | None = None
    follower_count: int | None = None
    region: str | None = None
    verify_info: str | None = None
    gender: str | None = None
    niche_tags: str
    is_beauty_fashion: bool
    has_ecommerce: bool
    female_ratio: float | None = None
    female_ratio_source: str
    target_match_score: int
    target_match_reason: str
    search_keyword: str | None = None
    source: str | None = None
    scraped_at: datetime | None = None
    status: str
    model_config = ConfigDict(from_attributes=True)


class ContactRead(BaseModel):
    id: int
    creator_id: int
    contact_type: str
    contact_value: str
    context_snippet: str | None = None
    confidence: str
    source_field: str
    is_valid: bool
    model_config = ConfigDict(from_attributes=True)


class VideoMetaRead(BaseModel):
    id: int
    creator_id: int
    aweme_id: str | None = None
    desc: str
    hashtags: str
    mix_name: str | None = None
    create_time: int | None = None
    source: str
    fetched_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class ScrapeRunRequest(BaseModel):
    creator_ids: list[int] | None = None
    all_pending: bool = False
    max_concurrency: int = 1


class ScrapeRunResult(BaseModel):
    processed: list[int] = []
    failed: dict[int, str] = {}
    queued: int | None = None
    task_id: str | None = None


class ReliableEntryImportRequest(BaseModel):
    text: str | None = None
    source_url: str | None = None
    nickname: str | None = None


class DiscoveryCandidateRead(BaseModel):
    id: int
    source: str
    keyword: str
    nickname: str | None = None
    sec_uid: str | None = None
    follower_text: str | None = None
    signature_preview: str | None = None
    profile_url: str
    search_query: str | None = None
    search_snippet: str | None = None
    raw_card_json: str | None = None
    promoted_to_creator_id: int | None = None
    discovered_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class PipelineRunRequest(BaseModel):
    keywords: list[str]
    pages_per_keyword: int = 2
    concurrency: int = 3


class SearchTaskRead(BaseModel):
    id: int
    keywords: str
    status: str
    total_found: int
    total_scraped: int
    total_contacts: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class PipelineTaskStatus(BaseModel):
    task_id: int
    keywords: list[str]
    status: str
    total_found: int
    total_scraped: int
    total_contacts: int
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class OutreachCreate(BaseModel):
    creator_id: int
    contact_id: int | None = None
    channel: str
    operator: str | None = None
    status: str = "pending"
    note: str | None = None


class OutreachPatch(BaseModel):
    status: str | None = None
    note: str | None = None
    operator: str | None = None


class OutreachRead(OutreachCreate):
    id: int
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)
