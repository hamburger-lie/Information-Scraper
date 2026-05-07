import asyncio
import csv
import io
import json
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from uuid import uuid4
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Global lock: Scrapfly fetches run in parallel, but DB writes are serialized
_DB_WRITE_LOCK = threading.Lock()

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.models import Contact, Creator, DiscoveryCandidate, Outreach, ScrapflyUsage, ScrapeQueueItem, ScrapeQueueRun, SearchTask, VideoMeta
from app.schemas.entities import (
    ContactRead,
    DiscoveryCandidateRead,
    CreatorBulkCreate,
    CreatorRead,
    OutreachCreate,
    OutreachPatch,
    OutreachRead,
    PipelineRunRequest,
    PipelineTaskStatus,
    ReliableEntryImportRequest,
    ScrapeRunRequest,
    ScrapeRunResult,
    SearchTaskRead,
    VideoMetaRead,
)
from app.services.audience_enricher import FemaleRatioResult, infer_female_ratio_from_content
from app.services.contact_extraction import extract_contacts
from app.services.douyin_fetcher import DouyinProfileFetcher
from app.services.pipeline import Pipeline
from app.services.rate_limiter import RateLimiter
from app.services.reliable_entry_extractor import RELIABLE_ENTRY_SOURCE, extract_reliable_entries, fetch_public_page_text
from app.services.target_filter import detect_beauty_fashion, detect_ecommerce, score_target_match
from app.services.video_meta_fetcher import DouyinVideoMetaFetcher, build_content_corpus

router = APIRouter()

VALID_CREATOR_STATUSES = {"pending", "fetching", "fetched", "partial", "fetch_failed", "merged"}
QUEUE_TASKS: dict[str, "QueueTaskState"] = {}
LATEST_QUEUE_TASK_ID: str | None = None
PIPELINE_TASKS: dict[int, PipelineTaskStatus] = {}


@dataclass
class QueueItemLog:
    creator_id: int
    started_at: str
    finished_at: str | None = None
    success: bool = False
    error: str | None = None


@dataclass
class QueueTaskState:
    task_id: str
    creator_ids: list[int]
    queued: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    processed_count: int = 0
    failed_count: int = 0
    status: str = "queued"
    item_logs: list[QueueItemLog] = field(default_factory=list)


def _save(db: Session, item):
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _status_from_video_outcome(video_count: int, video_error: str | None, video_required: bool = True) -> str:
    if not video_required:
        return "fetched"
    if video_error or video_count < 5:
        return "partial"
    return "fetched"


def _sanitize_url(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, "***" if k == "key" else v) for k, v in parse_qsl(parts.query, keep_blank_values=True)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _sanitize_fetch_log(fetch_log: dict) -> dict:
    sanitized = {"attempts": []}
    for attempt in fetch_log.get("attempts", []):
        item = dict(attempt)
        if "request_url" in item:
            item["request_url"] = _sanitize_url(item["request_url"])
        sanitized["attempts"].append(item)
    if "user_preview" in fetch_log:
        sanitized["user_preview"] = fetch_log["user_preview"]
    return sanitized


def _sanitize_error_message(message: str | None) -> str | None:
    if not message:
        return message
    return message.replace(settings.scrapfly_api_key or "", "***")


def _sanitize_debug_map(payload: dict | None) -> dict | None:
    if not payload:
        return payload
    sanitized = dict(payload)
    if sanitized.get("request_url"):
        sanitized["request_url"] = _sanitize_url(sanitized["request_url"])
    if sanitized.get("matched_xhr_url"):
        sanitized["matched_xhr_url"] = _sanitize_url(sanitized["matched_xhr_url"])
    if sanitized.get("error"):
        sanitized["error"] = _sanitize_error_message(sanitized["error"])
    return sanitized


def _today_scrapfly_used(db: Session) -> int:
    today = date.today().isoformat()
    total = (
        db.query(func.coalesce(func.sum(ScrapflyUsage.cost), 0))
        .filter(func.date(ScrapflyUsage.called_at) == today)
        .scalar()
    )
    return int(total or 0)


def _log_scrapfly_usage(db: Session, creator_id: int, endpoint: str, cost: int, success: bool) -> None:
    db.add(
        ScrapflyUsage(
            endpoint=endpoint,
            cost=cost,
            creator_id=creator_id,
            success=success,
        )
    )


