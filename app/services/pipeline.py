import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import func

from app.core.database import SessionLocal
from app.models import Contact, Creator, SearchTask
from app.services.douyin_searcher import DouyinSearcher


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Pipeline:
    def __init__(self, searcher: DouyinSearcher | None = None, process_creator=None) -> None:
        self.searcher = searcher or DouyinSearcher()
        self.process_creator = process_creator

    async def run(
        self,
        keywords: list[str],
        pages_per_keyword: int = 2,
        concurrency: int = 3,
        task_id: int | None = None,
    ) -> int:
        if not self.process_creator:
            raise RuntimeError("Pipeline requires a process_creator callable")

        task_id = task_id or self._create_search_task(keywords)
        self._update_task(task_id, status="searching", started_at=_utc_now())
        try:
            candidates = await self.searcher.search(keywords, pages_per_keyword=pages_per_keyword)
            creator_ids = self._upsert_creators(candidates)
            self._update_task(task_id, status="scraping", total_found=len(creator_ids))

            success_count = 0
            if creator_ids:
                with ThreadPoolExecutor(max_workers=max(concurrency, 1)) as pool:
                    results = list(pool.map(self.process_creator, creator_ids))
                success_count = sum(1 for success, _ in results if success)

            total_contacts = self._count_contacts_for_creators(creator_ids)
            self._update_task(
                task_id,
                status="completed",
                total_found=len(creator_ids),
                total_scraped=success_count,
                total_contacts=total_contacts,
                finished_at=_utc_now(),
            )
            return task_id
        except Exception:
            self._update_task(task_id, status="failed", finished_at=_utc_now())
            raise

    def _create_search_task(self, keywords: list[str]) -> int:
        db = SessionLocal()
        try:
            task = SearchTask(keywords=json.dumps(keywords, ensure_ascii=False), status="pending")
            db.add(task)
            db.commit()
            db.refresh(task)
            return task.id
        finally:
            db.close()

    def _update_task(self, task_id: int, **changes) -> None:
        db = SessionLocal()
        try:
            task = db.get(SearchTask, task_id)
            if not task:
                return
            for key, value in changes.items():
                setattr(task, key, value)
            db.commit()
        finally:
            db.close()

    def _upsert_creators(self, candidates: list[dict]) -> list[int]:
        db = SessionLocal()
        try:
            creator_ids: list[int] = []
            seen_sec_uids: set[str] = set()
            for item in candidates:
                sec_uid = item.get("sec_uid")
                if not sec_uid or sec_uid in seen_sec_uids:
                    continue
                seen_sec_uids.add(sec_uid)
                creator = db.query(Creator).filter(Creator.sec_uid == sec_uid).order_by(Creator.id.asc()).first()
                if not creator:
                    creator = Creator(
                        profile_url=item.get("profile_url") or f"https://www.douyin.com/user/{sec_uid}",
                        sec_uid=sec_uid,
                        nickname=item.get("nickname"),
                        signature=item.get("signature"),
                        follower_count=item.get("follower_count"),
                        search_keyword=item.get("keyword"),
                        source="search",
                        status="pending",
                    )
                    db.add(creator)
                    db.flush()
                else:
                    creator.nickname = creator.nickname or item.get("nickname")
                    creator.signature = creator.signature or item.get("signature")
                    creator.follower_count = creator.follower_count or item.get("follower_count")
                    creator.search_keyword = creator.search_keyword or item.get("keyword")
                    creator.source = creator.source or "search"
                creator_ids.append(creator.id)
            db.commit()
            return creator_ids
        finally:
            db.close()

    def _count_contacts_for_creators(self, creator_ids: list[int]) -> int:
        if not creator_ids:
            return 0
        db = SessionLocal()
        try:
            total = (
                db.query(func.count(Contact.id))
                .filter(Contact.creator_id.in_(creator_ids))
                .scalar()
            )
            return int(total or 0)
        finally:
            db.close()
