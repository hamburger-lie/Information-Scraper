import argparse
import csv
from pathlib import Path

from app.services.search_result_processor import process_search_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="清洗抖音搜索结果 CSV，输出更适合筛人的结果表")
    parser.add_argument("--input", default="搜索结果_483达人.csv", help="输入 CSV 文件")
    parser.add_argument("--output", default="搜索结果_483达人_清洗版.csv", help="输出 CSV 文件")
    parser.add_argument("--min-fans", type=int, default=10_000, help="最低粉丝数")
    parser.add_argument("--max-fans", type=int, default=800_000, help="最高粉丝数")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    rows = list(csv.DictReader(input_path.open(encoding="utf-8-sig")))
    processed = process_search_rows(rows, min_fans=args.min_fans, max_fans=args.max_fans)

    fields = [
        "昵称",
        "粉丝数",
        "搜索词",
        "命中搜索词",
        "is_candidate",
        "drop_reason",
        "relevance_score",
        "is_beauty_relevant",
        "is_store_account",
        "email",
        "wechat",
        "qq",
        "phone",
        "简介",
        "主页URL",
    ]
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(processed)

    kept = sum(1 for row in processed if row["is_candidate"] == "是")
    print(f"输入 {len(rows)} 条，去重清洗后 {len(processed)} 条，候选达人 {kept} 条")
    print(f"输出文件: {output_path}")


if __name__ == "__main__":
    main()
