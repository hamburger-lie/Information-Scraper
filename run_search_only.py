"""轻量模式：只搜索 + 从搜索卡片直接提取联系方式 → 一次性写入飞书。

用法：
  python run_search_only.py
  python run_search_only.py --keywords "美妆测评,护肤推荐" --pages-per-keyword 5
  python run_search_only.py --keywords "美妆测评" --fan-filter "1万-5万" --contact-only
"""
import argparse
import asyncio
import csv
import io
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

# ── 最先执行：强制 stdout/stderr 无缓冲 + UTF-8 ──
os.environ["PYTHONUNBUFFERED"] = "1"
if sys.platform == "win32":
    os.system("")  # 激活 Windows 终端 ANSI/UTF-8 支持
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True)

BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))
os.chdir(str(BASE_DIR))

from app.core.config import settings
from app.services.contact_extraction import extract_contacts
from app.services.feishu_bitable import FeishuBitableClient
from app.services.douyin_searcher import DouyinSearcher
from app.services.search_filters import apply_follower_filter
from app.services.account_filter import is_corporate_or_store_account
from app.services.douyin_card_normalizer import normalize_search_rows


DEFAULT_KEYWORDS = [
    "美妆测评", "护肤推荐", "化妆教程", "口红试色",
    "好物分享美妆", "平价彩妆", "眼影教程", "粉底测评",
    "敏感肌护肤", "成分党护肤", "美妆红黑榜", "空瓶记",
    "素人改造妆容", "防晒推荐", "面膜测评",
]

LATEST_RAW_OUTPUT = "搜索结果_最新原始.csv"
LATEST_FINAL_OUTPUT = "搜索结果_最新筛选版.csv"
CHECKPOINT_FILE = "搜索断点_raw.jsonl"


# ------------------------------------------------------------------
# Checkpoint: 断点续搜 (JSONL)
# ------------------------------------------------------------------

def load_checkpoint(path: Path) -> list[dict]:
    if not path.exists():
        return []
    results: list[dict] = []
    seen: set[str] = set()
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            uid = row.get("sec_uid") or ""
            if uid and uid in seen:
                continue
            if uid:
                seen.add(uid)
            results.append(row)
    return results


