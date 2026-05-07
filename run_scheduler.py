"""定时调度器：每 3 小时跑一次，从关键词库轮询 5 个 × 10 页 → 追加写入飞书。

用法：
    python run_scheduler.py                 # 启动后立即跑一次，然后每 3 小时一轮
    python run_scheduler.py --skip-first    # 不立即跑，等到第一个 3 小时间隔
    python run_scheduler.py --interval 6    # 自定义间隔小时数
    python run_scheduler.py --reset-cursor  # 重置关键词游标到 0

状态文件：scheduler_state.json（记录关键词游标，进程重启后从上次断点继续）

退出：Ctrl+C
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

# UTF-8 + 无缓冲，跟 run_search_only 保持一致
os.environ["PYTHONUNBUFFERED"] = "1"
if sys.platform == "win32":
    os.system("")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True)
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True)

BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))
os.chdir(str(BASE_DIR))

from keyword_library import KEYWORDS

STATE_FILE = BASE_DIR / "scheduler_state.json"
LOG_DIR = BASE_DIR / "scheduler_logs"

DEFAULT_INTERVAL_HOURS = 3
KEYWORDS_PER_RUN = 5
PAGES_PER_KEYWORD = 10


# ─────────────────────────────────────────────────────────────
# 状态文件：记录关键词游标
# ─────────────────────────────────────────────────────────────

def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"next_index": 0, "runs": 0}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"next_index": 0, "runs": 0}


def save_state(next_index: int, last_keywords: list[str], runs: int) -> None:
    STATE_FILE.write_text(
        json.dumps({
            "next_index": next_index,
            "runs": runs,
            "last_run_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_keywords": last_keywords,
            "total_keywords": len(KEYWORDS),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def pick_next_batch(cursor: int, batch_size: int) -> tuple[list[str], int]:
    total = len(KEYWORDS)
    batch = [KEYWORDS[(cursor + i) % total] for i in range(batch_size)]
    next_cursor = (cursor + batch_size) % total
    return batch, next_cursor


# ─────────────────────────────────────────────────────────────
# 单轮执行
# ─────────────────────────────────────────────────────────────

def run_once(state: dict) -> dict:
    cursor = state.get("next_index", 0)
    runs = state.get("runs", 0)
    batch, next_cursor = pick_next_batch(cursor, KEYWORDS_PER_RUN)

    print()
    print("═" * 60)
    print(f"⏰ 第 {runs + 1} 轮  ·  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📋 关键词 (库内 index {cursor} → {(cursor + KEYWORDS_PER_RUN - 1) % len(KEYWORDS)}):")
    for i, kw in enumerate(batch, 1):
        print(f"     {i}. {kw}")
    print(f"📄 每词 {PAGES_PER_KEYWORD} 页  ·  仅入库有联系方式的达人")
    print("═" * 60)
    print()

    # 子进程跑 run_search_only.py（每轮干净启动浏览器）
    cmd = [
        sys.executable,
        str(BASE_DIR / "run_search_only.py"),
        "--keywords", ",".join(batch),
        "--pages-per-keyword", str(PAGES_PER_KEYWORD),
        "--contact-only",
        "--fresh",  # 每轮清搜索断点（飞书 append 模式靠主页URL去重，不会重复写）
    ]

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

    start = time.time()
    try:
        # tee 输出：实时打到终端 + 写到日志文件
        with log_path.open("w", encoding="utf-8") as log_f:
            log_f.write(f"# 关键词: {batch}\n")
            log_f.write(f"# 启动时间: {datetime.now().isoformat()}\n\n")
            log_f.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                log_f.write(line)
            ret = proc.wait()
        elapsed = (time.time() - start) / 60
        if ret == 0:
            print(f"\n✅ 第 {runs + 1} 轮完成（{elapsed:.1f} 分钟）  ·  日志: {log_path.name}")
        else:
            print(f"\n⚠️ 第 {runs + 1} 轮退出码 {ret}（{elapsed:.1f} 分钟）  ·  日志: {log_path.name}")
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        print(f"\n❌ 子进程异常: {exc}")

    # 无论成功/失败都推进游标，避免被一个坏关键词卡死
    runs += 1
    save_state(next_cursor, batch, runs)
    return {"next_index": next_cursor, "runs": runs}


# ─────────────────────────────────────────────────────────────
# 等待：可被 Ctrl+C 立即打断
# ─────────────────────────────────────────────────────────────

def sleep_until(target_ts: float) -> None:
    """睡到 target_ts，每 30 秒打印一次心跳，可被 Ctrl+C 打断。"""
    last_heartbeat = 0
    while True:
        remaining = target_ts - time.time()
        if remaining <= 0:
            return
        # 每 10 分钟打一次心跳
        if time.time() - last_heartbeat > 600:
            mins = remaining / 60
            if mins > 60:
                print(f"  💤 还需等待 {mins / 60:.1f} 小时...", flush=True)
            else:
                print(f"  💤 还需等待 {mins:.0f} 分钟...", flush=True)
            last_heartbeat = time.time()
        time.sleep(min(30, max(1, remaining)))


# ─────────────────────────────────────────────────────────────
# 主循环
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="抖音美妆达人 - 定时调度器")
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL_HOURS,
                        help=f"间隔小时数（默认 {DEFAULT_INTERVAL_HOURS}）")
    parser.add_argument("--skip-first", action="store_true",
                        help="启动时不立即跑，等第一个间隔后再跑")
    parser.add_argument("--reset-cursor", action="store_true",
                        help="重置关键词游标为 0 后再启动")
    parser.add_argument("--once", action="store_true",
                        help="只跑一轮就退出（用于 Windows 任务计划程序）")
    args = parser.parse_args()

    if args.reset_cursor and STATE_FILE.exists():
        STATE_FILE.unlink()
        print("🧽 已重置关键词游标\n")

    state = load_state()
    cursor = state.get("next_index", 0)
    total = len(KEYWORDS)
    rounds_per_cycle = (total + KEYWORDS_PER_RUN - 1) // KEYWORDS_PER_RUN
    cycle_hours = rounds_per_cycle * args.interval

    print("=" * 60)
    print("🔄 抖音美妆达人 - 定时调度器")
    print("=" * 60)
    print(f"  关键词库:  {total} 个")
    print(f"  每轮:      {KEYWORDS_PER_RUN} 关键词 × {PAGES_PER_KEYWORD} 页")
    print(f"  间隔:      {args.interval} 小时")
    print(f"  轮一遍库:  {rounds_per_cycle} 轮 / {cycle_hours:.0f} 小时（{cycle_hours / 24:.1f} 天）")
    print(f"  当前游标:  {cursor} / {total}")
    print(f"  已跑轮数:  {state.get('runs', 0)}")
    print(f"  飞书写入:  追加模式（按主页URL去重，不会重复）")
    if args.once:
        print(f"  模式:      单次运行（--once）")
    print("=" * 60)

    if args.once:
        try:
            run_once(state)
        except KeyboardInterrupt:
            print("\n\n⚠️ 被中断，退出")
        return

    interval_secs = args.interval * 3600

    if args.skip_first:
        next_run = time.time() + interval_secs
        print(f"\n⏭️ --skip-first 已设置，首次运行于 {datetime.fromtimestamp(next_run).strftime('%H:%M:%S')}")
        try:
            sleep_until(next_run)
        except KeyboardInterrupt:
            print("\n\n⚠️ 调度器被中断，退出")
            return

    while True:
        try:
            state = run_once(state)
        except KeyboardInterrupt:
            print("\n\n⚠️ 调度器被中断（任务执行中），退出")
            return
        except Exception as exc:
            print(f"\n❌ run_once 异常: {exc}")

        next_run = time.time() + interval_secs
        next_dt = datetime.fromtimestamp(next_run).strftime("%Y-%m-%d %H:%M:%S")
        print(f"\n💤 下次运行: {next_dt}（{args.interval} 小时后） · 按 Ctrl+C 退出调度器")

        try:
            sleep_until(next_run)
        except KeyboardInterrupt:
            print("\n\n⚠️ 调度器被中断（等待中），退出")
            return


if __name__ == "__main__":
    main()
