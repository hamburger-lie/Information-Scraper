import json
from base64 import b64encode
from dataclasses import asdict
from dataclasses import dataclass

import httpx

from app.services.rate_limiter import RateLimiter


@dataclass(frozen=True)
class VideoMeta:
    aweme_id: str | None
    desc: str
    hashtags: list[str]
    mix_name: str | None = None
    create_time: int | None = None
    source: str = "aweme_post_xhr"


@dataclass(frozen=True)
class VideoFetchDebug:
    request_url: str
    status_code: int
    aweme_list_length: int
    first_item_desc_preview: str
    matched_xhr_url: str | None = None
    response_size: int | None = None
    api_cost: int = 0
    error: str | None = None


def build_content_corpus(videos: list[VideoMeta]) -> list[str]:
    return [" ".join([video.desc, " ".join(video.hashtags), video.mix_name or ""]).strip() for video in videos]


def _parse_hashtags(item: dict) -> list[str]:
    tags = []
    for tag in item.get("textExtra") or item.get("text_extra") or []:
        hashtag = tag.get("hashtagName") or tag.get("hashtag_name")
        if hashtag:
            tags.append(hashtag)
    return tags


def parse_aweme_post_response(payload: dict, limit: int = 20) -> list[VideoMeta]:
    found: list[VideoMeta] = []
    for item in payload.get("aweme_list") or []:
        hashtags = _parse_hashtags(item)
        mix_info = item.get("mix_info") or item.get("mixInfo") or {}
        mix_name = mix_info.get("mix_name") or mix_info.get("mixName") if isinstance(mix_info, dict) else None
        found.append(
            VideoMeta(
                aweme_id=item.get("aweme_id") or item.get("awemeId"),
                desc=item.get("desc") or "",
                hashtags=hashtags,
                mix_name=mix_name,
                create_time=item.get("create_time") or item.get("createTime"),
            )
        )
        if len(found) >= limit:
            break
    return found


class DouyinVideoMetaFetcher:
    def __init__(self, scrapfly_api_key: str | None = None, delay_seconds: float = 3.0) -> None:
        self.scrapfly_api_key = scrapfly_api_key
        self.rate_limiter = RateLimiter(delay_seconds)
        self.last_fetch_debug: dict = {}

    def fetch_recent(self, sec_uid: str, limit: int = 20) -> list[VideoMeta]:
        self.rate_limiter.wait()
        if not self.scrapfly_api_key:
            self.last_fetch_debug = asdict(
                VideoFetchDebug(
                    request_url=f"https://www.douyin.com/user/{sec_uid}",
                    status_code=0,
                    aweme_list_length=0,
                    first_item_desc_preview="",
                    api_cost=0,
                    error="SCRAPFLY_API_KEY missing",
                )
            )
            raise RuntimeError("SCRAPFLY_API_KEY missing")
        payload, debug = self._fetch_aweme_post_payload(sec_uid)
        self.last_fetch_debug = asdict(debug)
        return parse_aweme_post_response(payload, limit=limit)

    def _fetch_aweme_post_payload(self, sec_uid: str) -> tuple[dict, VideoFetchDebug]:
        request_url = f"https://www.douyin.com/user/{sec_uid}"
        aweme_path = "/aweme/v1/web/aweme/post/"
        scenario = b64encode(json.dumps([{"wait": 5000}], ensure_ascii=False).encode("utf-8")).decode("ascii")
        params = {
            "key": self.scrapfly_api_key,
            "url": request_url,
            "asp": "true",
            "render_js": "true",
            "country": "cn",
            "retry": "false",
            "timeout": "90000",
            "wait_for_selector": f"xhr:{aweme_path}",
            "js_scenario": scenario,
        }
        response = httpx.get("https://api.scrapfly.io/scrape", params=params, timeout=90)
        response.raise_for_status()
        payload = response.json()
        xhr_calls = (((payload.get("result") or {}).get("browser_data") or {}).get("xhr_call")) or []
        matched = None
        for call in xhr_calls:
            call_url = call.get("url") or ""
            if aweme_path in call_url and f"sec_user_id={sec_uid}" in call_url:
                matched = call
                break
        if not matched:
            browser_data = (payload.get("result") or {}).get("browser_data") or {}
            debug = VideoFetchDebug(
                request_url=str(response.request.url),
                status_code=response.status_code,
                aweme_list_length=0,
                first_item_desc_preview="",
                response_size=len(response.text),
                api_cost=int(response.headers.get("X-Scrapfly-Api-Cost", "0") or 0),
                error=json.dumps(browser_data, ensure_ascii=False)[:1000] or "aweme/post xhr not captured",
            )
            raise RuntimeError(debug.error)
        response_body = ((matched.get("response") or {}).get("body")) or "{}"
        aweme_payload = json.loads(response_body)
        aweme_list = aweme_payload.get("aweme_list") or []
        first_desc = aweme_list[0].get("desc", "")[:100] if aweme_list else ""
        debug = VideoFetchDebug(
            request_url=str(response.request.url),
            status_code=response.status_code,
            aweme_list_length=len(aweme_list),
            first_item_desc_preview=first_desc,
            matched_xhr_url=matched.get("url"),
            response_size=len(response.text),
            api_cost=int(response.headers.get("X-Scrapfly-Api-Cost", "0") or 0),
        )
        return aweme_payload, debug

    # TODO: Fallback B would sign /aweme/post with a_bogus/X-Bogus using a maintained JS signer.
