"""快速测试搜索功能：只搜索不抓取，验证能找到多少美妆达人。"""
import asyncio
import io
import json
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent))

from app.services.douyin_searcher import DouyinSearcher


async def main():
    keywords = [
        "美妆测评", "护肤推荐", "化妆教程", "口红试色",
        "好物分享美妆", "平价彩妆", "眼影教程", "粉底测评",
        "敏感肌护肤", "成分党护肤", "美妆红黑榜", "空瓶记",
        "素人改造妆容", "防晒推荐", "面膜测评",
    ]

    print(f"🔍 测试搜索：{len(keywords)} 个关键词，每词 3 页")
    print(f"   关键词: {', '.join(keywords)}")
    print(f"   粉丝筛选: 1万-5万")
    print()

    searcher = DouyinSearcher(search_type="user", fan_filter="1万-5万")
    start = time.time()
    results = await searcher.search(keywords, pages_per_keyword=3)
    elapsed = time.time() - start

    print()
    print("=" * 60)
    print(f"✅ 搜索完成！耗时 {elapsed / 60:.1f} 分钟")
    print(f"   去重后达人数: {len(results)}")
    print(f"   关键词分布:")

    by_keyword: dict[str, int] = {}
    for r in results:
        kw = r.get("keyword", "unknown")
        by_keyword[kw] = by_keyword.get(kw, 0) + 1
    for kw, count in sorted(by_keyword.items(), key=lambda x: -x[1]):
        print(f"     {kw}: {count}")

    # Show some samples
    print()
    print("📋 前 10 个达人示例:")
    for i, r in enumerate(results[:10], 1):
        print(f"   {i}. {r.get('nickname', '?')} | {r.get('keyword')} | {r.get('profile_url', '')[:60]}")

    # Save to file
    out = Path("search_test_results.json")
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n💾 完整结果已保存到 {out}")


if __name__ == "__main__":
    asyncio.run(main())