def append_checkpoint(path: Path, rows: list[dict]) -> None:
    """追加写入断点，不重写整个文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------
# 联系方式提取
# ------------------------------------------------------------------

def enrich_contacts(results: list[dict]) -> int:
    """给每个结果提取联系方式，返回有联系方式的数量。"""
    count = 0
    for r in results:
        sig = r.get("signature") or ""
        contacts = extract_contacts(sig, "signature")
        r["contacts"] = [
            {"type": c.contact_type, "value": c.contact_value, "confidence": c.confidence}
            for c in contacts
        ]
        if contacts:
            count += 1
    return count


# ------------------------------------------------------------------
# API 补全：拿完整简介 + IP属地 + 性别
# ------------------------------------------------------------------

PROFILE_JS = """async (sec_uid) => {
    try {
        const params = new URLSearchParams({
            sec_user_id: sec_uid,
            publish_video_strategy_type: "2",
            personal_center_strategy: "1",
            device_platform: "webapp",
            aid: "6383",
            channel: "channel_pc_web",
            version_code: "190600",
            version_name: "19.6.0",
            cookie_enabled: "true",
            browser_language: "zh-CN",
            browser_platform: "Win32",
            browser_online: "true",
            engine_name: "Blink",
            platform: "PC",
        });
        const resp = await fetch(
            "/aweme/v1/web/user/profile/other/?" + params.toString(),
            {credentials: "include"}
        );
        if (!resp.ok) return null;
        const data = await resp.json();
        const u = data.user || {};
        return {
            signature: u.signature || null,
            unique_id: u.unique_id || u.short_id || null,
            ip_location: u.ip_location || null,
            gender: u.gender || null,
            follower_count: u.follower_count || null,
        };
    } catch(e) {
        return null;
    }
}"""


def _apply_profile(r: dict, profile: dict, try_contacts: bool) -> tuple[bool, bool]:
    """把 API 返回的 profile 数据写入结果 r。
    返回 (rescued_contact, got_ip)。
    """
    import re as _re

    rescued = False
    got_ip = False

    if not profile:
        return rescued, got_ip

    # 完整简介 → 重新提取联系方式（仅对没联系方式的达人）
    if try_contacts:
        full_sig = profile.get("signature") or ""
        old_sig = r.get("signature") or ""
        if full_sig and len(full_sig) > len(old_sig):
            r["signature"] = full_sig
            contacts = extract_contacts(full_sig, "signature")
            if contacts:
                r["contacts"] = [
                    {"type": c.contact_type, "value": c.contact_value, "confidence": c.confidence}
                    for c in contacts
                ]
                rescued = True

    # IP属地
    ip_raw = profile.get("ip_location") or ""
    if ip_raw:
        r["ip_location"] = _re.sub(r"^IP属地[：:]?\s*", "", ip_raw).strip() or ip_raw
        got_ip = True

    # 性别
    gender_code = profile.get("gender")
    if gender_code is not None:
        r["gender"] = {0: "未知", 1: "男", 2: "女"}.get(gender_code, "未知")

    # 其他
    if profile.get("unique_id"):
        r["douyin_id"] = profile["unique_id"]
    if profile.get("follower_count"):
        r["follower_count"] = profile["follower_count"]

    return rescued, got_ip


async def enrich_via_api(results: list[dict], searcher: DouyinSearcher) -> dict:
    """只给有联系方式的达人拿 IP 属地 + 性别。

    返回 {"rescued": 0, "ip_filled": int}
    """
    page = searcher._page
    if not page:
        print("  ⚠️ 浏览器已关闭，跳过", flush=True)
        return {"rescued": 0, "ip_filled": 0}

    has_contact = [r for r in results if r.get("contacts")]
    if not has_contact:
        print("  ⚠️ 没有有联系方式的达人，跳过", flush=True)
        return {"rescued": 0, "ip_filled": 0}

    ip_filled = 0

    print(f"\n  📍 给 {len(has_contact)} 个有联系方式的达人拿 IP 属地...", flush=True)
    for i, r in enumerate(has_contact):
        sec_uid = r.get("sec_uid")
        if not sec_uid:
            continue
        try:
            profile = await page.evaluate(PROFILE_JS, sec_uid)
            _, got_ip = _apply_profile(r, profile, try_contacts=False)
            if got_ip:
                ip_filled += 1
        except Exception:
            pass
        if i < len(has_contact) - 1:
            await asyncio.sleep(random.uniform(1.0, 2.0))
        if (i + 1) % 20 == 0 or i == len(has_contact) - 1:
            print(f"    📍 进度 {i + 1}/{len(has_contact)}，拿到IP {ip_filled}", flush=True)

    print(f"\n  ✅ API补全完成：拿到 {ip_filled} 个IP属地", flush=True)
    return {"rescued": 0, "ip_filled": ip_filled}


# ------------------------------------------------------------------
# 构建飞书表格行
# ------------------------------------------------------------------

RAW_EXPORT_HEADER = [
    "昵称", "抖音号", "粉丝数", "简介", "搜索词",
    "email", "wechat", "qq", "phone", "xhs", "主页URL",
    "ip_location", "gender",
]


def _result_key(result: dict) -> tuple[str, str] | None:
    for field in ("sec_uid", "profile_url", "douyin_id"):
        value = result.get(field)
        if value:
            return field, str(value)
    return None


def dedupe_results(results: list[dict]) -> list[dict]:
    """Keep first-seen result by stable creator identifiers."""
    seen: set[tuple[str, str]] = set()
    deduped: list[dict] = []
    for result in results:
        key = _result_key(result)
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        deduped.append(result)
    return deduped


def merge_results(existing: list[dict], updates: list[dict]) -> list[dict]:
    merged = [dict(row) for row in existing]
    index = {_result_key(row): row for row in merged if _result_key(row)}

    for update in updates:
        key = _result_key(update)
        target = index.get(key) if key else None
        if target is None:
            new_row = dict(update)
            merged.append(new_row)
            if key:
                index[key] = new_row
            continue

        for field, value in update.items():
            if value not in (None, ""):
                target[field] = value

    return merged


def build_raw_rows_from_results(results: list[dict]) -> list[list]:
    rows: list[list] = []
    for result in results:
        contacts = result.get("contacts", [])

        def join_type(contact_type: str) -> str:
            return " / ".join(
                contact["value"] for contact in contacts
                if contact.get("type") == contact_type
            )

        rows.append([
            result.get("nickname") or "",
            result.get("douyin_id") or "",
            result.get("follower_count") or "",
            (result.get("signature") or "").replace("\n", " "),
            result.get("keyword") or "",
            join_type("email"),
            join_type("wechat"),
            join_type("qq"),
            join_type("phone"),
            join_type("xhs"),
            result.get("profile_url") or "",
            result.get("ip_location") or "",
            result.get("gender") or "",
        ])
    return rows


def export_rows_to_result_dicts(rows: list[list]) -> list[dict]:
    return [dict(zip(RAW_EXPORT_HEADER, row)) for row in rows]


def should_skip_profile_enrich(args) -> bool:
    return bool(getattr(args, "skip_profile_enrich", False))


def build_final_rows(
    results: list[dict],
    drop_corporate_store: bool = True,
    contact_only: bool = False,
) -> tuple[list[dict], dict]:
    """把搜索结果转为飞书表格行。返回 (rows, stats)。"""
    raw_dicts = export_rows_to_result_dicts(build_raw_rows_from_results(results))

    normalized = normalize_search_rows(raw_dicts)

    export_rows = []
    stats = {"dropped_corporate": 0, "dropped_no_contact": 0}
    crawl_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for raw_row, row in zip(raw_dicts, normalized):
        if drop_corporate_store and is_corporate_or_store_account(
            raw_nickname=str(raw_row.get("昵称") or ""),
            nickname=row["昵称"],
            bio=row["简介"],
        ):
            stats["dropped_corporate"] += 1
            continue

        contact_text = row["联系方式"].strip()
        if contact_only and not contact_text:
            stats["dropped_no_contact"] += 1
            continue

        export_rows.append({
            "昵称": row["昵称"],
            "抖音号": row["抖音号"],
            "获赞数": row["获赞数"],
            "粉丝数": row["粉丝数"],
            "IP属地": raw_row.get("ip_location") or "",
            "性别": raw_row.get("gender") or "",
            "直播判断": "",
            "简介": row["简介"],
            "类目": row["搜索词"],
            "联系方式": contact_text,
            "主页URL": row["主页URL"],
            "抓取时间": crawl_time,
        })

    return export_rows, stats


# ------------------------------------------------------------------
# CSV 导出
# ------------------------------------------------------------------

def write_raw_csv(path: Path, results: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(RAW_EXPORT_HEADER)
        w.writerows(build_raw_rows_from_results(results))


def write_final_csv(path: Path, rows: list[dict]) -> None:
    fields = ["昵称", "抖音号", "获赞数", "粉丝数", "IP属地", "性别",
              "直播判断", "简介", "类目", "联系方式", "主页URL", "抓取时间"]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------------
# 飞书同步（只调一次）
# ------------------------------------------------------------------

def sync_to_feishu(rows: list[dict]) -> None:
    if not settings.feishu_bitable_sync_enabled:
        return
    if not settings.feishu_app_id or not settings.feishu_app_secret:
        print("  ⚠️ 飞书同步跳过：缺少 FEISHU_APP_ID / FEISHU_APP_SECRET")
        return
    if not (settings.feishu_bitable_target_url or
            (settings.feishu_bitable_app_token and settings.feishu_bitable_table_id)):
        print("  ⚠️ 飞书同步跳过：缺少目标表格配置")
        return

    total = len(rows)
    print(f"\n☁️  正在同步 {total} 条到飞书多维表格...")
    try:
        client = FeishuBitableClient(
            app_id=settings.feishu_app_id,
            app_secret=settings.feishu_app_secret,
            target_url=settings.feishu_bitable_target_url,
            app_token=settings.feishu_bitable_app_token,
            table_id=settings.feishu_bitable_table_id,
            view_id=settings.feishu_bitable_view_id,
            timeout=120.0,  # 2分钟超时，避免大批量写入超时
        )
        # 小批量写入，每批 50 条，带进度和重试
        BATCH = 50
        written = 0
        for i in range(0, total, BATCH):
            chunk = rows[i : i + BATCH]
            for attempt in range(1, 4):  # 最多重试 3 次
                try:
                    client.sync_rows(chunk, replace=False)
                    written += len(chunk)
                    print(f"  📤 已写入 {written}/{total} 条", flush=True)
                    break
                except Exception as exc:
                    if attempt < 3:
                        wait = attempt * 5
                        print(f"  ⚠️ 第 {attempt} 次失败，{wait}秒后重试: {exc}", flush=True)
                        time.sleep(wait)
                    else:
                        print(f"  ❌ 批次 {i//BATCH+1} 写入失败（已重试3次）: {exc}", flush=True)
        print(f"  ✅ 飞书同步完成，成功写入 {written}/{total} 条")
    except Exception as exc:
        print(f"  ❌ 飞书同步失败：{exc}")


# ------------------------------------------------------------------
# 主流程
# ------------------------------------------------------------------

async def async_main(args, keywords):
    checkpoint_path = BASE_DIR / CHECKPOINT_FILE
    if args.fresh and checkpoint_path.exists():
        checkpoint_path.unlink()
        print("🧽 已清空断点文件\n")

    existing_results = load_checkpoint(checkpoint_path)
    existing_uids = {r.get("sec_uid") for r in existing_results if r.get("sec_uid")}
    if existing_results:
        print(f"📌 从断点恢复 {len(existing_results)} 个达人\n")

    # ══════════════════════════════════════════════════════════
    # Step 1: 搜索
    # ══════════════════════════════════════════════════════════
    print("─" * 60)
    print("📡 Step 1/4: 搜索达人")
    print("─" * 60)

    searcher = DouyinSearcher(search_type=args.search_type, fan_filter=args.fan_filter)
    start = time.time()

    def on_keyword_done(keyword, all_results, new_results, stage="search"):
        if stage != "search":
            return
        truly_new = [r for r in new_results if r.get("sec_uid") not in existing_uids]
        if truly_new:
            append_checkpoint(checkpoint_path, truly_new)
            for r in truly_new:
                uid = r.get("sec_uid")
                if uid:
                    existing_uids.add(uid)
            print(f"  💾 断点已保存（本词新增 {len(truly_new)}，累计 {len(existing_uids)}）")

    search_results = []
    interrupted = False
    try:
        search_results = await searcher.search(
            keywords,
            pages_per_keyword=args.pages_per_keyword,
            on_keyword_done=on_keyword_done,
            enable_profile_api_enrich=False,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        interrupted = True
        print("\n\n  ⚠️ 搜索被中断（Ctrl+C），用已有数据继续处理...", flush=True)

    search_time = time.time() - start

    # 合并 + 去重
    all_results = dedupe_results(merge_results(existing_results, search_results))

    status = "被中断" if interrupted else "完成"
    print(f"\n{'⚠️' if interrupted else '✅'} 搜索{status}: {len(all_results)} 个达人，耗时 {search_time / 60:.1f} 分钟")

    # ══════════════════════════════════════════════════════════
    # Step 2: 第一轮提取联系方式（从搜索卡片截断简介）
    # ══════════════════════════════════════════════════════════
    print()
    print("─" * 60)
    print("📧 Step 2/4: 提取联系方式（搜索卡片简介）")
    print("─" * 60)

    if args.min_fans or args.max_fans:
        before = len(all_results)
        all_results, _ = apply_follower_filter(
            all_results, min_fans=args.min_fans, max_fans=args.max_fans,
        )
        print(f"  粉丝过滤: {before} → {len(all_results)}")

    contact_count = enrich_contacts(all_results)
    total = len(all_results)
    pct = contact_count / max(total, 1) * 100
    print(f"  从卡片简介提取: {contact_count}/{total} 有联系方式 ({pct:.1f}%)")

    # ══════════════════════════════════════════════════════════
    # Step 3: API 补全（有联系方式的拿IP → 没联系方式的补救）
    # ══════════════════════════════════════════════════════════
    print()
    print("─" * 60)
    print("🔍 Step 3/4: API 补全（有联系方式的达人拿IP属地）")
    print("─" * 60)

    rescued = 0
    ip_filled = 0
    if not interrupted:
        enrich_searcher = DouyinSearcher(search_type=args.search_type)
        try:
            await enrich_searcher._open_search_session()
            enrich_stats = await enrich_via_api(all_results, enrich_searcher)
            rescued = enrich_stats["rescued"]
            ip_filled = enrich_stats["ip_filled"]
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\n  ⚠️ API补全被中断，用已有数据继续...", flush=True)
        except Exception as exc:
            print(f"\n  ⚠️ API补全出错，跳过: {exc}", flush=True)
        finally:
            try:
                await enrich_searcher._close_search_session()
            except Exception:
                pass

        pct = contact_count / max(total, 1) * 100
        print(f"\n  📊 最终: 联系方式 {contact_count}/{total} ({pct:.1f}%), IP属地 {ip_filled} 个")
    else:
        print("  ⏭️ 搜索被中断，跳过API补全")

    # ══════════════════════════════════════════════════════════
    # Step 4: 输出 + 飞书同步
    # ══════════════════════════════════════════════════════════
    print()
    print("─" * 60)
    print("📤 Step 4/4: 输出 + 飞书同步")
    print("─" * 60)

    # 原始 CSV
    raw_csv_path = BASE_DIR / args.output
    write_raw_csv(raw_csv_path, all_results)
    print(f"  原始 CSV → {raw_csv_path}")

    # 构建飞书行
    final_rows, build_stats = build_final_rows(
        all_results,
        drop_corporate_store=True,
        contact_only=args.contact_only,
    )
    print(f"  筛掉公司/店铺号: {build_stats['dropped_corporate']} 条")
    if args.contact_only:
        print(f"  筛掉无联系方式: {build_stats['dropped_no_contact']} 条")
    print(f"  最终入表: {len(final_rows)} 条")

    # 最终 CSV
    final_csv_path = BASE_DIR / LATEST_FINAL_OUTPUT
    write_final_csv(final_csv_path, final_rows)
    print(f"  最终 CSV → {final_csv_path}")

    # JSON
    json_path = BASE_DIR / "search_results_full.json"
    json_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")

    # 飞书
    if final_rows:
        sync_to_feishu(final_rows)
    else:
        print("  ⚠️ 没有数据需要同步")

    # ── 总结 ──
    elapsed = time.time() - start
    print()
    print("=" * 60)
    print(f"🏁 全部完成，总耗时 {elapsed / 60:.1f} 分钟")
    print(f"   搜索达人: {total} 个")
    print(f"   有联系方式: {contact_count} 个")
    if ip_filled:
        print(f"   IP属地: {ip_filled} 个")
    print(f"   总有联系方式: {contact_count} 个 ({pct:.1f}%)")
    print(f"   入飞书: {len(final_rows)} 条")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="抖音美妆达人搜索（轻量模式）")
    parser.add_argument("--keywords", default=None, help="搜索关键词，逗号分隔")
    parser.add_argument("--pages-per-keyword", type=int, default=3, help="每个关键词翻页数")
    parser.add_argument("--search-type", default="user", choices=["user", "video"])
    parser.add_argument("--fan-filter", default=None, help="抖音页面粉丝筛选，如: 1万-5万")
    parser.add_argument("--min-fans", type=int, default=None, help="最低粉丝数（本地过滤）")
    parser.add_argument("--max-fans", type=int, default=None, help="最高粉丝数（本地过滤）")
    parser.add_argument("--contact-only", action="store_true", help="只保留有联系方式的达人")
    parser.add_argument("--fresh", action="store_true", help="清空断点，从零开始")
    parser.add_argument("-o", "--output", default=LATEST_RAW_OUTPUT, help="原始 CSV 文件名")
    args = parser.parse_args()

    if args.keywords:
        keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    else:
        keywords = DEFAULT_KEYWORDS

    print("=" * 60)
    print("🚀 抖音美妆达人搜索")
    print("=" * 60)
    print(f"  关键词: {len(keywords)} 个")
    print(f"  每词页数: {args.pages_per_keyword}")
    if args.fan_filter:
        print(f"  页面粉丝筛选: {args.fan_filter}")
    if args.min_fans or args.max_fans:
        lo = f"{args.min_fans // 10000}万" if args.min_fans else "0"
        hi = f"{args.max_fans // 10000}万" if args.max_fans else "不限"
        print(f"  本地粉丝过滤: {lo} ~ {hi}")
    if args.contact_only:
        print(f"  🎯 只保留有联系方式的达人")
    print()

    try:
        asyncio.run(async_main(args, keywords))
    except KeyboardInterrupt:
        print("\n\n⚠️ 程序被中断。已搜索的数据保存在断点文件中，下次运行会自动恢复。", flush=True)


if __name__ == "__main__":
    main()
