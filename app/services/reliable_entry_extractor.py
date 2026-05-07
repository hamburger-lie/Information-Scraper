import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx


RELIABLE_ENTRY_SOURCE = "reliable_entry"
SEC_UID_PATTERN = re.compile(r"MS4wLjAB[A-Za-z0-9_-]{20,}")
PROFILE_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?(?:douyin\.com|iesdouyin\.com)/(?:user|share/user)/(?P<uid>[A-Za-z0-9_-]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReliableEntry:
    sec_uid: str
    profile_url: str
    source_kind: str
    raw_match: str
    discovered_at: datetime


def normalize_profile_url(sec_uid: str) -> str:
    return f"https://www.douyin.com/user/{sec_uid}"


def _entry_for_sec_uid(sec_uid: str, source_kind: str, raw_match: str) -> ReliableEntry:
    return ReliableEntry(
        sec_uid=sec_uid,
        profile_url=normalize_profile_url(sec_uid),
        source_kind=source_kind,
        raw_match=raw_match,
        discovered_at=datetime.now(timezone.utc),
    )


def extract_reliable_entries(text: str | None) -> list[ReliableEntry]:
    """Extract only entries that already contain a recoverable Douyin sec_uid."""
    if not text:
        return []

    entries: list[ReliableEntry] = []
    seen: set[str] = set()

    for match in PROFILE_URL_PATTERN.finditer(text):
        uid = match.group("uid")
        if not SEC_UID_PATTERN.fullmatch(uid):
            continue
        if uid in seen:
            continue
        seen.add(uid)
        entries.append(_entry_for_sec_uid(uid, "direct_profile_url", match.group(0)))

    for match in SEC_UID_PATTERN.finditer(text):
        sec_uid = match.group(0)
        if sec_uid in seen:
            continue
        seen.add(sec_uid)
        entries.append(_entry_for_sec_uid(sec_uid, "public_page_sec_uid", sec_uid))

    return entries


def fetch_public_page_text(source_url: str) -> str:
    parts = urlsplit(source_url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("source_url must be an http(s) URL")
    hostname = (parts.hostname or "").lower()
    if hostname in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        raise ValueError("source_url must be a public URL")

    response = httpx.get(
        source_url,
        follow_redirects=True,
        timeout=20,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    response.raise_for_status()
    return response.text