def _record_profile_scrapfly_usage(db: Session, creator_id: int, fetch_log: dict, success: bool) -> None:
    for attempt in fetch_log.get("attempts", []):
        if attempt.get("method") != "scrapfly":
            continue
        cost = int(attempt.get("api_cost") or 0)
        _log_scrapfly_usage(db, creator_id, "profile", cost, success and not attempt.get("error"))


def _record_video_scrapfly_usage(db: Session, creator_id: int, debug: dict | None, success: bool) -> None:
    if not debug or not debug.get("request_url"):
        return
    cost = int(debug.get("api_cost") or 0)
    _log_scrapfly_usage(db, creator_id, "aweme_post", cost, success)


def _apply_profile_to_creator(db: Session, creator: Creator, profile) -> dict:
    creator.nickname = profile.nickname
    creator.douyin_id = profile.douyin_id
    creator.sec_uid = profile.sec_uid or creator.sec_uid
    creator.avatar_url = profile.avatar_url
    creator.signature = profile.signature
    creator.follower_count = profile.follower_count
    creator.following_count = profile.following_count
    creator.total_favorited = profile.total_favorited
    creator.aweme_count = profile.aweme_count
    creator.region = profile.region
    creator.verify_info = profile.verify_info
    creator.raw_snapshot_json = json.dumps(profile.raw_snapshot_json, ensure_ascii=False)
    creator.scraped_at = profile.scraped_at

    beauty = detect_beauty_fashion(profile.signature or "", profile.nickname or "", profile.verify_info or "")
    creator.is_beauty_fashion = beauty.is_match
    creator.niche_tags = json.dumps(beauty.niche_tags, ensure_ascii=False)
    creator.has_ecommerce = detect_ecommerce(profile.raw_snapshot_json.get("user", profile.raw_snapshot_json), profile.verify_info or "")

    extracted = extract_contacts(profile.signature or "", "signature")
    for item in extracted:
        dedup_key = f"{creator.id}:{item.contact_type}:{item.contact_value.lower()}"
        exists = db.query(Contact).filter(Contact.dedup_key == dedup_key).first()
        if exists:
            continue
        db.add(
            Contact(
                creator_id=creator.id,
                contact_type=item.contact_type,
                contact_value=item.contact_value,
                context_snippet=item.context_snippet,
                confidence=item.confidence,
                source_field=item.source_field,
                dedup_key=dedup_key,
            )
        )
    db.flush()

    video_fetcher = DouyinVideoMetaFetcher(
        scrapfly_api_key=settings.scrapfly_api_key,
        delay_seconds=settings.scrapfly_video_delay_seconds,
    )
    db.query(VideoMeta).filter(VideoMeta.creator_id == creator.id).delete()
    videos = []
    video_fetch_debug = None
    video_error = None
    if settings.scrapfly_fetch_video_meta and creator.sec_uid:
        try:
            videos = video_fetcher.fetch_recent(creator.sec_uid, limit=20)
            video_fetch_debug = _sanitize_debug_map(video_fetcher.last_fetch_debug)
            _record_video_scrapfly_usage(db, creator.id, video_fetch_debug, True)
        except Exception as exc:
            video_fetch_debug = _sanitize_debug_map(video_fetcher.last_fetch_debug) or {"error": str(exc)}
            _record_video_scrapfly_usage(db, creator.id, video_fetch_debug, False)
            video_error = _sanitize_error_message(str(exc))
            videos = []
    for video in videos:
        db.add(
            VideoMeta(
                creator_id=creator.id,
                aweme_id=video.aweme_id,
                desc=video.desc,
                hashtags=json.dumps(video.hashtags, ensure_ascii=False),
                mix_name=video.mix_name,
                create_time=video.create_time,
                source=video.source,
            )
        )

    if settings.scrapfly_fetch_video_meta and len(videos) >= 5:
        corpus = build_content_corpus(videos)
        female = infer_female_ratio_from_content(corpus)
    else:
        reason = "video sample < 5" if settings.scrapfly_fetch_video_meta else "video meta disabled for faster contact extraction"
        female = FemaleRatioResult(None, "unknown", "low", {"message": reason})
    creator.female_ratio = female.female_ratio
    creator.female_ratio_source = female.source
    creator.status = _status_from_video_outcome(
        len(videos),
        video_error,
        video_required=settings.scrapfly_fetch_video_meta,
    )

    has_contact = any(item.confidence in {"high", "medium"} for item in extracted)
    score = score_target_match(
        is_beauty_fashion=creator.is_beauty_fashion,
        has_ecommerce=creator.has_ecommerce,
        follower_count=creator.follower_count,
        female_ratio=creator.female_ratio,
        has_contact=has_contact,
    )
    creator.target_match_score = score.score
    creator.target_match_reason = json.dumps(
        {
            **score.reason,
            "beauty_keywords": beauty.matched_keywords,
            "negative_keywords": beauty.negative_keywords,
            "female_ratio_reason": female.reason,
            "html_path": profile.html_path,
            "fetch_log": _sanitize_fetch_log(profile.fetch_log),
            "video_fetch_debug": video_fetch_debug,
            "last_error": video_error,
        },
        ensure_ascii=False,
    )
    return {
        "videos_count": len(videos),
        "video_error": video_error,
        "status": creator.status,
    }


