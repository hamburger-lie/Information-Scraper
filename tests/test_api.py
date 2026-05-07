import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.api import routes as api_routes
from app.core.database import SessionLocal
from app.main import app
from app.models import Creator, ScrapflyUsage
from app.services.douyin_fetcher import ProfileRaw
from app.services.video_meta_fetcher import VideoMeta


def test_bulk_create_creators_and_filter_list():
    client = TestClient(app)

    response = client.post(
        "/creators/bulk",
        json={"profile_urls": ["https://www.douyin.com/user/sec_1"]},
    )
    assert response.status_code == 200

    listed = client.get("/creators?min_followers=10000&max_followers=800000").json()
    assert isinstance(listed, list)


def test_export_contacts_csv_returns_csv():
    client = TestClient(app)

    response = client.get("/export/contacts.csv")

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "nickname,contact_type,contact_value" in response.text


def test_export_creators_csv_returns_full_csv():
    client = TestClient(app)
    client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/sec_export"]})

    response = client.get("/export/creators.csv")

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "nickname,douyin_id,sec_uid" in response.text
    assert "https://www.douyin.com/user/sec_export" in response.text


def test_admin_search_page_is_operational_dashboard():
    client = TestClient(app)

    response = client.get("/admin/search")

    assert response.status_code == 200
    assert "搜索达人" in response.text
    assert "任务进度" in response.text
    assert "导出达人清单" in response.text


def test_creator_detail_page_exists():
    client = TestClient(app)
    created = client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/sec_test"]}).json()

    response = client.get(f"/admin/creators/{created[0]['id']}")

    assert response.status_code == 200
    assert "原始快照" in response.text
    assert "重新抓取" in response.text
    assert "视频元数据" in response.text
    assert "命中原因" in response.text


def test_scrape_run_keeps_female_ratio_unknown_when_video_sample_too_small(monkeypatch):
    client = TestClient(app)
    created = client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/sec_small_sample"]}).json()
    creator_id = created[0]["id"]

    def fake_profile_fetch(self, profile_url):
        return ProfileRaw(
            profile_url=profile_url,
            nickname="样本不足达人",
            douyin_id="dy_small",
            sec_uid="sec_small_sample",
            avatar_url=None,
            signature="护肤分享，工作：samplewx88",
            follower_count=123456,
            following_count=12,
            total_favorited=999,
            aweme_count=4,
            region="上海",
            verify_info="",
            raw_snapshot_json={"user": {}},
            scraped_at=datetime.now(timezone.utc),
            fetch_log={"attempts": [], "user_preview": "{}"},
            html_path="examples/sample_profile.html",
        )

    def fake_video_fetch(self, sec_uid, limit=20):
        return [
            VideoMeta(aweme_id=f"a{i}", desc=f"护肤视频 {i}", hashtags=["护肤"], mix_name="合集")
            for i in range(4)
        ]

    monkeypatch.setattr("app.api.routes.DouyinProfileFetcher.fetch", fake_profile_fetch)
    monkeypatch.setattr("app.api.routes.DouyinVideoMetaFetcher.fetch_recent", fake_video_fetch)

    response = client.post("/scrape/run", json={"creator_ids": [creator_id]})

    assert response.status_code == 200
    creator = client.get(f"/creators/{creator_id}").json()
    assert creator["female_ratio"] is None
    assert creator["female_ratio_source"] == "unknown"
    assert creator["status"] == "partial"


