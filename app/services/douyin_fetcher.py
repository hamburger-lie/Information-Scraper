import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import time
from urllib.parse import unquote

import httpx

from app.services.douyin_client import build_profile_url, parse_sec_uid
from app.services.rate_limiter import RateLimiter


@dataclass(frozen=True)
class ProfileRaw:
    profile_url: str
    nickname: str | None
    douyin_id: str | None
    sec_uid: str | None
    avatar_url: str | None
    signature: str | None
    follower_count: int | None
    following_count: int | None
    total_favorited: int | None
    aweme_count: int | None
    region: str | None
    verify_info: str | None
    raw_snapshot_json: dict
    scraped_at: datetime
    fetch_log: dict
    html_path: str | None


class DouyinProfileFetcher:
    def __init__(self, scrapfly_api_key: str | None = None, delay_seconds: float = 3.0) -> None:
        self.scrapfly_api_key = scrapfly_api_key
        self.rate_limiter = RateLimiter(delay_seconds)
        self.max_retries = 0
        self.last_fetch_log: dict = {"attempts": []}

    def fetch(self, profile_url: str) -> ProfileRaw:
        self.rate_limiter.wait()
        fetch_log = {"attempts": []}
        self.last_fetch_log = fetch_log
        last_error = None
        for attempt in range(self.max_retries + 1):
            for candidate_url in self._candidate_urls(profile_url):
                try:
                    html, meta = self._fetch_http(candidate_url)
                    try:
                        profile = self._parse_with_evidence(profile_url, candidate_url, html, fetch_log, meta)
                    except Exception as exc:
                        last_error = exc
                        fetch_log["attempts"].append({**meta, "error": str(exc), "retry_attempt": attempt})
                        self.last_fetch_log = fetch_log
                        continue
                    return profile
                except Exception as exc:
                    last_error = exc
                    fetch_log["attempts"].append(
                        {
                            "method": "direct_http",
                            "request_url": candidate_url,
                            "error": str(exc),
                            "retry_attempt": attempt,
                        }
                    )
                if self.scrapfly_api_key:
                    try:
                        html, meta = self._fetch_scrapfly(candidate_url)
                        try:
                            profile = self._parse_with_evidence(profile_url, candidate_url, html, fetch_log, meta)
                        except Exception as exc:
                            last_error = exc
                            fetch_log["attempts"].append({**meta, "error": str(exc), "retry_attempt": attempt})
                            self.last_fetch_log = fetch_log
                            continue
                        return profile
                    except Exception as exc:
                        last_error = exc
                        fetch_log["attempts"].append(
                            {
                                "method": "scrapfly",
                                "request_url": candidate_url,
                                "error": str(exc),
                                "retry_attempt": attempt,
                            }
                        )
            if attempt < self.max_retries:
                time.sleep(5 * (2**attempt))
        self.last_fetch_log = fetch_log
        raise RuntimeError(f"fetch failed: {last_error}")

    def _candidate_urls(self, profile_url: str) -> list[str]:
        sec_uid = parse_sec_uid(profile_url)
        clean_profile_url = build_profile_url(sec_uid) if sec_uid else profile_url
        urls = [clean_profile_url]
        if sec_uid and "iesdouyin.com" not in clean_profile_url:
            urls.append(f"https://www.iesdouyin.com/share/user/{sec_uid}")
        return urls

    def _parse_with_evidence(self, profile_url: str, request_url: str, html: str, fetch_log: dict, meta: dict) -> ProfileRaw:
        provisional_sec_uid = parse_sec_uid(request_url) or request_url.rstrip("/").split("/")[-1].split("?", 1)[0] or "unknown"
        html_path = self._save_html(provisional_sec_uid, html)
        profile = parse_profile_html(profile_url, html)
        if profile.sec_uid and profile.sec_uid != provisional_sec_uid:
            html_path = self._save_html(profile.sec_uid, html)
        data = profile.__dict__.copy()
        fetch_log["attempts"].append(meta)
        data["fetch_log"] = {
            **fetch_log,
            "user_preview": profile.fetch_log.get("user_preview", ""),
        }
        data["html_path"] = str(html_path)
        return ProfileRaw(**data)

    def _fetch_scrapfly(self, profile_url: str) -> tuple[str, dict]:
        api_url = "https://api.scrapfly.io/scrape"
        import base64, json as _json
        js_scenario = base64.b64encode(_json.dumps([{"wait": 3000}]).encode()).decode()
        params = {
            "key": self.scrapfly_api_key,
            "url": profile_url,
            "asp": "true",
            "render_js": "true",
            "country": "cn",
            "proxy_pool": "public_residential_pool",
            "js_scenario": js_scenario,
        }
        response = httpx.get(api_url, params=params, timeout=90)
        response.raise_for_status()
        payload = response.json()
        result = payload.get("result") or {}
        content = result.get("content")
        if not content:
            raise RuntimeError("scrapfly returned no html content")
        return content, {
            "method": "scrapfly",
            "request_url": str(response.request.url),
            "status_code": response.status_code,
            "response_size": len(content),
            "api_cost": int(response.headers.get("X-Scrapfly-Api-Cost", "0") or 0),
        }

    def _fetch_http(self, profile_url: str) -> tuple[str, dict]:
        response = httpx.get(
            profile_url,
            timeout=30,
            follow_redirects=True,
            headers={
                "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "accept-language": "zh-CN,zh;q=0.9",
            },
        )
        response.raise_for_status()
        return response.text, {
            "method": "direct_http",
            "request_url": str(response.request.url),
            "status_code": response.status_code,
            "response_size": len(response.text),
        }

    def _save_html(self, sec_uid: str, html: str) -> Path:
        path = Path("examples") / f"last_fetch_{sec_uid}.html"
        path.write_text(html, encoding="utf-8")
        return path


