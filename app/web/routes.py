import json
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api import routes as api_routes
from app.core.config import settings
from app.core.database import get_db
from app.models import Contact, Creator, DiscoveryCandidate, Outreach, ScrapflyUsage, ScrapeQueueRun, SearchTask, VideoMeta
from app.services.douyin_fetcher import DouyinProfileFetcher

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="app/templates")


def _dashboard_context(db: Session) -> dict:
    status_counts = {status: 0 for status in ("pending", "fetching", "fetched", "partial", "fetch_failed", "merged")}
    for status, count in db.query(Creator.status, func.count(Creator.id)).group_by(Creator.status).all():
        status_counts[status] = count
    today = date.today().isoformat()
    today_used = (
        db.query(func.coalesce(func.sum(ScrapflyUsage.cost), 0))
        .filter(func.date(ScrapflyUsage.called_at) == today)
        .scalar()
    ) or 0
    today_scraped = (
        db.query(func.count(Creator.id))
        .filter(Creator.scraped_at.is_not(None))
        .filter(func.date(Creator.scraped_at) == today)
        .scalar()
    ) or 0
    failed_rows = db.query(Creator).filter(Creator.status == "fetch_failed").order_by(Creator.updated_at.desc()).limit(10).all()
    failed_items = []
    for item in failed_rows:
        reason = json.loads(item.target_match_reason or "{}")
        failed_items.append(
            {
                "id": item.id,
                "nickname": item.nickname or "待抓取",
                "sec_uid": item.sec_uid or "",
                "error": reason.get("last_error") or "未知错误",
                "failed_at": item.updated_at,
            }
        )
    latest_task = None
    if api_routes.LATEST_QUEUE_TASK_ID and api_routes.LATEST_QUEUE_TASK_ID in api_routes.QUEUE_TASKS:
        latest_task = api_routes.QUEUE_TASKS[api_routes.LATEST_QUEUE_TASK_ID]
    else:
        latest_task = db.query(ScrapeQueueRun).order_by(ScrapeQueueRun.id.desc()).first()
    latest_task_view = None
    if latest_task:
        latest_task_view = {
            "task_id": latest_task.task_id,
            "started_at": latest_task.started_at,
            "finished_at": latest_task.finished_at,
            "queued_count": getattr(latest_task, "queued_count", getattr(latest_task, "queued", 0)),
            "processed_count": latest_task.processed_count,
            "failed_count": latest_task.failed_count,
            "status": latest_task.status,
        }
    creators_with_contact = (
        db.query(func.count(func.distinct(Contact.creator_id)))
        .filter(Contact.is_valid.is_(True))
        .scalar()
    ) or 0
    recent_search_tasks = db.query(SearchTask).order_by(SearchTask.id.desc()).limit(10).all()
    return {
        "creators": db.query(Creator).count(),
        "contacts": db.query(Contact).count(),
        "outreach": db.query(Outreach).count(),
        "status_counts": status_counts,
        "today_scraped": today_scraped,
        "today_used": int(today_used),
        "daily_budget": settings.scrapfly_daily_budget,
        "budget_ratio": round((int(today_used) / settings.scrapfly_daily_budget) * 100, 1) if settings.scrapfly_daily_budget else 0,
        "contact_hit_rate": round((creators_with_contact / max(db.query(Creator).count(), 1)) * 100, 1) if db.query(Creator).count() else 0,
        "failed_items": failed_items,
        "latest_task": latest_task_view,
        "recent_search_tasks": recent_search_tasks,
    }


@router.get("")
def admin_home(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "dashboard.html", _dashboard_context(db))


@router.get("/dashboard")
def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "dashboard.html", _dashboard_context(db))