def test_scrape_run_queue_processes_pending_creators(monkeypatch):
    client = TestClient(app)
    client.post("/creators/bulk", json={"profile_urls": [f"https://www.douyin.com/user/sec_{i}" for i in range(5)]})

    async def run_inline(task_id, creator_ids, max_concurrency):
        await __import__("app.api.routes", fromlist=["_run_queue_task"])._run_queue_task(task_id, creator_ids, max_concurrency)

    def fake_process(creator_id):
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            creator.status = "fetched"
            creator.female_ratio_source = "content_inferred"
            db.commit()
            return True, None
        finally:
            db.close()

    monkeypatch.setattr("app.api.routes._schedule_queue_task", run_inline)
    monkeypatch.setattr("app.api.routes._process_creator_sync", fake_process)

    response = client.post("/scrape/run", json={"all_pending": True, "max_concurrency": 1})

    assert response.status_code == 200
    payload = response.json()
    assert payload["queued"] == 5
    db = SessionLocal()
    try:
        rows = db.query(Creator).order_by(Creator.id.asc()).all()
        assert all(row.status == "fetched" for row in rows)
    finally:
        db.close()


def test_scrape_run_continues_after_single_failure(monkeypatch):
    client = TestClient(app)
    client.post("/creators/bulk", json={"profile_urls": [f"https://www.douyin.com/user/sec_fail_{i}" for i in range(5)]})

    async def run_inline(task_id, creator_ids, max_concurrency):
        await __import__("app.api.routes", fromlist=["_run_queue_task"])._run_queue_task(task_id, creator_ids, max_concurrency)

    def fake_process(creator_id):
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            if creator_id == 3:
                creator.status = "fetch_failed"
                creator.target_match_reason = json.dumps({"last_error": "boom"}, ensure_ascii=False)
                db.commit()
                return False, "boom"
            creator.status = "fetched"
            db.commit()
            return True, None
        finally:
            db.close()

    monkeypatch.setattr("app.api.routes._schedule_queue_task", run_inline)
    monkeypatch.setattr("app.api.routes._process_creator_sync", fake_process)

    response = client.post("/scrape/run", json={"all_pending": True, "max_concurrency": 1})

    assert response.status_code == 200
    db = SessionLocal()
    try:
        rows = {row.id: row.status for row in db.query(Creator).order_by(Creator.id.asc()).all()}
        assert rows[1] == "fetched"
        assert rows[2] == "fetched"
        assert rows[3] == "fetch_failed"
        assert rows[4] == "fetched"
        assert rows[5] == "fetched"
    finally:
        db.close()


def test_scrapfly_budget_exhausted_rejects_new_runs(monkeypatch):
    client = TestClient(app)
    db = SessionLocal()
    try:
        db.add(ScrapflyUsage(endpoint="profile", cost=10, creator_id=None, success=True))
        db.commit()
    finally:
        db.close()
    monkeypatch.setattr("app.api.routes.settings.scrapfly_daily_budget", 10)

    response = client.post("/scrape/run", json={"all_pending": True})

    assert response.status_code == 429
    assert response.json()["error"] == "budget_exhausted"


def test_status_machine_partial_when_videos_below_threshold(monkeypatch):
    client = TestClient(app)
    created = client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/sec_partial"]}).json()
    creator_id = created[0]["id"]

    def fake_profile_fetch(self, profile_url):
        return ProfileRaw(
            profile_url=profile_url,
            nickname="部分成功达人",
            douyin_id="dy_partial",
            sec_uid="sec_partial",
            avatar_url=None,
            signature="商务联系：partialwx22",
            follower_count=456789,
            following_count=20,
            total_favorited=888,
            aweme_count=3,
            region="杭州",
            verify_info="",
            raw_snapshot_json={"user": {}},
            scraped_at=datetime.now(timezone.utc),
            fetch_log={"attempts": [], "user_preview": "{}"},
            html_path="examples/sample_profile.html",
        )

    def fake_video_fetch(self, sec_uid, limit=20):
        return [
            VideoMeta(aweme_id=f"p{i}", desc=f"视频 {i}", hashtags=["护肤"], mix_name="合集")
            for i in range(3)
        ]

    monkeypatch.setattr("app.api.routes.DouyinProfileFetcher.fetch", fake_profile_fetch)
    monkeypatch.setattr("app.api.routes.DouyinVideoMetaFetcher.fetch_recent", fake_video_fetch)

    response = client.post("/scrape/run", json={"creator_ids": [creator_id]})

    assert response.status_code == 200
    creator = client.get(f"/creators/{creator_id}").json()
    assert creator["status"] == "partial"
    assert creator["female_ratio"] is None


