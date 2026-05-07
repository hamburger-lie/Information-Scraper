from __future__ import annotations

import re

from app.services.contact_extraction import extract_contacts


ID_MARKER_RE = re.compile(r"(?:关注)?抖音号[:：]\s*")
META_MARKERS = ("关注抖音号:", "抖音号:", "认证徽章", "发过相关视频")
CONTACT_LABELS = {
    "email": "邮箱",
    "wechat": "微信",
    "qq": "QQ",
    "phone": "电话",
    "xhs": "小红书",
}


def normalize_search_row(row: dict) -> dict:
    polluted_name = str(row.get("昵称") or "").strip()
    polluted_bio = str(row.get("简介") or "").strip()

    nickname = _extract_nickname(polluted_name)
    metadata_tail = _extract_metadata_tail(polluted_name)
    douyin_id = _extract_douyin_id(polluted_bio, row.get("抖音号"))
    likes_text = _extract_likes(metadata_tail, douyin_id)
    fans_text = _extract_fans(metadata_tail)
    bio = _extract_bio(metadata_tail, polluted_bio, fans_text, nickname, douyin_id)
    contacts = _merge_contacts(row, bio)

    return {
        "昵称": nickname,
        "抖音号": douyin_id,
        "获赞数": likes_text,
        "粉丝数": fans_text or str(row.get("粉丝数") or "").strip(),
        "简介": bio,
        "搜索词": str(row.get("搜索词") or "").strip(),
        "联系方式": _format_contacts(contacts),
        "主页URL": str(row.get("主页URL") or "").strip(),
    }


def normalize_search_rows(rows: list[dict]) -> list[dict]:
    return [normalize_search_row(row) for row in rows]


def _extract_nickname(text: str) -> str:
    value = text
    for marker in META_MARKERS:
        if marker in value:
            value = value.split(marker, 1)[0].strip()
            break
    return value.lstrip("_＿ ").strip()


def _extract_metadata_tail(text: str) -> str:
    match = ID_MARKER_RE.search(text)
    if match:
        return text[match.end() :].strip()
    return text


def _extract_douyin_id(polluted_bio: str, fallback_raw) -> str:
    bio_match = re.match(r"([A-Za-z0-9._-]{5,30})\s+", polluted_bio)
    if bio_match:
        return bio_match.group(1)

    fallback = str(fallback_raw or "").strip()
    if fallback and not re.fullmatch(r"\d", fallback):
        return fallback
    return ""


def _extract_likes(metadata_tail: str, douyin_id: str) -> str:
    if "获赞" not in metadata_tail:
        return ""
    prefix = metadata_tail.split("获赞", 1)[0].strip()
    if douyin_id and prefix.startswith(douyin_id):
        return prefix[len(douyin_id) :].strip()
    return prefix


def _extract_fans(metadata_tail: str) -> str:
    if "获赞" not in metadata_tail or "粉丝" not in metadata_tail:
        return ""
    middle = metadata_tail.split("获赞", 1)[1]
    return middle.split("粉丝", 1)[0].strip()


def _extract_bio(metadata_tail: str, polluted_bio: str, fans_text: str, nickname: str, douyin_id: str) -> str:
    bio = ""
    if fans_text and f"{fans_text}粉丝" in metadata_tail:
        bio = metadata_tail.split(f"{fans_text}粉丝", 1)[1].strip()
    if not bio:
        bio = polluted_bio

    bio = re.sub(r"\s+", " ", bio).strip()
    if douyin_id:
        bio = re.sub(rf"^{re.escape(douyin_id)}\d*\s*", "", bio).strip()
    if nickname and bio.endswith(nickname):
        bio = bio[: -len(nickname)].strip()
    return bio


def _merge_contacts(row: dict, bio: str) -> list[tuple[str, str]]:
    ordered: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for key in ("email", "wechat", "qq", "phone", "xhs"):
        value = str(row.get(key) or "").strip()
        if value:
            pair = (key, value)
            if pair not in seen:
                seen.add(pair)
                ordered.append(pair)

    for item in extract_contacts(bio, "signature"):
        pair = (item.contact_type, item.contact_value)
        if pair not in seen:
            seen.add(pair)
            ordered.append(pair)
    return ordered


def _format_contacts(items: list[tuple[str, str]]) -> str:
    return " / ".join(f"{CONTACT_LABELS.get(kind, kind)}: {value}" for kind, value in items)