def _find_ssr_json(html: str) -> dict:
    render = re.search(r'id="RENDER_DATA"[^>]*>(.*?)</script>', html, re.S)
    if render:
        decoded = json.loads(unquote(render.group(1)))
        if _looks_like_profile_data(decoded):
            return decoded
    hydrated = re.search(r'<script[^>]*id="_SSR_HYDRATED_DATA"[^>]*>(.*?)</script>', html, re.S)
    if hydrated:
        decoded = json.loads(hydrated.group(1))
        if _looks_like_profile_data(decoded):
            return decoded
    flight = _find_react_flight_data(html)
    if flight:
        return flight
    fallback = re.search(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', html, re.S)
    if fallback:
        decoded = json.loads(fallback.group(1))
        if _looks_like_profile_data(decoded):
            return decoded
    return {}


def _looks_like_profile_data(decoded: dict) -> bool:
    text = json.dumps(decoded, ensure_ascii=False)[:2000]
    return any(token in text for token in ('"secUid"', '"uniqueId"', '"nickname"', '"desc"', '"followerCount"'))


def _find_react_flight_data(html: str) -> dict:
    for match in re.finditer(r'self\.__pace_f\.push\(\[1,"(.*?)"\]\)', html, re.S):
        payload = match.group(1)
        try:
            decoded = json.loads(f'"{payload}"')
        except json.JSONDecodeError:
            continue
        if not decoded or ":" not in decoded:
            continue
        _, json_part = decoded.split(":", 1)
        try:
            data = json.loads(json_part)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list) and len(data) >= 4 and isinstance(data[3], dict):
            candidate = data[3]
            if "user" in candidate or "awemeList" in candidate or "post" in candidate:
                return candidate
    return {}


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk(value)


def _first_user(raw: dict) -> dict:
    if isinstance(raw.get("user"), dict) and isinstance(raw["user"].get("user"), dict):
        return raw["user"]["user"]
    for item in _walk(raw):
        if "signature" in item and any(key in item for key in ("nickname", "uniqueId", "uid", "secUid")):
            return item
        if "desc" in item and any(key in item for key in ("nickname", "uniqueId", "uid", "secUid", "realName")):
            return {
                "nickname": item.get("nickname") or item.get("realName"),
                "uniqueId": item.get("uniqueId"),
                "secUid": item.get("secUid"),
                "avatarLarger": item.get("avatar300Url") or item.get("avatarUrl"),
                "signature": item.get("desc"),
                "followerCount": item.get("followerCount"),
                "followingCount": item.get("followingCount"),
                "totalFavorited": item.get("totalFavorited"),
                "awemeCount": item.get("awemeCount"),
                "region": item.get("ipLocation") or item.get("region"),
                "customVerify": item.get("customVerify"),
            }
    return raw.get("user", {}) if isinstance(raw.get("user"), dict) else {}


def parse_profile_html(profile_url: str, html: str) -> ProfileRaw:
    raw = _find_ssr_json(html)
    if not raw:
        raise RuntimeError("SSR JSON not found in fetched HTML")
    user = _first_user(raw)
    if not user:
        raise RuntimeError("user object not found in SSR JSON")
    stats = user.get("stats") or user.get("authorStats") or {}
    user_preview = json.dumps(user, ensure_ascii=False)[:500]
    return ProfileRaw(
        profile_url=profile_url,
        nickname=user.get("nickname") or user.get("realName"),
        douyin_id=user.get("uniqueId") or user.get("shortId"),
        sec_uid=user.get("secUid") or user.get("sec_uid"),
        avatar_url=user.get("avatarLarger") or user.get("avatarThumb"),
        signature=user.get("signature") or user.get("desc"),
        follower_count=user.get("followerCount") or stats.get("followerCount"),
        following_count=user.get("followingCount") or stats.get("followingCount"),
        total_favorited=user.get("totalFavorited") or stats.get("heartCount"),
        aweme_count=user.get("awemeCount") or stats.get("videoCount"),
        region=user.get("region") or user.get("ipLocation"),
        verify_info=user.get("enterpriseVerifyReason") or user.get("customVerify"),
        raw_snapshot_json=raw,
        scraped_at=datetime.now(timezone.utc),
        fetch_log={"user_preview": user_preview},
        html_path=None,
    )