def _creator_ids_for_payload(db: Session, payload: ScrapeRunRequest) -> list[int]:
    query = db.query(Creator)
    if payload.creator_ids:
        return [item.id for item in query.filter(Creator.id.in_(payload.creator_ids)).order_by(Creator.id.asc()).all()]
    if payload.all_pending:
        return [
            item.id
            for item in query.filter(Creator.status.in_(["pending", "fetch_failed"])).order_by(Creator.id.asc()).all()
        ]
    raise HTTPException(status_code=400, detail="creator_ids or all_pending is required")


def _promote_discovery_candidate(db: Session, item: DiscoveryCandidate) -> Creator:
    existing = None
    if item.sec_uid:
        existing = db.query(Creator).filter(Creator.sec_uid == item.sec_uid).order_by(Creator.id.asc()).first()
    if existing:
        item.promoted_to_creator_id = existing.id
        db.commit()
        db.refresh(existing)
        return existing
    creator = Creator(profile_url=item.profile_url, sec_uid=item.sec_uid, nickname=item.nickname, status="pending")
    db.add(creator)
    db.commit()
    db.refresh(creator)
    item.promoted_to_creator_id = creator.id
    db.commit()
    db.refresh(item)
    return creator


def _create_discovery_candidate_read_payload(row: DiscoveryCandidate) -> dict:
    return DiscoveryCandidateRead.model_validate(row).model_dump()


def _process_creator_sync(creator_id: int) -> tuple[bool, str | None]:
    fetcher = DouyinProfileFetcher(
        scrapfly_api_key=settings.scrapfly_api_key,
        delay_seconds=settings.scrapfly_profile_delay_seconds,
    )

    # Step 1: Mark as fetching (quick write, low contention)
    with _DB_WRITE_LOCK:
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            if not creator:
                return False, "creator not found"
            profile_url = creator.profile_url
            creator.status = "fetching"
            db.commit()
        finally:
            db.close()

    # Step 2: Fetch from Scrapfly — runs OUTSIDE the lock, fully parallel
    try:
        profile = fetcher.fetch(profile_url)
    except Exception as exc:
        with _DB_WRITE_LOCK:
            db = SessionLocal()
            try:
                creator = db.get(Creator, creator_id)
                if creator:
                    creator.status = "fetch_failed"
                    creator.target_match_reason = json.dumps(
                        {"last_error": _sanitize_error_message(str(exc))}, ensure_ascii=False
                    )
                    db.commit()
                    _record_profile_scrapfly_usage(db, creator_id, fetcher.last_fetch_log, False)
                    db.commit()
            finally:
                db.close()
        return False, _sanitize_error_message(str(exc))

    # Step 3: Write result to DB (serialized via lock)
    with _DB_WRITE_LOCK:
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            duplicate = None
            if profile.sec_uid:
                duplicate = (
                    db.query(Creator)
                    .filter(Creator.sec_uid == profile.sec_uid, Creator.id != creator_id)
                    .order_by(Creator.id.asc())
                    .first()
                )
            target_creator = duplicate or creator
            _record_profile_scrapfly_usage(db, target_creator.id, fetcher.last_fetch_log, True)
            if duplicate:
                _apply_profile_to_creator(db, target_creator, profile)
                creator.status = "merged"
                creator.merged_to = duplicate.id
                creator.scraped_at = _utc_now()
                creator.target_match_reason = json.dumps(
                    {
                        "merge_target_id": duplicate.id,
                        "merge_sec_uid": profile.sec_uid,
                        "message": "duplicate sec_uid merged into existing creator",
                    },
                    ensure_ascii=False,
                )
            else:
                _apply_profile_to_creator(db, creator, profile)
            db.commit()
            return True, None
        except Exception as exc:
            db.rollback()
            creator = db.get(Creator, creator_id)
            if creator:
                creator.status = "fetch_failed"
                creator.target_match_reason = json.dumps(
                    {"last_error": _sanitize_error_message(str(exc))}, ensure_ascii=False
                )
                db.commit()
            return False, _sanitize_error_message(str(exc))
        finally:
            db.close()


