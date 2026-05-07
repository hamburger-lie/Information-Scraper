import asyncio

from app.core.database import SessionLocal
from app.models import Contact, Creator, SearchTask
from app.services.pipeline import Pipeline


def test_pipeline_run_persists_search_task_and_creators():
    class FakeSearcher:
        async def search(self, keywords: list[str], pages_per_keyword: int = 2) -> list[dict]:
            assert keywords == ["美妆", "护肤"]
            assert pages_per_keyword == 2
            return [
                {
                    "sec_uid": "sec_1",
                    "nickname": "达人A",
                    "profile_url": "https://www.douyin.com/user/sec_1",
                    "signature": "商务合作",
                    "follower_count": 10000,
                    "keyword": "美妆",
                },
                {
                    "sec_uid": "sec_1",
                    "nickname": "达人A-重复",
                    "profile_url": "https://www.douyin.com/user/sec_1",
                    "signature": "重复",
                    "follower_count": 10000,
                    "keyword": "护肤",
                },
                {
                    "sec_uid": "sec_2",
                    "nickname": "达人B",
                    "profile_url": "https://www.douyin.com/user/sec_2",
                    "signature": "微信 beauty_02",
                    "follower_count": 23000,
                    "keyword": "护肤",
                },
            ]

    def fake_process_creator(creator_id: int):
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            creator.status = "fetched"
            db.add(
                Contact(
                    creator_id=creator_id,
                    contact_type="wechat",
                    contact_value=f"contact_{creator_id}",
                    confidence="high",
                    context_snippet="商务微信",
                    source_field="signature",
                    dedup_key=f"{creator_id}:wechat:contact_{creator_id}",
                )
            )
            db.commit()
            return True, None
        finally:
            db.close()

    pipeline = Pipeline(searcher=FakeSearcher(), process_creator=fake_process_creator)

    task_id = asyncio.run(pipeline.run(["美妆", "护肤"], pages_per_keyword=2, concurrency=2))

    db = SessionLocal()
    try:
        task = db.query(SearchTask).filter(SearchTask.id == task_id).first()
        creators = db.query(Creator).order_by(Creator.id.asc()).all()
        contacts = db.query(Contact).order_by(Contact.id.asc()).all()

        assert task is not None
        assert task.status == "completed"
        assert task.total_found == 2
        assert task.total_scraped == 2
        assert task.total_contacts == 2
        assert len(creators) == 2
        assert creators[0].search_keyword == "美妆"
        assert creators[0].source == "search"
        assert creators[1].search_keyword == "护肤"
        assert len(contacts) == 2
    finally:
        db.close()
