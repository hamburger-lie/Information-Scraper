from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models import DiscoveryCandidate
from app.services.reliable_entry_extractor import extract_reliable_entries


def test_extracts_full_douyin_profile_url_and_bare_sec_uid():
    text = """
    主页：https://www.douyin.com/user/MS4wLjABAAAA3BkYdVs52AyzRMrKISRW6skLnoir5Hn91_9YyMnTnAWObdScDiDAaj9OnTgeR8Ru?from_tab_name=main
    公开资料 sec_uid: MS4wLjABAAAAOtherReliableSecUid_1234567890abcdefghi
    """

    entries = extract_reliable_entries(text)

    assert [item.sec_uid for item in entries] == [
        "MS4wLjABAAAA3BkYdVs52AyzRMrKISRW6skLnoir5Hn91_9YyMnTnAWObdScDiDAaj9OnTgeR8Ru",
        "MS4wLjABAAAAOtherReliableSecUid_1234567890abcdefghi",
    ]
    assert entries[0].profile_url == (
        "https://www.douyin.com/user/"
        "MS4wLjABAAAA3BkYdVs52AyzRMrKISRW6skLnoir5Hn91_9YyMnTnAWObdScDiDAaj9OnTgeR8Ru"
    )
    assert entries[1].source_kind == "public_page_sec_uid"


def test_ignores_numeric_share_uid_because_it_is_not_sec_uid():
    text = "飞瓜公开页只有 https://www.iesdouyin.com/share/user/1234567890123456789 这种数字 uid"

    entries = extract_reliable_entries(text)

    assert entries == []


def test_reliable_import_api_writes_discovery_candidates_and_promotes():
    client = TestClient(app)
    sec_uid = "MS4wLjABAAAAReliableApiSecUid_1234567890abcdefghi"

    response = client.post(
        "/discovery/reliable/import",
        json={
            "text": f"这个公开资料写了主页 https://www.douyin.com/user/{sec_uid}",
            "nickname": "可靠入口达人",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    item = payload["items"][0]
    assert item["source"] == "reliable_entry"
    assert item["sec_uid"] == sec_uid
    assert item["profile_url"] == f"https://www.douyin.com/user/{sec_uid}"

    db = SessionLocal()
    try:
        row = db.get(DiscoveryCandidate, item["id"])
        assert row is not None
        assert row.raw_card_json is not None
    finally:
        db.close()

    promote = client.post(f"/discovery/{item['id']}/promote")

    assert promote.status_code == 200
    creator = promote.json()
    assert creator["sec_uid"] == sec_uid
    assert creator["profile_url"] == f"https://www.douyin.com/user/{sec_uid}"


def test_reliable_import_does_not_fetch_when_source_url_is_already_profile(monkeypatch):
    client = TestClient(app)
    calls = {"count": 0}
    sec_uid = "MS4wLjABAAAADirectSourceUrlSecUid_1234567890abcdefghi"

    def fake_fetch_public_page_text(source_url):
        calls["count"] += 1
        return ""

    monkeypatch.setattr("app.api.routes.fetch_public_page_text", fake_fetch_public_page_text)

    response = client.post(
        "/discovery/reliable/import",
        json={"source_url": f"https://www.douyin.com/user/{sec_uid}"},
    )

    assert response.status_code == 200
    assert calls["count"] == 0
    assert response.json()["items"][0]["sec_uid"] == sec_uid
