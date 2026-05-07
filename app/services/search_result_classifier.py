from __future__ import annotations

import json
import os
import re
from typing import Callable

import httpx

from app.services.contact_extraction import extract_contacts


DEEPSEEK_BASE_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_DEEPSEEK_MODEL = "deepseek-chat"
CONTACT_LABELS = {
    "email": "邮箱",
    "wechat": "微信",
    "qq": "QQ",
    "phone": "电话",
    "xhs": "小红书",
}


def build_classified_rows(
    raw_rows: list[dict],
    classify_batch: Callable[[list[dict]], list[dict]],
    batch_size: int = 20,
) -> list[dict]:
    normalized = [_normalize_row(index, row) for index, row in enumerate(raw_rows)]
    classified: dict[int, str] = {}

    for start in range(0, len(normalized), batch_size):
        batch = normalized[start : start + batch_size]
        labels = classify_batch(batch)
        for item in labels:
            index = item.get("index")
            category = (item.get("category") or "").strip()
            if isinstance(index, int) and category:
                classified[index] = category

    output: list[dict] = []
    for row in normalized:
        output.append(
            {
                "昵称": row["nickname"],
                "抖音号": row["douyin_id"],
                "粉丝数": row["follower_count"],
                "简介": row["bio"],
                "类目": classified.get(row["index"], "未分类"),
                "联系方式": row["contact_summary"],
                "主页URL": row["profile_url"],
            }
        )
    return output


class DeepSeekBatchClassifier:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_DEEPSEEK_MODEL,
        timeout: int = 120,
    ) -> None:
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        self.model = model
        self.timeout = timeout
        if not self.api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is required")

    def classify(self, items: list[dict]) -> list[dict]:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": _user_prompt(items)},
            ],
            "temperature": 0.1,
            "max_tokens": 3000,
            "response_format": {"type": "json_object"},
        }
        response = httpx.post(
            DEEPSEEK_BASE_URL,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        items = parsed.get("items") or []
        return [item for item in items if isinstance(item, dict)]


def _normalize_row(index: int, row: dict) -> dict:
    nickname = _clean_nickname((row.get("昵称") or "").strip())
    douyin_id = _clean_douyin_id((row.get("抖音号") or "").strip())
    bio = _clean_bio((row.get("简介") or "").strip(), douyin_id, nickname)
    contacts = _merge_contacts(row, bio)
    return {
        "index": index,
        "nickname": nickname,
        "douyin_id": douyin_id,
        "follower_count": str(row.get("粉丝数") or "").strip(),
        "bio": bio,
        "keyword": str(row.get("搜索词") or "").strip(),
        "profile_url": str(row.get("主页URL") or "").strip(),
        "contact_summary": _format_contacts(contacts),
    }


def _clean_nickname(raw: str) -> str:
    text = (raw or "").strip()
    for marker in ("关注抖音号:", "认证徽章", "发过相关视频", "抖音号:"):
        if marker in text:
            text = text.split(marker, 1)[0].strip()
            break
    text = text.lstrip("_＿ ").strip()
    return text


def _clean_douyin_id(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"\d", text):
        return ""
    return text


def _clean_bio(raw: str, douyin_id: str, nickname: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if douyin_id:
        text = re.sub(rf"^{re.escape(douyin_id)}\d*\s*", "", text).strip()
    if nickname:
        text = text.replace(nickname, "").strip()
    return text


def _merge_contacts(row: dict, bio: str) -> list[tuple[str, str]]:
    ordered: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for key in ("email", "wechat", "qq", "phone", "xhs"):
        value = str(row.get(key) or "").strip()
        if value:
            item = (key, value)
            if item not in seen:
                seen.add(item)
                ordered.append(item)

    for item in extract_contacts(bio, "signature"):
        pair = (item.contact_type, item.contact_value)
        if pair not in seen:
            seen.add(pair)
            ordered.append(pair)
    return ordered


def _format_contacts(items: list[tuple[str, str]]) -> str:
    return " / ".join(f"{CONTACT_LABELS.get(kind, kind)}: {value}" for kind, value in items)


def _system_prompt() -> str:
    return (
        "你是一个抖音达人数据分类助手。"
        "请根据昵称、简介、搜索词，把每条记录分类到且只能分类到以下一个类目："
        "护肤、敏感肌护肤、成分党护肤、底妆测评、唇妆/口红、眼妆/彩妆、好物分享、美妆综合、品牌/店铺号、非目标。"
        "优先根据简介和身份判断，不要只看搜索词。"
        "品牌、官方号、旗舰店、专营店、授权号归为 品牌/店铺号。"
        "明显与美妆护肤达人目标不符的归为 非目标。"
        "输出 JSON 对象，格式必须是 {'items':[{'index':0,'category':'护肤'}]}。"
    )


def _user_prompt(items: list[dict]) -> str:
    payload = [
        {
            "index": item["index"],
            "昵称": item["nickname"],
            "抖音号": item["douyin_id"],
            "粉丝数": item["follower_count"],
            "简介": item["bio"],
            "搜索词": item["keyword"],
        }
        for item in items
    ]
    return "请批量分类以下达人记录，只返回 JSON：\n" + json.dumps(payload, ensure_ascii=False)
