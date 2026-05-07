import asyncio

from app.services.douyin_searcher import DouyinSearcher, settings


def test_search_deduplicates_sec_uid_and_keeps_keyword():
    searcher = DouyinSearcher()

    async def fake_search_keyword(keyword: str, pages: int):
        assert pages == 2
        if keyword == "美妆":
            return [
                {
                    "sec_uid": "sec_1",
                    "nickname": "A",
                    "profile_url": "https://www.douyin.com/user/sec_1",
                    "signature": "签名A",
                    "follower_count": 12000,
                },
                {
                    "sec_uid": "sec_2",
                    "nickname": "B",
                    "profile_url": "https://www.douyin.com/user/sec_2",
                    "signature": "签名B",
                    "follower_count": 33000,
                },
            ]
        return [
            {
                "sec_uid": "sec_2",
                "nickname": "B-重复",
                "profile_url": "https://www.douyin.com/user/sec_2",
                "signature": "重复",
                "follower_count": 33000,
            },
            {
                "sec_uid": "sec_3",
                "nickname": "C",
                "profile_url": "https://www.douyin.com/user/sec_3",
                "signature": "签名C",
                "follower_count": 45000,
            },
        ]

    searcher._search_keyword = fake_search_keyword  # type: ignore[method-assign]

    results = asyncio.run(searcher.search(["美妆", "护肤"], pages_per_keyword=2))

    assert [item["sec_uid"] for item in results] == ["sec_1", "sec_2", "sec_3"]
    assert results[0]["keyword"] == "美妆"
    assert results[1]["keyword"] == "美妆"
    assert results[2]["keyword"] == "护肤"


def test_search_skips_items_without_sec_uid():
    searcher = DouyinSearcher()

    async def fake_search_keyword(keyword: str, pages: int):
        return [
            {"sec_uid": "", "nickname": "invalid"},
            {"sec_uid": None, "nickname": "invalid-2"},
            {"sec_uid": "sec_valid", "nickname": "valid", "profile_url": "https://www.douyin.com/user/sec_valid"},
        ]

    searcher._search_keyword = fake_search_keyword  # type: ignore[method-assign]

    results = asyncio.run(searcher.search(["美妆"]))

    assert len(results) == 1
    assert results[0]["sec_uid"] == "sec_valid"


def test_parse_follower_count_from_common_douyin_formats():
    assert DouyinSearcher._parse_follower_count("569.9万粉丝") == 5_699_000
    assert DouyinSearcher._parse_follower_count("58.6万粉丝") == 586_000
    assert DouyinSearcher._parse_follower_count("241粉丝") == 241
    assert DouyinSearcher._parse_follower_count("3084获赞248.2万粉丝") == 2_482_000


def test_build_user_result_from_structured_card_texts():
    item = {
        "profile_url": "https://www.douyin.com/user/sec_1",
        "anchor_text": "诗美语美妆",
        "texts": [
            "诗美语美妆",
            "认证徽章",
            "北京诗美语文化传媒有限公司",
            "抖音号: 1916221438",
            "3084获赞",
            "248.2万粉丝",
            "同款好物在橱窗，已开价，各位小仙女放心入，只分享对的！",
        ],
    }

    result = DouyinSearcher._build_user_result(item, keyword="好物分享美妆")

    assert result == {
        "sec_uid": "sec_1",
        "nickname": "诗美语美妆",
        "douyin_id": "1916221438",
        "profile_url": "https://www.douyin.com/user/sec_1",
        "signature": "同款好物在橱窗，已开价，各位小仙女放心入，只分享对的！",
        "verify_info": "北京诗美语文化传媒有限公司",
        "follower_count": 2_482_000,
        "keyword": "好物分享美妆",
    }


def test_clean_nickname_removes_related_video_suffix():
    assert DouyinSearcher._clean_nickname("井零发过相关视频") == "井零"
    assert DouyinSearcher._clean_nickname("胡茜Annnnn 发过相关视频") == "胡茜Annnnn"


def test_filters_out_ambiguous_empty_bottle_nickname_only_accounts():
    assert DouyinSearcher._should_keep_user_result(
        {
            "nickname": "空瓶记",
            "signature": "此用户没有填写简介",
            "verify_info": "",
        },
        keyword="空瓶记",
    ) is False

    assert DouyinSearcher._should_keep_user_result(
        {
            "nickname": "空瓶记（护肤）",
            "signature": "坚持空瓶普通人晚间护肤记录",
            "verify_info": "",
        },
        keyword="空瓶记",
    ) is True


def test_goto_with_retry_recovers_from_err_aborted():
    searcher = DouyinSearcher()

    class FakePage:
        def __init__(self):
            self.calls = 0

        async def goto(self, url: str, wait_until: str):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("Page.goto: net::ERR_ABORTED at " + url)
            return {"url": url, "wait_until": wait_until}

        async def wait_for_timeout(self, timeout_ms: int):
            return None

    page = FakePage()

    result = asyncio.run(searcher._goto_with_retry(page, "https://www.douyin.com/search/test"))

    assert result == {"url": "https://www.douyin.com/search/test", "wait_until": "domcontentloaded"}
    assert page.calls == 2


def test_searcher_uses_configured_browser_profile_defaults(monkeypatch):
    monkeypatch.setattr(settings, "douyin_browser_user_data_dir", "browser_data/custom_login_dir")
    monkeypatch.setattr(settings, "douyin_edge_profile", "Profile 7")

    searcher = DouyinSearcher(browser_data_dir=None, edge_profile=None)

    assert str(searcher.browser_data_dir).endswith("browser_data\\custom_login_dir")
    assert searcher.edge_profile == "Profile 7"


def test_scroll_and_wait_retries_when_execution_context_is_destroyed(monkeypatch):
    monkeypatch.setattr("app.services.douyin_searcher.random.randint", lambda a, b: 10)
    searcher = DouyinSearcher(min_delay_seconds=10, max_delay_seconds=10)

    class FakePage:
        def __init__(self):
            self.evaluate_calls = 0
            self.wait_calls = []

        async def evaluate(self, script: str):
            self.evaluate_calls += 1
            if self.evaluate_calls == 1:
                raise RuntimeError("Execution context was destroyed, most likely because of a navigation")
            return None

        async def wait_for_timeout(self, timeout_ms: int):
            self.wait_calls.append(timeout_ms)
            return None

    async def fake_sleep(_seconds: int):
        return None

    monkeypatch.setattr("app.services.douyin_searcher.asyncio.sleep", fake_sleep)
    page = FakePage()

    asyncio.run(searcher._scroll_and_wait(page))

    assert page.evaluate_calls == 2
    assert page.wait_calls == [1200, 2200]


def test_search_session_is_reused_across_keywords():
    searcher = DouyinSearcher()
    session_events = []

    async def fake_open():
        session_events.append("open")

    async def fake_close():
        session_events.append("close")

    async def fake_search_keyword(keyword: str, pages: int):
        session_events.append(f"search:{keyword}:{pages}")
        return [{"sec_uid": f"sec_{keyword}", "profile_url": f"https://www.douyin.com/user/sec_{keyword}"}]

    searcher._open_search_session = fake_open  # type: ignore[method-assign]
    searcher._close_search_session = fake_close  # type: ignore[method-assign]
    searcher._search_keyword = fake_search_keyword  # type: ignore[method-assign]

    results = asyncio.run(searcher.search(["词A", "词B"], pages_per_keyword=2))

    assert session_events == ["open", "search:词A:2", "search:词B:2", "close"]
    assert [item["sec_uid"] for item in results] == ["sec_词A", "sec_词B"]
