import argparse
import asyncio
import csv
import io
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).parent
OUTPUT_CSV = BASE_DIR / "达人建联清单.csv"

sys.path.insert(0, str(BASE_DIR))
os.chdir(str(BASE_DIR))

from dotenv import load_dotenv

from app.api.routes import _process_creator_sync
from app.core.database import SessionLocal
from app.models import Contact, Creator
from app.services.douyin_searcher import DouyinSearcher
from app.services.pipeline import Pipeline

load_dotenv()


def export_csv() -> None:
    db = SessionLocal()
    try:
        creators = db.query(Creator).order_by(Creator.id.asc()).all()
        contacts = db.query(Contact).order_by(Contact.id.asc()).all()
    finally:
        db.close()

    grouped_contacts: dict[int, list[Contact]] = defaultdict(list)
    for row in contacts:
        grouped_contacts[row.creator_id].append(row)

    rows = [[
        "昵称", "抖音号", "粉丝数", "签名", "状态", "首次搜索词", "来源",
        "是否美妆", "目标评分", "email", "wechat", "qq", "phone", "主页URL",
    ]]

    for creator in creators:
        creator_contacts = grouped_contacts.get(creator.id, [])

        def join_contact(contact_type: str) -> str:
            return " / ".join(
                item.contact_value for item in creator_contacts if item.contact_type == contact_type and item.is_valid
            )

        rows.append([
            creator.nickname or "",
            creator.douyin_id or "",
            creator.follower_count or "",
            (creator.signature or "").replace("\n", " "),
            creator.status,
            creator.search_keyword or "",
            creator.source or "",
            "是" if creator.is_beauty_fashion else "否",
            creator.target_match_score or 0,
            join_contact("email"),
            join_contact("wechat"),
            join_contact("qq"),
            join_contact("phone"),
            creator.profile_url or "",
        ])

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as handle:
        csv.writer(handle).writerows(rows)

    total = len(rows) - 1
    has_contact = sum(1 for row in rows[1:] if any(row[9:13]))
    print(f"  ✅ 导出 {total} 条达人 → {OUTPUT_CSV}")
    print(f"  📧 其中 {has_contact} 条有联系方式")


async def run_pipeline(
    keywords: list[str],
    pages_per_keyword: int,
    concurrency: int,
    search_type: str = "user",
    fan_filter: str | None = None,
) -> int:
    searcher = DouyinSearcher(search_type=search_type, fan_filter=fan_filter)
    pipeline = Pipeline(searcher=searcher, process_creator=_process_creator_sync)
    return await pipeline.run(keywords, pages_per_keyword=pages_per_keyword, concurrency=concurrency)


def main() -> None:
    parser = argparse.ArgumentParser(description="抖音达人建联统一 Pipeline")
    parser.add_argument("--keywords", default="美妆测评,护肤推荐,化妆教程,口红试色,好物分享美妆", help="搜索关键词，逗号分隔")
    parser.add_argument("--pages-per-keyword", type=int, default=2, help="每个关键词翻页数")
    parser.add_argument("--concurrency", type=int, default=3, help="主页抓取并发数")
    parser.add_argument("--search-type", default="user", choices=["user", "video"], help="搜索类型: user=用户搜索, video=视频搜索")
    parser.add_argument("--fan-filter", default=None, help="粉丝数筛选 (仅 user 模式)，如: 1万-5万, 5万-10万, 10万-50万")
    args = parser.parse_args()

    keywords = [item.strip() for item in args.keywords.split(",") if item.strip()]
    if not keywords:
        raise SystemExit("keywords is required")

    print("🚀 抖音达人建联统一 Pipeline 启动")
    print(f"   关键词: {', '.join(keywords)}")
    print(f"   搜索模式: {args.search_type}")
    if args.fan_filter:
        print(f"   粉丝筛选: {args.fan_filter}")
    print(f"   每词页数: {args.pages_per_keyword}")
    print(f"   并发数: {args.concurrency}")

    started_at = time.time()
    try:
        task_id = asyncio.run(run_pipeline(
            keywords, args.pages_per_keyword, args.concurrency,
            search_type=args.search_type, fan_filter=args.fan_filter,
        ))
    except RuntimeError as exc:
        print(f"❌ Pipeline 未完成：{exc}")
        raise SystemExit(1) from exc
    print(f"   搜索任务 ID: {task_id}")
    export_csv()
    elapsed = time.time() - started_at
    print(f"🏁 Pipeline 完成，耗时 {elapsed / 60:.1f} 分钟")


if __name__ == "__main__":
    main()