@router.get("/creators")
def creators(
    request: Request,
    min_score: int | None = None,
    has_contact: int | None = None,
    is_beauty_fashion: int | None = None,
    min_followers: int | None = None,
    max_followers: int | None = None,
    sort_by: str = "score",
    db: Session = Depends(get_db),
):
    query = db.query(Creator)
    if min_score is not None:
        query = query.filter(Creator.target_match_score >= min_score)
    if has_contact:
        query = query.join(Contact).filter(Contact.is_valid.is_(True))
    if is_beauty_fashion is not None:
        query = query.filter(Creator.is_beauty_fashion == bool(is_beauty_fashion))
    if min_followers is not None:
        query = query.filter(Creator.follower_count >= min_followers)
    if max_followers is not None:
        query = query.filter(Creator.follower_count <= max_followers)
    if sort_by == "followers":
        query = query.order_by(Creator.follower_count.desc().nullslast(), Creator.id.desc())
    elif sort_by == "created_at":
        query = query.order_by(Creator.created_at.desc(), Creator.id.desc())
    else:
        query = query.order_by(Creator.target_match_score.desc(), Creator.id.desc())
    items = query.all()
    total_creators = db.query(Creator).count()
    status_counts = {status: count for status, count in db.query(Creator.status, func.count(Creator.id)).group_by(Creator.status).all()}
    contact_map: dict[int, list[str]] = {}
    if items:
        for row in db.query(Contact).filter(Contact.creator_id.in_([item.id for item in items])).all():
            contact_map.setdefault(row.creator_id, []).append(f"{row.contact_type}: {row.contact_value}")
    return templates.TemplateResponse(
        request,
        "creators.html",
        {
            "items": items,
            "total_creators": total_creators,
            "filtered_count": len(items),
            "status_counts": status_counts,
            "contact_map": contact_map,
            "filters": {
                "min_score": min_score or "",
                "has_contact": has_contact or 0,
                "is_beauty_fashion": "" if is_beauty_fashion is None else is_beauty_fashion,
                "min_followers": min_followers or "",
                "max_followers": max_followers or "",
                "sort_by": sort_by,
            },
        },
    )


@router.get("/search")
def search_page(request: Request, db: Session = Depends(get_db)):
    recent_tasks = db.query(SearchTask).order_by(SearchTask.id.desc()).limit(8).all()
    task_views = []
    for task in recent_tasks:
        cached = api_routes.PIPELINE_TASKS.get(task.id)
        if task.status in {"completed", "failed"}:
            progress = 100
        elif task.status == "scraping" and task.total_found:
            progress = max(45, min(95, round((task.total_scraped / max(task.total_found, 1)) * 100)))
        elif task.status == "searching":
            progress = 25
        elif task.status == "queued":
            progress = 8
        else:
            progress = 0
        task_views.append(
            {
                "id": task.id,
                "keywords": ", ".join(json.loads(task.keywords or "[]")) if task.keywords.startswith("[") else task.keywords,
                "status": task.status,
                "progress": progress,
                "total_found": task.total_found,
                "total_scraped": task.total_scraped,
                "total_contacts": task.total_contacts,
                "started_at": task.started_at,
                "finished_at": task.finished_at,
                "is_active": task.status in {"queued", "searching", "scraping", "pending"},
                "error": cached.error
                if cached and cached.error
                else ("任务失败：旧任务没有保存详细错误，请重新点击开始任务，新错误会显示在这里。" if task.status == "failed" else None),
            }
        )
    creators = db.query(Creator).order_by(Creator.id.desc()).limit(12).all()
    creator_ids = [item.id for item in creators]
    contact_map: dict[int, list[str]] = {}
    if creator_ids:
        for row in db.query(Contact).filter(Contact.creator_id.in_(creator_ids), Contact.is_valid.is_(True)).all():
            contact_map.setdefault(row.creator_id, []).append(f"{row.contact_type}: {row.contact_value}")
    creators_total = db.query(Creator).count()
    contacts_total = db.query(Contact).filter(Contact.is_valid.is_(True)).count()
    completed_tasks = db.query(SearchTask).filter(SearchTask.status == "completed").count()
    latest_task = task_views[0] if task_views else None
    return templates.TemplateResponse(
        request,
        "search.html",
        {
            "tasks": task_views,
            "latest_task": latest_task,
            "creators": creators,
            "contact_map": contact_map,
            "creators_total": creators_total,
            "contacts_total": contacts_total,
            "completed_tasks": completed_tasks,
        },
    )