def test_duplicate_sec_uid_merges_into_existing_creator(monkeypatch):
    client = TestClient(app)
    first = client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/original"]}).json()[0]
    second = client.post("/creators/bulk", json={"profile_urls": ["https://www.douyin.com/user/duplicate"]}).json()[0]

    calls = {"count": 0}

    def fake_profile_fetch(self, profile_url):
        calls["count"] += 1
        return ProfileRaw(
            profile_url=profile_url,
            nickname="同一个达人",
            douyin_id="dy_same",
            sec_uid="sec_same_creator",
            avatar_url=None,
            signature="商务联系：samewx01",
            follower_count=888888,
            following_count=10,
            total_favorited=1000,
            aweme_count=8,
            region="广州",
            verify_info="",
            raw_snapshot_json={"user": {}},
            scraped_at=datetime.now(timezone.utc),
            fetch_log={"attempts": [], "user_preview": "{}"},
            html_path="examples/sample_profile.html",
        )

    def fake_video_fetch(self, sec_uid, limit=20):
        return [
            VideoMeta(aweme_id=f"m{i}", desc=f"护肤视频 {i}", hashtags=["护肤"], mix_name="合集")
            for i in range(5)
        ]

    monkeypatch.setattr("app.api.routes.DouyinProfileFetcher.fetch", fake_profile_fetch)
    monkeypatch.setattr("app.api.routes.DouyinVideoMetaFetcher.fetch_recent", fake_video_fetch)

    assert client.post("/scrape/run", json={"creator_ids": [first["id"]]}).status_code == 200
    assert client.post("/scrape/run", json={"creator_ids": [second["id"]]}).status_code == 200

    existing = client.get(f"/creators/{first['id']}").json()
    duplicate = client.get(f"/creators/{second['id']}").json()

    assert calls["count"] == 2
    assert existing["sec_uid"] == "sec_same_creator"
    assert existing["status"] == "fetched"
    assert duplicate["status"] == "merged"
    assert duplicate["merged_to"] == first["id"]


def test_pipeline_endpoints_run_and_report_status(monkeypatch):
    client = TestClient(app)

    async def run_inline(task_id, keywords, pages_per_keyword, concurrency):
        await api_routes._run_pipeline_task(task_id, keywords, pages_per_keyword, concurrency)

    async def fake_search(self, keywords, pages_per_keyword=2):
        return [
            {
                "sec_uid": "sec_pipeline_1",
                "nickname": "管道达人",
                "profile_url": "https://www.douyin.com/user/sec_pipeline_1",
                "signature": "商务合作",
                "follower_count": 52000,
                "keyword": keywords[0],
            }
        ]

    def fake_process(creator_id):
        db = SessionLocal()
        try:
            creator = db.get(Creator, creator_id)
            creator.status = "fetched"
            db.commit()
            return True, None
        finally:
            db.close()

    monkeypatch.setattr("app.api.routes._schedule_pipeline_task", run_inline)
    monkeypatch.setattr("app.services.pipeline.DouyinSearcher.search", fake_search)
    monkeypatch.setattr("app.api.routes._process_creator_sync", fake_process)

    response = client.post(
        "/pipeline/run",
        json={"keywords": ["美妆"], "pages_per_keyword": 2, "concurrency": 1},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"

    status_response = client.get(f"/pipeline/status/{payload['task_id']}")
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "completed"
    assert status_response.json()["total_found"] == 1

    history_response = client.get("/search-tasks")
    assert history_response.status_code == 200
    assert len(history_response.json()) == 1
    assert history_response.json()[0]["status"] == "completed"