def _persist_queue_run(db: Session, state: QueueTaskState) -> None:
    row = db.query(ScrapeQueueRun).filter(ScrapeQueueRun.task_id == state.task_id).first()
    if not row:
        row = ScrapeQueueRun(task_id=state.task_id)
        db.add(row)
    row.started_at = state.started_at
    row.finished_at = state.finished_at
    row.queued_count = state.queued
    row.processed_count = state.processed_count
    row.failed_count = state.failed_count
    row.status = state.status
    db.commit()


async def _run_queue_task(task_id: str, creator_ids: list[int], max_concurrency: int) -> None:
    state = QUEUE_TASKS[task_id]
    state.status = "running"
    state.started_at = _utc_now()
    db = SessionLocal()
    try:
        _persist_queue_run(db, state)
    finally:
        db.close()

    semaphore = asyncio.Semaphore(max_concurrency)
    start_gate = asyncio.Lock()
    rate_limiter = RateLimiter(delay_seconds=3)

    async def worker(creator_id: int) -> None:
        async with semaphore:
            async with start_gate:
                await asyncio.to_thread(rate_limiter.wait)
                started_at = _utc_now()
            item = QueueItemLog(creator_id=creator_id, started_at=started_at.isoformat())
            state.item_logs.append(item)
            success, error = await asyncio.to_thread(_process_creator_sync, creator_id)
            item.finished_at = _utc_now().isoformat()
            item.success = success
            item.error = error
            if success:
                state.processed_count += 1
            else:
                state.failed_count += 1
            db = SessionLocal()
            try:
                db.add(
                    ScrapeQueueItem(
                        task_id=task_id,
                        creator_id=creator_id,
                        started_at=started_at,
                        finished_at=datetime.fromisoformat(item.finished_at),
                        success=success,
                        error=error,
                    )
                )
                row = db.query(ScrapeQueueRun).filter(ScrapeQueueRun.task_id == task_id).first()
                if row:
                    row.processed_count = state.processed_count
                    row.failed_count = state.failed_count
                    row.status = state.status
                db.commit()
            finally:
                db.close()

    await asyncio.gather(*(worker(creator_id) for creator_id in creator_ids))
    state.finished_at = _utc_now()
    state.status = "completed"
    db = SessionLocal()
    try:
        _persist_queue_run(db, state)
    finally:
        db.close()


async def _schedule_queue_task(task_id: str, creator_ids: list[int], max_concurrency: int) -> None:
    asyncio.create_task(_run_queue_task(task_id, creator_ids, max_concurrency))


async def _run_pipeline_task(task_id: int, keywords: list[str], pages_per_keyword: int, concurrency: int) -> None:
    db = SessionLocal()
    try:
        task = db.get(SearchTask, task_id)
        if task:
            PIPELINE_TASKS[task_id] = PipelineTaskStatus(
                task_id=task_id,
                keywords=keywords,
                status=task.status,
                total_found=task.total_found,
                total_scraped=task.total_scraped,
                total_contacts=task.total_contacts,
                started_at=task.started_at,
                finished_at=task.finished_at,
            )
    finally:
        db.close()

    pipeline = Pipeline(process_creator=_process_creator_sync)
    try:
        await pipeline.run(keywords, pages_per_keyword=pages_per_keyword, concurrency=concurrency, task_id=task_id)
    except Exception as exc:
        db = SessionLocal()
        try:
            task = db.get(SearchTask, task_id)
            if task:
                PIPELINE_TASKS[task_id] = PipelineTaskStatus(
                    task_id=task.id,
                    keywords=keywords,
                    status=task.status,
                    total_found=task.total_found,
                    total_scraped=task.total_scraped,
                    total_contacts=task.total_contacts,
                    error=_sanitize_error_message(str(exc)),
                    started_at=task.started_at,
                    finished_at=task.finished_at,
                )
        finally:
            db.close()
        raise

    db = SessionLocal()
    try:
        task = db.get(SearchTask, task_id)
        if task:
            PIPELINE_TASKS[task_id] = PipelineTaskStatus(
                task_id=task.id,
                keywords=keywords,
                status=task.status,
                total_found=task.total_found,
                total_scraped=task.total_scraped,
                total_contacts=task.total_contacts,
                started_at=task.started_at,
                finished_at=task.finished_at,
            )
    finally:
        db.close()


