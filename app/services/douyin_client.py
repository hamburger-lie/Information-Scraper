from dataclasses import dataclass
from urllib.parse import quote


SEARCH_BASE_URL = "https://www.douyin.com/search"
PROFILE_BASE_URL = "https://www.douyin.com/user"


@dataclass(frozen=True)
class DouyinSearchCard:
    sec_uid: str
    nickname: str | None
    profile_url: str
    signature: str | None = None
    follower_count: int | None = None
    keyword: str | None = None


def build_search_url(keyword: str, page_index: int = 0, search_type: str = "video") -> str:
    encoded = quote(keyword)
    offset = max(page_index, 0) * 15
    return f"{SEARCH_BASE_URL}/{encoded}?type={search_type}&aid=6383&offset={offset}"


def build_profile_url(sec_uid: str) -> str:
    return f"{PROFILE_BASE_URL}/{sec_uid}"


def parse_sec_uid(profile_url: str | None) -> str | None:
    if not profile_url:
        return None
    marker = "/user/"
    if marker not in profile_url:
        return None
    sec_uid = profile_url.split(marker, 1)[1].split("?", 1)[0].strip("/")
    return sec_uid or None
