from app.services.search_filters import apply_follower_filter
from run_search_only import (
    build_raw_rows_from_results,
    dedupe_results,
    export_rows_to_result_dicts,
    merge_results,
    should_skip_profile_enrich,
)


def test_apply_follower_filter_drops_unknown_when_range_is_enabled():
    results = [
        {"nickname": "A", "follower_count": 20_000},
        {"nickname": "B", "follower_count": 9_000},
        {"nickname": "C", "follower_count": None},
        {"nickname": "D", "follower_count": 120_000},
    ]

    filtered, stats = apply_follower_filter(results, min_fans=10_000, max_fans=100_000)

    assert [item["nickname"] for item in filtered] == ["A"]
    assert stats == {"before": 4, "after": 1, "dropped_unknown": 1}


def test_apply_follower_filter_keeps_unknown_when_range_is_disabled():
    results = [
        {"nickname": "A", "follower_count": 20_000},
        {"nickname": "B", "follower_count": None},
    ]

    filtered, stats = apply_follower_filter(results, min_fans=None, max_fans=None)

    assert [item["nickname"] for item in filtered] == ["A", "B"]
    assert stats == {"before": 2, "after": 2, "dropped_unknown": 0}


def test_dedupe_results_prefers_sec_uid_then_profile_url_then_douyin_id():
    results = [
        {"sec_uid": "s1", "nickname": "A"},
        {"sec_uid": "s1", "nickname": "A duplicate"},
        {"profile_url": "https://www.douyin.com/user/u2", "nickname": "B"},
        {"profile_url": "https://www.douyin.com/user/u2", "nickname": "B duplicate"},
        {"douyin_id": "dy3", "nickname": "C"},
    ]

    deduped = dedupe_results(results)

    assert [item["nickname"] for item in deduped] == ["A", "B", "C"]


def test_merge_results_updates_existing_checkpoint_rows_with_profile_fields():
    existing = [{"sec_uid": "s1", "nickname": "A", "ip_location": "", "gender": ""}]
    updates = [{"sec_uid": "s1", "ip_location": "广东", "gender": "女"}]

    merged = merge_results(existing, updates)

    assert merged == [{"sec_uid": "s1", "nickname": "A", "ip_location": "广东", "gender": "女"}]


def test_build_raw_rows_and_result_dicts_preserve_gender_and_ip_location():
    results = [
        {
            "nickname": "测试达人",
            "douyin_id": "abc123",
            "follower_count": 20000,
            "signature": "合作 test_123",
            "keyword": "护肤推荐",
            "contacts": [{"type": "wechat", "value": "test_123"}],
            "profile_url": "https://www.douyin.com/user/demo",
            "ip_location": "广东",
            "gender": "女",
        }
    ]

    raw_rows = build_raw_rows_from_results(results)
    result_dicts = export_rows_to_result_dicts(raw_rows)

    assert raw_rows[0][11] == "广东"
    assert raw_rows[0][12] == "女"
    assert result_dicts == [
        {
            "昵称": "测试达人",
            "抖音号": "abc123",
            "粉丝数": 20000,
            "简介": "合作 test_123",
            "搜索词": "护肤推荐",
            "email": "",
            "wechat": "test_123",
            "qq": "",
            "phone": "",
            "xhs": "",
            "主页URL": "https://www.douyin.com/user/demo",
            "ip_location": "广东",
            "gender": "女",
        }
    ]


def test_should_skip_profile_enrich_returns_true_when_flag_enabled():
    class Args:
        skip_profile_enrich = True

    assert should_skip_profile_enrich(Args()) is True