async def _schedule_pipeline_task(task_id: int, keywords: list[str], pages_per_keyword: int, concurrency: int) -> None:
    asyncio.create_task(_run_pipeline_task(task_id, keywords, pages_per_keyword, concurrency))


@router.post("/creators/bulk", response_model=list[CreatorRead])
def bulk_create_creators(payload: CreatorBulkCreate, db: Session = Depends(get_db)):
    created = []
    seeds = payload.items or [type("Seed", (), {"profile_url": url, "sec_uid": None, "douyin_id": None}) for url in (payload.profile_urls or [])]
    for seed in seeds:
        existing = None
        if seed.sec_uid:
            existing = db.query(Creator).filter(Creator.sec_uid == seed.sec_uid).first()
        if existing:
            created.append(existing)
            continue
        creator = Creator(profile_url=seed.profile_url, sec_uid=seed.sec_uid, douyin_id=seed.douyin_id, status="pending")
        db.add(creator)
        created.append(creator)
    db.commit()
    for creator in created:
        db.refresh(creator)
    return created


@router.get("/creators", response_model=list[CreatorRead])
def list_creators(
    is_beauty_fashion: bool | None = Query(default=None),
    has_ecommerce: bool | None = Query(default=None),
    min_followers: int | None = None,
    max_followers: int | None = None,
    min_female_ratio: float | None = None,
    min_score: int | None = None,
    has_contact: bool | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(Creator)
    if is_beauty_fashion is not None:
        query = query.filter(Creator.is_beauty_fashion == is_beauty_fashion)
    if has_ecommerce is not None:
        query = query.filter(Creator.has_ecommerce == has_ecommerce)
    if min_followers is not None:
        query = query.filter(Creator.follower_count >= min_followers)
    if max_followers is not None:
        query = query.filter(Creator.follower_count <= max_followers)
    if min_female_ratio is not None:
        query = query.filter(Creator.female_ratio >= min_female_ratio)
    if min_score is not None:
        query = query.filter(Creator.target_match_score >= min_score)
    if has_contact is True:
        query = query.join(Contact).filter(Contact.is_valid.is_(True))
    return query.order_by(Creator.target_match_score.desc(), Creator.id.desc()).all()


@router.get("/creators/{creator_id}", response_model=CreatorRead)
def get_creator(creator_id: int, db: Session = Depends(get_db)):
    item = db.get(Creator, creator_id)
    if not item:
        raise HTTPException(status_code=404, detail="creator not found")
    return item


@router.get("/contacts", response_model=list[ContactRead])
def list_contacts(type: str | None = None, confidence: str | None = None, db: Session = Depends(get_db)):
    query = db.query(Contact)
    if type:
        query = query.filter(Contact.contact_type == type)
    if confidence:
        query = query.filter(Contact.confidence == confidence)
    return query.order_by(Contact.id.desc()).all()


@router.get("/creators/{creator_id}/contacts", response_model=list[ContactRead])
def list_creator_contacts(creator_id: int, db: Session = Depends(get_db)):
    return db.query(Contact).filter(Contact.creator_id == creator_id).order_by(Contact.id.desc()).all()


@router.get("/creators/{creator_id}/video-metas", response_model=list[VideoMetaRead])
def list_creator_video_metas(creator_id: int, db: Session = Depends(get_db)):
    return db.query(VideoMeta).filter(VideoMeta.creator_id == creator_id).order_by(VideoMeta.id.desc()).all()


@router.post("/discovery/reliable/import")
def import_reliable_entries(payload: ReliableEntryImportRequest, db: Session = Depends(get_db)):
    chunks: list[str] = []
    if payload.text:
        chunks.append(payload.text)
    if payload.source_url:
        chunks.append(payload.source_url)
        if not extract_reliable_entries(payload.source_url):
            try:
                chunks.append(fetch_public_page_text(payload.source_url))
            except Exception as exc:
                return JSONResponse(
                    status_code=422,
                    content={"error": _sanitize_error_message(str(exc)), "source_url": payload.source_url, "count": 0, "items": []},
                )

    if not chunks:
        raise HTTPException(status_code=400, detail="text or source_url is required")

    entries = extract_reliable_entries("\n".join(chunks))
    rows: list[DiscoveryCandidate] = []
    for entry in entries:
        row = DiscoveryCandidate(
            source=RELIABLE_ENTRY_SOURCE,
            keyword=payload.source_url or "direct_input",
            nickname=payload.nickname,
            sec_uid=entry.sec_uid,
            follower_text=None,
            signature_preview=f"可靠入口：{entry.source_kind}",
            profile_url=entry.profile_url,
            raw_card_json=json.dumps(
                {
                    "source_url": payload.source_url,
                    "source_kind": entry.source_kind,
                    "raw_match": entry.raw_match,
                },
                ensure_ascii=False,
            ),
            discovered_at=entry.discovered_at,
        )
        db.add(row)
        rows.append(row)
    db.commit()
    for row in rows:
        db.refresh(row)

    return {
        "source": RELIABLE_ENTRY_SOURCE,
        "count": len(rows),
        "items": [_create_discovery_candidate_read_payload(row) for row in rows],
    }


@router.post("/discovery/{candidate_id}/promote", response_model=CreatorRead)
def promote_discovery_candidate(candidate_id: int, db: Session = Depends(get_db)):
    item = db.get(DiscoveryCandidate, candidate_id)
    if not item:
        raise HTTPException(status_code=404, detail="discovery candidate not found")
    creator = _promote_discovery_candidate(db, item)
    return creator


@router.post("/scrape/run", response_model=ScrapeRunResult)
async def run_scrape(payload: ScrapeRunRequest, db: Session = Depends(get_db)):
    if payload.max_concurrency < 1 or payload.max_concurrency > 10:
        raise HTTPException(status_code=400, detail="max_concurrency must be between 1 and 10")

    today_used = _today_scrapfly_used(db)
    if today_used >= settings.scrapfly_daily_budget:
        return JSONResponse(status_code=429, content={"error": "budget_exhausted", "today_used": today_used})

    creator_ids = _creator_ids_for_payload(db, payload)
    if payload.all_pending:
        task_id = uuid4().hex
        state = QueueTaskState(task_id=task_id, creator_ids=creator_ids, queued=len(creator_ids))
        QUEUE_TASKS[task_id] = state
        global LATEST_QUEUE_TASK_ID
        LATEST_QUEUE_TASK_ID = task_id
        db.add(
            ScrapeQueueRun(
                task_id=task_id,
                queued_count=len(creator_ids),
                processed_count=0,
                failed_count=0,
                status="queued",
            )
        )
        db.commit()
        await _schedule_queue_task(task_id, creator_ids, payload.max_concurrency)
        return ScrapeRunResult(queued=len(creator_ids), task_id=task_id)

    processed: list[int] = []
    failed: dict[int, str] = {}
    for creator_id in creator_ids:
        success, error = await asyncio.to_thread(_process_creator_sync, creator_id)
        if success:
            processed.append(creator_id)
        else:
            failed[creator_id] = error or "unknown error"
    return ScrapeRunResult(processed=processed, failed=failed)


@router.get("/export/contacts.csv")
def export_contacts_csv(db: Session = Depends(get_db)):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["nickname", "contact_type", "contact_value", "confidence", "profile_url", "target_match_score"])
    rows = (
        db.query(Creator, Contact)
        .join(Contact, Contact.creator_id == Creator.id)
        .filter(Contact.is_valid.is_(True))
        .order_by(Creator.target_match_score.desc())
        .all()
    )
    for creator, contact in rows:
        writer.writerow([creator.nickname or "", contact.contact_type, contact.contact_value, contact.confidence, creator.profile_url, creator.target_match_score])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": "attachment; filename=contacts.csv"})


