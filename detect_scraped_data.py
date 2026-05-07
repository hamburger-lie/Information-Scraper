import argparse
import csv
import io
import sys
from pathlib import Path

from app.services.account_filter import is_corporate_or_store_account


def _ensure_utf8_stdio() -> None:
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


def build_row_key(row: dict) -> str:
    for key in ("主页URL", "抖音号", "昵称"):
        value = str(row.get(key) or "").strip()
        if value:
            return f"{key}:{value}"
    return ""


def analyze_rows(rows: list[dict]) -> dict:
    total_rows = len(rows)
    seen_keys: set[str] = set()
    duplicate_rows = 0
    rows_with_contact = 0
    missing_bio = 0
    missing_douyin_id = 0
    missing_profile_url = 0
    missing_fans = 0
    suspected_store_or_corporate = 0
    suspicious_nickname_suffix = 0

    for row in rows:
        key = build_row_key(row)
        if key and key in seen_keys:
            duplicate_rows += 1
        elif key:
            seen_keys.add(key)

        if str(row.get("联系方式") or "").strip():
            rows_with_contact += 1
        if not str(row.get("简介") or "").strip():
            missing_bio += 1
        if not str(row.get("抖音号") or "").strip():
            missing_douyin_id += 1
        if not str(row.get("主页URL") or "").strip():
            missing_profile_url += 1
        if not str(row.get("粉丝数") or "").strip():
            missing_fans += 1
        if is_corporate_or_store_account(
            raw_nickname=str(row.get("昵称") or ""),
            nickname=str(row.get("昵称") or ""),
            bio=str(row.get("简介") or ""),
        ):
            suspected_store_or_corporate += 1
        if "发过相关视频" in str(row.get("昵称") or ""):
            suspicious_nickname_suffix += 1

    return {
        "total_rows": total_rows,
        "duplicate_rows": duplicate_rows,
        "rows_with_contact": rows_with_contact,
        "missing_bio": missing_bio,
        "missing_douyin_id": missing_douyin_id,
        "missing_profile_url": missing_profile_url,
        "missing_fans": missing_fans,
        "suspected_store_or_corporate": suspected_store_or_corporate,
        "suspicious_nickname_suffix": suspicious_nickname_suffix,
    }


def collect_problem_rows(rows: list[dict]) -> list[dict]:
    problems: list[dict] = []
    seen_keys: set[str] = set()

    for row in rows:
        reasons: list[str] = []
        key = build_row_key(row)
        if key and key in seen_keys:
            reasons.append("重复")
        elif key:
            seen_keys.add(key)

        nickname = str(row.get("昵称") or "")
        bio = str(row.get("简介") or "")
        if not bio.strip():
            reasons.append("简介为空")
        if not str(row.get("抖音号") or "").strip():
            reasons.append("抖音号为空")
        if not str(row.get("主页URL") or "").strip():
            reasons.append("主页URL为空")
        if "发过相关视频" in nickname:
            reasons.append("昵称含发过相关视频")
        if is_corporate_or_store_account(raw_nickname=nickname, nickname=nickname, bio=bio):
            reasons.append("疑似店铺/公司号")

        if reasons:
            problems.append({**row, "问题": "；".join(reasons)})
    return problems


def write_problem_rows(output_path: Path, rows: list[dict]) -> None:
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
    parser = argparse.ArgumentParser(description="检测抖音达人抓取结果质量")
    parser.add_argument("--input", default="搜索结果_最新筛选版.csv", help="输入 CSV")
    parser.add_argument("--problems-output", default="搜索结果_问题记录.csv", help="疑似问题行输出 CSV")
    args = parser.parse_args()

    input_path = Path(args.input)
    rows = list(csv.DictReader(input_path.open(encoding="utf-8-sig")))
    report = analyze_rows(rows)
    problem_rows = collect_problem_rows(rows)
    write_problem_rows(Path(args.problems_output), problem_rows)

    print(f"总行数: {report['total_rows']}")
    print(f"重复行: {report['duplicate_rows']}")
    print(f"有联系方式: {report['rows_with_contact']}")
    print(f"简介为空: {report['missing_bio']}")
    print(f"抖音号为空: {report['missing_douyin_id']}")
    print(f"主页URL为空: {report['missing_profile_url']}")
    print(f"粉丝数为空: {report['missing_fans']}")
    print(f"疑似店铺/公司号: {report['suspected_store_or_corporate']}")
    print(f"昵称含发过相关视频: {report['suspicious_nickname_suffix']}")
    print(f"问题行已输出: {args.problems_output}")


if __name__ == "__main__":
    main()
