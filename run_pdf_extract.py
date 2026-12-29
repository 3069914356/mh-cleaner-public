from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.pdf_extractor import (
    extract_pdf_records,
    write_pdf_report,
    write_pending_ocr,
)
from mh_cleaner.scanner import DEFAULT_SCAN_ROOT, FileRecord


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="提取 PDF 页面文字并判断文字层类型")
    parser.add_argument("--root", type=Path, default=DEFAULT_SCAN_ROOT, help="扫描根目录")
    parser.add_argument("--index", type=Path, default=None, help="基础索引 CSV 路径")
    parser.add_argument("--output-dir", type=Path, default=None, help="文字输出目录")
    parser.add_argument("--report", type=Path, default=None, help="PDF 提取报告 CSV 路径")
    parser.add_argument("--pending-ocr", type=Path, default=None, help="待 OCR 清单 CSV 路径")
    parser.add_argument(
        "--relative-path",
        action="append",
        default=[],
        help="只提取指定 PDF 相对路径；可重复使用。未指定时提取全部 PDF。",
    )
    return parser


def load_pdf_records(index_path: Path, selected_paths: set[str]) -> list[FileRecord]:
    if not index_path.exists():
        raise ValueError(f"基础索引不存在，请先运行扫描：{index_path}")

    records: list[FileRecord] = []
    with index_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            relative_path = row["relative_path"]
            if row["category"] != "PDF" or row["extension"].casefold() != ".pdf":
                continue
            if selected_paths and relative_path not in selected_paths:
                continue
            records.append(
                FileRecord(
                    file_id=row["file_id"],
                    relative_path=relative_path,
                    file_name=row["file_name"],
                    extension=row["extension"],
                    category=row["category"],
                    size_bytes=int(row["size_bytes"]) if row["size_bytes"] else None,
                    modified_time=row["modified_time"],
                    status=row["status"],
                )
            )

    if selected_paths:
        found = {record.relative_path for record in records}
        missing = sorted(selected_paths - found)
        if missing:
            raise ValueError("以下路径不在 PDF 索引中：" + "；".join(missing))
    return records


def main() -> int:
    args = build_parser().parse_args()
    root = args.root.resolve()
    index_path = args.index.resolve() if args.index else root / "清洗结果" / "source_index.csv"
    output_dir = args.output_dir.resolve() if args.output_dir else root / "清洗结果" / "text"
    report_path = args.report.resolve() if args.report else root / "清洗结果" / "pdf_extraction_report.csv"
    pending_path = args.pending_ocr.resolve() if args.pending_ocr else root / "清洗结果" / "pending_ocr.csv"
    selected_paths = {path.replace("\\", "/") for path in args.relative_path}

    try:
        records = load_pdf_records(index_path, selected_paths)
        results = extract_pdf_records(root, records, output_dir)
        write_pdf_report(results, report_path)
        write_pending_ocr(results, pending_path)
    except (OSError, ValueError) as exc:
        print(f"PDF 提取失败：{exc}", file=sys.stderr)
        return 1

    statuses = Counter(result.status for result in results)
    classes = Counter(result.pdf_class for result in results if result.pdf_class)
    print(f"提取文件数：{len(results)}")
    print("状态统计：" + "，".join(f"{name}={count}" for name, count in sorted(statuses.items())))
    print("PDF分类：" + "，".join(f"{name}={count}" for name, count in sorted(classes.items())))
    print(f"总页数：{sum(result.page_count for result in results)}")
    print(f"有文字页数：{sum(result.text_page_count for result in results)}")
    print(f"无文字页数：{sum(result.no_text_page_count for result in results)}")
    print(f"忽略图片对象数：{sum(result.ignored_image_objects for result in results)}")
    print(f"文字输出：{output_dir}")
    print(f"提取报告：{report_path}")
    print(f"待OCR清单：{pending_path}")
    return 0 if not any(result.status == "FAILED" for result in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