@router.get("/export/creators.csv")
def export_creators_csv(db: Session = Depends(get_db)):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "nickname",
            "douyin_id",
            "sec_uid",
            "follower_count",
            "signature",
            "status",
            "search_keyword",
            "source",
            "is_beauty_fashion",
            "has_ecommerce",
            "target_match_score",
            "email",
            "wechat",
            "qq",
            "phone",
            "profile_url",
        ]
    )
    rows = db.query(Creator).order_by(Creator.target_match_score.desc(), Creator.id.desc()).all()
    creator_ids = [item.id for item in rows]
    contacts_by_creator: dict[int, list[Contact]] = {}
    if creator_ids:
        for contact in db.query(Contact).filter(Contact.creator_id.in_(creator_ids), Contact.is_valid.is_(True)).all():
            contacts_by_creator.setdefault(contact.creator_id, []).append(contact)
    for creator in rows:
        contacts = contacts_by_creator.get(creator.id, [])

        def values(contact_type: str) -> str:
            return " / ".join(item.contact_value for item in contacts if item.contact_type == contact_type)

        writer.writerow(
            [
                creator.nickname or "",
                creator.douyin_id or "",
                creator.sec_uid or "",
                creator.follower_count or "",
                (creator.signature or "").replace("\r", " ").replace("\n", " "),
                creator.status,
                creator.search_keyword or "",
                creator.source or "",
                "yes" if creator.is_beauty_fashion else "no",
                "yes" if creator.has_ecommerce else "no",
                creator.target_match_score,
                values("email"),
                values("wechat"),
                values("qq"),
                values("phone"),
                creator.profile_url,
            ]
        )
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=creators.csv"},
    )


