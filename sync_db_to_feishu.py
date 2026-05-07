import argparse
import csv
import io
import json
import sqlite3
import sys
from pathlib import Path

from app.core.config import settings
from app.services.account_filter import is_corporate_or_store_account
from app.services.contact_extraction import extract_contacts
from app.services.douyin_searcher import DouyinSearcher
from app.services.feishu_bitable import FeishuBitableClient


def _ensure_utf8_stdio() -> None:
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def format_count(value) -> str:
    if value in (None, "", 0):
        return ""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return str(value)
    if number >= 100_000_000:
        return f"{number / 100_000_000:.1f}".rstrip("0").rstrip(".") + "亿"
    if number >= 10_000:
        return f"{number / 10_000:.1f}".rstrip("0").rstrip(".") + "万"
    return str(number)


def normalize_region(value: str) -> str:
    text = str(value or "").strip()
    if text.startswith("IP属地："):
        return text.split("：", 1)[1].strip()
    if text == "$undefined":
        return ""
    return text


def clean_nickname(value: str) -> str:
    return DouyinSearcher._clean_nickname(str(value or "").strip())


def parse_category(search_keyword: str, niche_tags: str) -> str:
    keyword = str(search_keyword or "").strip()
    if keyword:
        return keyword
    try:
        items = json.loads(niche_tags or "[]")
        if isinstance(items, list) and items:
            return str(items[0]).strip()
    except Exception:
        pass
    return ""


def extract_contact_summary(signature: str) -> str:
    contacts = extract_contacts(signature or "", "signature")
    seen: set[tuple[str, str]] = set()
    ordered: list[str] = []
    labels = {"wechat": "微信", "email": "邮箱", "phone": "电话", "qq": "QQ", "xhs": "小红书"}
    for item in contacts:
        pair = (item.contact_type, item.contact_value)
        if pair in seen:
            continue
        seen.add(pair)
        ordered.append(f"{labels.get(item.contact_type, item.contact_type)}: {item.contact_value}")
    return " / ".join(ordered)


def build_bitable_rows(records: list[dict], min_fans: int | None = None, max_fans: int | None = None) -> list[dict]:
    rows: list[dict] = []
    seen_keys: set[str] = set()
    for record in records:
        follower_count = record.get("follower_count")
        if min_fans is not None and (not follower_count or int(follower_count) < min_fans):
            continue
        if max_fans is not None and follower_count and int(follower_count) > max_fans:
            continue

        nickname = clean_nickname(record.get("nickname") or "")
        signature = str(record.get("signature") or "").strip()
        verify_info = str(record.get("verify_info") or "").strip()
        if is_corporate_or_store_account(raw_nickname=nickname, nickname=nickname, bio=signature):
            continue

        profile_url = str(record.get("profile_url") or "").strip()
        douyin_id = str(record.get("douyin_id") or "").strip()
        dedup_key = profile_url or douyin_id or nickname
        if not dedup_key or dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        rows.append(
            {
                "昵称": nickname,
                "抖音号": douyin_id,
                "获赞数": format_count(record.get("total_favorited")),
                "粉丝数": format_count(follower_count),
                "IP属地": normalize_region(record.get("region")),
                "性别": str(record.get("gender") or "").strip() if str(record.get("gender") or "").strip() != "未知" else "",
                "直播判断": "",
                "简介": signature,
                "类目": parse_category(record.get("search_keyword"), record.get("niche_tags")),
                "联系方式": extract_contact_summary(signature),
                "主页URL": profile_url,
                "抓取时间": str(record.get("scraped_at") or record.get("updated_at") or "").strip(),
            }
        )
    return rows


def load_creator_records(db_path: str) -> list[dict]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(
        """
        SELECT nickname, douyin_id, profile_url, signature, follower_count, total_favorited,
               region, gender, niche_tags, search_keyword, verify_info, scraped_at, updated_at
        FROM creators
        WHERE profile_url IS NOT NULL AND profile_url != ''
        ORDER BY COALESCE(updated_at, created_at) DESC
        """
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def write_csv(output_path: Path, rows: list[dict]) -> None:
    if not rows:
        output_path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="从 dev.db 直接筛选达人并同步飞书")
    parser.add_argument("--db", default="dev.db", help="SQLite 数据库路径")
    parser.add_argument("--min-fans", type=int, default=10000, help="最低粉丝数")
    parser.add_argument("--max-fans", type=int, default=800000, help="最高粉丝数")
    parser.add_argument("--csv-output", default="数据库直出_达人同步.csv", help="导出 CSV")
    parser.add_argument("--replace", action="store_true", help="先清空飞书再全量写入")
    args = parser.parse_args()

    records = load_creator_records(args.db)
    rows = build_bitable_rows(records, min_fans=args.min_fans, max_fans=args.max_fans)
    write_csv(Path(args.csv_output), rows)

    print(f"数据库读取: {len(records)} 条")
    print(f"筛选后保留: {len(rows)} 条")
    print(f"导出文件: {args.csv_output}")

    client = FeishuBitableClient(
        app_id=settings.feishu_app_id,
        app_secret=settings.feishu_app_secret,
        target_url=settings.feishu_bitable_target_url,
        app_token=settings.feishu_bitable_app_token,
        table_id=settings.feishu_bitable_table_id,
        view_id=settings.feishu_bitable_view_id,
    )
    inserted = client.sync_rows(rows, replace=args.replace)
    print(f"飞书同步完成: {inserted} 条")


if __name__ == "__main__":
    main()
