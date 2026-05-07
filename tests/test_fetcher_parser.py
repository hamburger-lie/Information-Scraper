from pathlib import Path

from app.services.douyin_fetcher import DouyinProfileFetcher, parse_profile_html


def test_parse_profile_html_from_render_data_sample():
    html = Path("examples/sample_profile.html").read_text(encoding="utf-8")

    profile = parse_profile_html("https://www.douyin.com/user/sec_zhou", html)

    assert profile.nickname == "护肤测试小周"
    assert profile.sec_uid == "sec_zhou"
    assert profile.signature and "商务合作" in profile.signature
    assert profile.follower_count == 50000


def test_profile_fetcher_prefers_direct_http_before_scrapfly():
    calls: list[tuple[str, str]] = []
    sample_html = Path("examples/sample_profile.html").read_text(encoding="utf-8")
    fetcher = DouyinProfileFetcher(scrapfly_api_key="dummy", delay_seconds=0)

    def fake_http(url: str):
        calls.append(("http", url))
        return sample_html, {"method": "direct_http", "request_url": url, "status_code": 200, "response_size": len(sample_html)}

    def fake_scrapfly(url: str):
        calls.append(("scrapfly", url))
        return sample_html, {"method": "scrapfly", "request_url": url, "status_code": 200, "response_size": len(sample_html), "api_cost": 1}

    fetcher._fetch_http = fake_http  # type: ignore[method-assign]
    fetcher._fetch_scrapfly = fake_scrapfly  # type: ignore[method-assign]

    profile = fetcher.fetch("https://www.douyin.com/user/sec_zhou")

    assert profile.nickname == "护肤测试小周"
    assert calls == [("http", "https://www.douyin.com/user/sec_zhou")]


def test_profile_fetcher_falls_back_to_scrapfly_after_direct_http_failure():
    calls: list[tuple[str, str]] = []
    sample_html = Path("examples/sample_profile.html").read_text(encoding="utf-8")
    fetcher = DouyinProfileFetcher(scrapfly_api_key="dummy", delay_seconds=0)

    def fake_http(url: str):
        calls.append(("http", url))
        raise RuntimeError("blocked")

    def fake_scrapfly(url: str):
        calls.append(("scrapfly", url))
        return sample_html, {"method": "scrapfly", "request_url": url, "status_code": 200, "response_size": len(sample_html), "api_cost": 1}

    fetcher._fetch_http = fake_http  # type: ignore[method-assign]
    fetcher._fetch_scrapfly = fake_scrapfly  # type: ignore[method-assign]

    profile = fetcher.fetch("https://www.douyin.com/user/sec_zhou")

    assert profile.nickname == "护肤测试小周"
    assert calls == [
        ("http", "https://www.douyin.com/user/sec_zhou"),
        ("scrapfly", "https://www.douyin.com/user/sec_zhou"),
    ]
