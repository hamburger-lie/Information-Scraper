from __future__ import annotations

import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def main() -> int:
    print()
    print("抖音达人搜索启动器")
    print()
    print("请输入关键词，多个关键词用中文逗号或英文逗号分隔。")
    print("示例：国货护肤,香水分享,油痘肌护肤,干敏皮护肤")
    print()

    keywords = input("关键词: ").strip()
    if not keywords:
        print()
        print("没有输入关键词，已取消。")
        return 1

    cmd = [
        sys.executable,
        str(BASE_DIR / "run_search_only.py"),
        "--keywords",
        keywords,
        "--pages-per-keyword",
        "2",
        "--min-fans",
        "10000",
        "--max-fans",
        "800000",
    ]

    print()
    print(f"开始搜索：{keywords}")
    print("默认参数：每个关键词 2 页，粉丝 1万-80万，自动筛选并同步飞书。")
    print()

    return subprocess.call(cmd, cwd=BASE_DIR)


if __name__ == "__main__":
    raise SystemExit(main())
