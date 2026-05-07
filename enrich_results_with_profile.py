import argparse
import csv
import io
import json
import sqlite3
import sys
from pathlib import Path

from app.services.profile_enricher import infer_live_status, normalize_region


def _ensure_utf8_stdio() -> None:
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def enrich_rows_with_profile(rows: list[dict], profile_map: dict[str, dict]) -> tuple[list[dict], int]:
    enriched = []
    matched = 0
    for row in rows:
        profile_url = (row.get("主页URL") or "").strip()
        profile = profile_map.get(profile_url)
        if profile:
            matched += 1

        # Prefer API-sourced ip_location (from browser fetch) over DB profile region
        api_ip = (row.get("ip_location") or "").strip()
        if api_ip:
            ip_value = api_ip
        elif profile:
            ip_value = normalize_region(profile["region"])
        else:
            ip_value = ""

        # Prefer API-sourced gender over empty
        api_gender = (row.get("gender") or "").strip()

        enriched.append(
            {
                "昵称": row.get("昵称", ""),
                "抖音号": row.get("抖音号", ""),
                "获赞数": row.get("获赞数", ""),
                "粉丝数": row.get("粉丝数", ""),
                "IP属地": ip_value,
                "性别": api_gender,
                "直播判断": infer_live_status(profile) if profile else "",
                "简介": row.get("简介", ""),
                "类目": row.get("类目", ""),
                "联系方式": row.get("联系方式", ""),
                "主页URL": row.get("主页URL", ""),
            }
        )
    return enriched, matched


def add_crawl_time(rows: list[dict], crawl_time: str) -> list[dict]:
    return [{**row, "抓取时间": crawl_time} for row in rows]


def fetch_missing_profiles_for_rows(rows: list[dict], profile_map: dict[str, dict], fetcher) -> tuple[dict[str, dict], dict[str, int]]:
    merged_profiles = dict(profile_map)
    seen_urls: set[str] = set()
    stats = {"fetched": 0, "failed": 0, "skipped": 0}

    for row in rows:
        profile_url = (row.get("主页URL") or "").strip()
        if not profile_url or profile_url in seen_urls or profile_url in merged_profiles:
            stats["skipped"] += 1
            continue
        seen_urls.add(profile_url)
        try:
            profile = fetcher.fetch(profile_url)
        except Exception:
            stats["failed"] += 1
            continue
        merged_profiles[profile_url] = _profile_to_row_profile(profile)
        stats["fetched"] += 1

    return merged_profiles, stats


def _profile_to_row_profile(profile) -> dict:
    return {
        "region": getattr(profile, "region", "") or "",
        "signature": getattr(profile, "signature", "") or "",
        "raw_snapshot_json": getattr(profile, "raw_snapshot_json", {}) or {},
    }


def write_enriched_csv(output_path: Path, rows: list[dict]) -> None:
    fields = ["昵称", "抖音号", "获赞数", "粉丝数", "IP属地", "性别", "直播判断", "简介", "类目", "联系方式", "主页URL", "抓取时间"]
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="给结构化搜索结果补充主页源的 IP属地 和 直播判断")
    parser.add_argument("--input", default="搜索结果_500达人_新词_结构化_去公司店铺.csv", help="输入 CSV")
    parser.add_argument("--output", default="搜索结果_500达人_新词_结构化_去公司店铺_补IP直播.csv", help="输出 CSV")
    parser.add_argument("--db", default="dev.db", help="SQLite 数据库路径")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    rows = list(csv.DictReader(input_path.open(encoding="utf-8-sig")))
    profile_map = load_profiles(args.db)
    enriched, matched = enrich_rows_with_profile(rows, profile_map)
    write_enriched_csv(output_path, enriched)

    print(f"输入 {len(rows)} 条，匹配到主页数据 {matched} 条")
    print(f"输出文件: {output_path}")


def load_profiles(db_path: str) -> dict[str, dict]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT profile_url, region, signature, raw_snapshot_json FROM creators WHERE raw_snapshot_json IS NOT NULL AND raw_snapshot_json != ''")
    rows = cur.fetchall()
    conn.close()

    result: dict[str, dict] = {}
    for profile_url, region, signature, raw in rows:
        try:
            raw_json = json.loads(raw) if raw else {}
        except Exception:
            raw_json = {}
        result[profile_url] = {
            "region": region or "",
            "signature": signature or "",
            "raw_snapshot_json": raw_json,
        }
    return result


if __name__ == "__main__":
    main()