@router.post("/pipeline/run", response_model=PipelineTaskStatus)
async def run_pipeline(payload: PipelineRunRequest, db: Session = Depends(get_db)):
    keywords = [item.strip() for item in payload.keywords if item and item.strip()]
    if not keywords:
        raise HTTPException(status_code=400, detail="keywords is required")
    if payload.concurrency < 1 or payload.concurrency > 10:
        raise HTTPException(status_code=400, detail="concurrency must be between 1 and 10")

    task = SearchTask(keywords=json.dumps(keywords, ensure_ascii=False), status="queued")
    db.add(task)
    db.commit()
    db.refresh(task)

    state = PipelineTaskStatus(
        task_id=task.id,
        keywords=keywords,
        status="queued",
        total_found=0,
        total_scraped=0,
        total_contacts=0,
    )
    PIPELINE_TASKS[task.id] = state
    await _schedule_pipeline_task(task.id, keywords, payload.pages_per_keyword, payload.concurrency)
    return state


@router.get("/pipeline/status/{task_id}", response_model=PipelineTaskStatus)
def get_pipeline_status(task_id: int, db: Session = Depends(get_db)):
    task = db.get(SearchTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="pipeline task not found")
    cached = PIPELINE_TASKS.get(task_id)
    return PipelineTaskStatus(
        task_id=task.id,
        keywords=json.loads(task.keywords or "[]"),
        status=task.status,
        total_found=task.total_found,
        total_scraped=task.total_scraped,
        total_contacts=task.total_contacts,
        error=cached.error if cached else None,
        started_at=task.started_at,
        finished_at=task.finished_at,
    )


@router.get("/search-tasks", response_model=list[SearchTaskRead])
def list_search_tasks(db: Session = Depends(get_db)):
    return db.query(SearchTask).order_by(SearchTask.id.desc()).all()


@router.post("/outreach", response_model=OutreachRead)
def create_outreach(payload: OutreachCreate, db: Session = Depends(get_db)):
    creator = db.get(Creator, payload.creator_id)
    if not creator:
        raise HTTPException(status_code=404, detail="creator not found")
    contacted_at = _utc_now() if payload.status == "contacted" else None
    return _save(db, Outreach(**payload.model_dump(), contacted_at=contacted_at))


@router.patch("/outreach/{outreach_id}", response_model=OutreachRead)
def update_outreach(outreach_id: int, payload: OutreachPatch, db: Session = Depends(get_db)):
    item = db.get(Outreach, outreach_id)
    if not item:
        raise HTTPException(status_code=404, detail="outreach not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    if item.status == "contacted" and item.contacted_at is None:
        item.contacted_at = _utc_now()
    return _save(db, item)