@router.post("/search")
async def run_search(
    keywords: str = Form(...),
    pages_per_keyword: int = Form(2),
    concurrency: int = Form(3),
    db: Session = Depends(get_db),
):
    keyword_list = [item.strip() for item in keywords.split(",") if item.strip()]
    await api_routes.run_pipeline(
        api_routes.PipelineRunRequest(
            keywords=keyword_list,
            pages_per_keyword=pages_per_keyword,
            concurrency=concurrency,
        ),
        db,
    )
    return RedirectResponse("/admin/search", status_code=303)


@router.get("/creators/{creator_id}")
def creator_detail(request: Request, creator_id: int, db: Session = Depends(get_db)):
    creator = db.get(Creator, creator_id)
    if not creator:
        return RedirectResponse("/admin/creators", status_code=303)
    contacts = db.query(Contact).filter(Contact.creator_id == creator_id).order_by(Contact.id.desc()).all()
    videos = db.query(VideoMeta).filter(VideoMeta.creator_id == creator_id).order_by(VideoMeta.id.desc()).all()
    video_rows = [
        {
            "desc": item.desc,
            "hashtags_display": " ".join(f"#{tag}" for tag in json.loads(item.hashtags or "[]")),
            "mix_name": item.mix_name,
            "source": item.source,
        }
        for item in videos
    ]
    reason = json.loads(creator.target_match_reason or "{}")
    return templates.TemplateResponse(
        request,
        "creator_detail.html",
        {
            "creator": creator,
            "contacts": contacts,
            "videos": video_rows,
            "reason": json.dumps(reason, ensure_ascii=False, indent=2),
            "raw_snapshot_json": json.dumps(json.loads(creator.raw_snapshot_json or "{}"), ensure_ascii=False, indent=2),
        },
    )


@router.get("/candidates")
def old_candidates_redirect():
    return RedirectResponse("/admin/creators", status_code=307)


@router.get("/leads")
def old_leads_redirect():
    return RedirectResponse("/admin/contacts", status_code=307)


@router.post("/creators")
def create_creator(profile_url: str = Form(...), sec_uid: str = Form(""), db: Session = Depends(get_db)):
    db.add(Creator(profile_url=profile_url, sec_uid=sec_uid or None, status="pending"))
    db.commit()
    return RedirectResponse("/admin/creators", status_code=303)


@router.post("/discovery/reliable/import")
def discovery_reliable_import(
    text: str = Form(""),
    source_url: str = Form(""),
    nickname: str = Form(""),
    db: Session = Depends(get_db),
):
    api_routes.import_reliable_entries(
        api_routes.ReliableEntryImportRequest(
            text=text or None,
            source_url=source_url or None,
            nickname=nickname or None,
        ),
        db,
    )
    return RedirectResponse("/admin/search", status_code=303)


@router.post("/discovery/{candidate_id}/promote")
def promote_discovery(candidate_id: int, db: Session = Depends(get_db)):
    item = db.get(DiscoveryCandidate, candidate_id)
    if not item:
        return RedirectResponse("/admin/search", status_code=303)
    api_routes._promote_discovery_candidate(db, item)
    return RedirectResponse("/admin/search", status_code=303)


@router.post("/creators/{creator_id}/rescrape")
def rescrape_creator(creator_id: int, db: Session = Depends(get_db)):
    creator = db.get(Creator, creator_id)
    if not creator:
        return RedirectResponse("/admin/creators", status_code=303)
    fetcher = DouyinProfileFetcher(scrapfly_api_key=settings.scrapfly_api_key, delay_seconds=3)
    try:
        creator.status = "fetching"
        db.commit()
        profile = fetcher.fetch(creator.profile_url)
        api_routes._apply_profile_to_creator(db, creator, profile)
        db.commit()
    except Exception as exc:
        creator.status = "fetch_failed"
        creator.target_match_reason = json.dumps({"last_error": str(exc)}, ensure_ascii=False)
        db.commit()
    return RedirectResponse(f"/admin/creators/{creator_id}", status_code=303)


@router.get("/contacts")
def contacts(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "contacts.html", {"items": db.query(Contact).order_by(Contact.id.desc()).all()})


@router.get("/outreach")
def outreach(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "outreach.html", {"items": db.query(Outreach).order_by(Outreach.id.desc()).all()})
