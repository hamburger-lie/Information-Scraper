import argparse
import csv
import io
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.services.search_result_classifier import DeepSeekBatchClassifier, build_classified_rows

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="用 DeepSeek 对抖音搜索结果做类目分类")
    parser.add_argument("--input", default="搜索结果_500达人_新词.csv", help="输入 CSV")
    parser.add_argument("--output", default="搜索结果_500达人_新词_DeepSeek分类.csv", help="输出 CSV")
    parser.add_argument("--model", default="deepseek-chat", help="DeepSeek model name")
    parser.add_argument("--batch-size", type=int, default=20, help="每批分类条数")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    rows = list(csv.DictReader(input_path.open(encoding="utf-8-sig")))

    classifier = DeepSeekBatchClassifier(model=args.model)
    classified = build_classified_rows(rows, classify_batch=classifier.classify, batch_size=args.batch_size)

    fields = ["昵称", "抖音号", "粉丝数", "简介", "类目", "联系方式", "主页URL"]
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(classified)

    print(f"输入 {len(rows)} 条，已完成 DeepSeek 分类")
    print(f"输出文件: {output_path}")


if __name__ == "__main__":
    main()
