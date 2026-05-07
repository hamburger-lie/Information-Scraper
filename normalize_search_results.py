import argparse
import csv
import io
import sys
from pathlib import Path

from app.services.account_filter import is_corporate_or_store_account
from app.services.douyin_card_normalizer import normalize_search_rows


def _ensure_utf8_stdio() -> None:
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def build_structured_rows(rows: list[dict], drop_corporate_store: bool = False) -> tuple[list[dict], int]:
    normalized = normalize_search_rows(rows)
    export_rows = []
    dropped = 0
    for raw_row, row in zip(rows, normalized):
        if drop_corporate_store and is_corporate_or_store_account(
            raw_nickname=str(raw_row.get("昵称") or ""),
            nickname=row["昵称"],
            bio=row["简介"],
        ):
            dropped += 1
            continue
        export_rows.append(
            {
                "昵称": row["昵称"],
                "抖音号": row["抖音号"],
                "获赞数": row["获赞数"],
                "粉丝数": row["粉丝数"],
                "简介": row["简介"],
                "类目": row["搜索词"],
                "联系方式": row["联系方式"],
                "主页URL": row["主页URL"],
                "ip_location": raw_row.get("ip_location") or "",
                "gender": raw_row.get("gender") or "",
            }
        )
    return export_rows, dropped


def write_structured_csv(output_path: Path, rows: list[dict]) -> None:
    fields = ["昵称", "抖音号", "获赞数", "粉丝数", "简介", "类目", "联系方式", "主页URL"]
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="拆分抖音搜索卡片里的混合字段，导出固定结构 CSV")
    parser.add_argument("--input", default="搜索结果_500达人_新词.csv", help="输入 CSV")
    parser.add_argument("--output", default="搜索结果_500达人_新词_结构化.csv", help="输出 CSV")
    parser.add_argument("--drop-corporate-store", action="store_true", help="筛掉公司号、店铺认证号、官方授权号")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    rows = list(csv.DictReader(input_path.open(encoding="utf-8-sig")))
    export_rows, dropped = build_structured_rows(rows, drop_corporate_store=args.drop_corporate_store)
    write_structured_csv(output_path, export_rows)

    print(f"输入 {len(rows)} 条，已完成结构化拆分")
    if args.drop_corporate_store:
        print(f"筛掉公司/店铺认证号 {dropped} 条，保留 {len(export_rows)} 条")
    print(f"输出文件: {output_path}")


if __name__ == "__main__":
    main()
