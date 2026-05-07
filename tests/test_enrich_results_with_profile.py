from types import SimpleNamespace

from enrich_results_with_profile import add_crawl_time, enrich_rows_with_profile, fetch_missing_profiles_for_rows


class DummyFetcher:
    def __init__(self, profiles):
        self.profiles = profiles
        self.calls = []

    def fetch(self, profile_url: str):
        self.calls.append(profile_url)
        return self.profiles[profile_url]


def test_fetch_missing_profiles_for_rows_fetches_only_missing_profile_urls():
    existing = {
        "https://www.douyin.com/user/already": {
            "region": "IP属地：上海",
            "signature": "已有主页数据",
            "raw_snapshot_json": {},
        }
    }
    rows = [
        {"主页URL": "https://www.douyin.com/user/already"},
        {"主页URL": "https://www.douyin.com/user/need_fetch"},
        {"主页URL": ""},
    ]
    fetcher = DummyFetcher(
        {
            "https://www.douyin.com/user/need_fetch": SimpleNamespace(
                region="IP属地：广东",
                signature="每天 9:00 开播",
                raw_snapshot_json={"user": {"user": {"room_id": "1"}}},
            )
        }
    )

    merged, stats = fetch_missing_profiles_for_rows(rows, existing, fetcher)

    assert fetcher.calls == ["https://www.douyin.com/user/need_fetch"]
    assert stats == {"fetched": 1, "failed": 0, "skipped": 2}
    assert merged["https://www.douyin.com/user/need_fetch"]["region"] == "IP属地：广东"


def test_enrich_rows_with_profile_uses_fetched_profile_data_for_ip_and_live_status():
    rows = [
        {
            "昵称": "测试达人",
            "抖音号": "abc123",
            "获赞数": "12.8万",
            "粉丝数": "3.6万",
            "简介": "护肤分享",
            "类目": "护肤推荐",
            "联系方式": "",
            "主页URL": "https://www.douyin.com/user/need_fetch",
        }
    ]
    profile_map = {
        "https://www.douyin.com/user/need_fetch": {
            "region": "IP属地：北京",
            "signature": "护肤分享，直播时间 19:00",
            "raw_snapshot_json": {},
        }
    }

    enriched, matched = enrich_rows_with_profile(rows, profile_map)

    assert matched == 1
    assert enriched == [
        {
            "昵称": "测试达人",
            "抖音号": "abc123",
            "获赞数": "12.8万",
            "粉丝数": "3.6万",
            "IP属地": "北京",
            "性别": "",
            "直播判断": "有直播痕迹",
            "简介": "护肤分享",
            "类目": "护肤推荐",
            "联系方式": "",
            "主页URL": "https://www.douyin.com/user/need_fetch",
        }
    ]


def test_add_crawl_time_appends_same_timestamp_to_all_rows():
    rows = [
        {"昵称": "A", "主页URL": "u1"},
        {"昵称": "B", "主页URL": "u2"},
    ]

    stamped = add_crawl_time(rows, "2026-04-30 11:45:00")

    assert stamped == [
        {"昵称": "A", "主页URL": "u1", "抓取时间": "2026-04-30 11:45:00"},
        {"昵称": "B", "主页URL": "u2", "抓取时间": "2026-04-30 11:45:00"},
    ]
