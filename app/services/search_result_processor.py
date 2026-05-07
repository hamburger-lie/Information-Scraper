from __future__ import annotations

from collections import OrderedDict

from app.services.contact_extraction import extract_contacts
from app.services.target_filter import detect_beauty_fashion


STORE_KEYWORDS = (
    "官方旗舰店",
    "旗舰店",
    "专营店",
    "专卖店",
    "店铺",
    "店账号",
    "旗舰店账号",
    "店铺账号",
    "官方账号",
    "授权账号",
    "授权帐号",
)
AMBIGUOUS_KEYWORDS = {"空瓶记"}
AMBIGUOUS_SUPPORT_WORDS = (
    "护肤",
    "美妆",
    "彩妆",
    "空瓶",
    "回购",
    "用完",
    "敏感肌",
    "油皮",
    "干皮",
    "防晒",
    "面膜",
    "精华",
    "乳液",
    "面霜",
    "试色",
)
EMPTY_BIO_MARKERS = {"", "此用户没有填写简介", "暂无简介"}


def process_search_rows(rows: list[dict], min_fans: int | None = 10_000, max_fans: int | None = 800_000) -> list[dict]:
    merged = _dedupe_rows(rows)
    processed: list[dict] = []
    for row in merged:
        nickname = _clean_nickname((row.get("昵称") or "").strip())
        bio = (row.get("简介") or "").strip()
        keyword = (row.get("搜索词") or "").strip()
        profile_url = (row.get("主页URL") or "").strip()
        follower_count = _parse_optional_int(row.get("粉丝数"))

        beauty = detect_beauty_fashion(bio, nickname, "")
        is_store = _is_store_account(nickname, bio)
        drop_reason = ""

        if is_store:
            drop_reason = "brand_or_store_account"
        elif _is_ambiguous_noise(keyword, nickname, bio, beauty.is_match):
            drop_reason = "ambiguous_keyword_noise"
        elif follower_count is None:
            drop_reason = "missing_follower_count"
        elif min_fans is not None and follower_count < min_fans:
            drop_reason = "fans_below_range"
        elif max_fans is not None and follower_count > max_fans:
            drop_reason = "fans_above_range"
        elif not beauty.is_match:
            drop_reason = "beauty_relevance_low"

        contacts = extract_contacts(bio, "signature")
        relevance_score = _score_row(
            beauty_match=beauty.is_match,
            has_contact=bool(contacts),
            follower_count=follower_count,
            bio=bio,
            nickname=nickname,
            keyword=keyword,
            is_store=is_store,
        )
        processed.append(
            {
                "昵称": nickname,
                "粉丝数": follower_count or "",
                "简介": bio,
                "搜索词": keyword,
                "命中搜索词": row.get("命中搜索词") or keyword,
                "主页URL": profile_url,
                "is_beauty_relevant": "是" if beauty.is_match else "否",
                "is_store_account": "是" if is_store else "否",
                "is_candidate": "否" if drop_reason else "是",
                "drop_reason": drop_reason,
                "relevance_score": str(relevance_score),
                "email": _join_contacts(contacts, "email", row.get("email")),
                "wechat": _join_contacts(contacts, "wechat", row.get("wechat")),
                "qq": _join_contacts(contacts, "qq", row.get("qq")),
                "phone": _join_contacts(contacts, "phone", row.get("phone")),
            }
        )

    processed.sort(
        key=lambda item: (
            item["is_candidate"] != "是",
            -int(item["relevance_score"] or 0),
            -(_parse_optional_int(item["粉丝数"]) or 0),
        )
    )
    return processed


def _dedupe_rows(rows: list[dict]) -> list[dict]:
    merged: OrderedDict[str, dict] = OrderedDict()
    for row in rows:
        profile_url = (row.get("主页URL") or "").strip()
        if not profile_url:
            continue
        if profile_url not in merged:
            merged[profile_url] = dict(row)
            merged[profile_url]["命中搜索词"] = (row.get("搜索词") or "").strip()
            continue
        existing = merged[profile_url]
        keywords = [item for item in [existing.get("命中搜索词"), row.get("搜索词")] if item]
        deduped_keywords = []
        for item in keywords:
            if item not in deduped_keywords:
                deduped_keywords.append(item)
        existing["命中搜索词"] = " / ".join(deduped_keywords)
        if not existing.get("简介") and row.get("简介"):
            existing["简介"] = row.get("简介")
        if not existing.get("粉丝数") and row.get("粉丝数"):
            existing["粉丝数"] = row.get("粉丝数")
    return list(merged.values())


def _clean_nickname(raw: str) -> str:
    text = (raw or "").strip()
    for marker in ("关注抖音号:", "认证徽章", "发过相关视频", "抖音号:"):
        if marker in text:
            text = text.split(marker, 1)[0].strip()
            break
    text = text.lstrip("_＿ ").strip()
    return text


def _is_store_account(nickname: str, bio: str) -> bool:
    text = f"{nickname} {bio}"
    return any(keyword in text for keyword in STORE_KEYWORDS)


def _is_ambiguous_noise(keyword: str, nickname: str, bio: str, beauty_match: bool) -> bool:
    if keyword not in AMBIGUOUS_KEYWORDS:
        return False
    if beauty_match:
        return False
    if bio in EMPTY_BIO_MARKERS:
        return True
    support_text = f"{nickname} {bio}"
    return not any(word in support_text for word in AMBIGUOUS_SUPPORT_WORDS)


def _score_row(
    *,
    beauty_match: bool,
    has_contact: bool,
    follower_count: int | None,
    bio: str,
    nickname: str,
    keyword: str,
    is_store: bool,
) -> int:
    score = 0
    if beauty_match:
        score += 40
    if has_contact:
        score += 20
    if follower_count is not None:
        if 10_000 <= follower_count <= 800_000:
            score += 20
        elif follower_count > 800_000:
            score += 8
    commerce_words = ("橱窗", "直播", "好物", "开播", "商务", "合作")
    if any(word in f"{bio} {nickname}" for word in commerce_words):
        score += 15
    if keyword and keyword in f"{nickname} {bio}":
        score += 5
    if is_store:
        score -= 40
    return max(score, 0)


def _join_contacts(contacts: list, contact_type: str, existing: str | None) -> str:
    found = [item.contact_value for item in contacts if item.contact_type == contact_type]
    if found:
        return " / ".join(found)
    return (existing or "").strip()


def _parse_optional_int(value) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None
