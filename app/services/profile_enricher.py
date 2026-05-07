from __future__ import annotations

import json


LIVE_KEYWORDS = ("直播", "开播", "直播间", "来直播间", "进直播间", "不见不散", "直播时间")


def normalize_region(region: str | None) -> str:
    text = (region or "").strip()
    if not text or text == "$undefined":
        return ""
    return text.replace("IP属地：", "").strip()


def infer_live_status(profile: dict) -> str:
    signature = profile.get("signature") or ""
    raw = profile.get("raw_snapshot_json") or {}
    if _has_explicit_live_fields(raw):
        return "正在直播"
    if _has_live_keywords(signature) or _has_store_cards(raw):
        return "有直播痕迹"
    return "无明显直播痕迹"


def _has_live_keywords(signature: str) -> bool:
    return any(keyword in (signature or "") for keyword in LIVE_KEYWORDS)


def _has_explicit_live_fields(raw: dict) -> bool:
    for item in _walk(raw):
        if not isinstance(item, dict):
            continue
        if any(key in item for key in ("room_id", "live_room", "liveRoom")):
            return True
        if item.get("live_status") not in (None, 0, "0", False, "$undefined"):
            return True
    return False


def _has_store_cards(raw: dict) -> bool:
    for item in _walk(raw):
        if not isinstance(item, dict):
            continue
        card_entries = item.get("cardEntries")
        if not isinstance(card_entries, list):
            continue
        for entry in card_entries:
            if not isinstance(entry, dict):
                continue
            card_data = entry.get("card_data")
            if isinstance(card_data, str):
                if "product_count" in card_data or "\"is_store\":true" in card_data:
                    return True
                try:
                    decoded = json.loads(card_data)
                except Exception:
                    decoded = None
                if isinstance(decoded, dict) and (decoded.get("is_store") or int(decoded.get("product_count") or 0) > 0):
                    return True
    return False


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk(value)
