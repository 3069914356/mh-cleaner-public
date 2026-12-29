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

from mh_cleaner.excel_extractor import extract_excel_records, write_excel_report
from mh_cleaner.scanner import DEFAULT_SCAN_ROOT, FileRecord


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="提取 XLSX/XLS 工作表和单元格文字")
    parser.add_argument("--root", type=Path, default=DEFAULT_SCAN_ROOT, help="扫描根目录")
    parser.add_argument("--index", type=Path, default=None, help="基础索引 CSV 路径")
    parser.add_argument("--output-dir", type=Path, default=None, help="文字输出目录")
    parser.add_argument("--report", type=Path, default=None, help="Excel 提取报告 CSV 路径")
    parser.add_argument(
        "--relative-path",
        action="append",
        default=[],
        help="只提取指定 XLSX/XLS 相对路径；可重复使用。未指定时提取全部 Excel。",
    )
    return parser


def load_excel_records(index_path: Path, selected_paths: set[str]) -> list[FileRecord]:
    if not index_path.exists():
        raise ValueError(f"基础索引不存在，请先运行扫描：{index_path}")

    records: list[FileRecord] = []
    with index_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            relative_path = row["relative_path"]
            if row["category"] != "EXCEL" or row["extension"].casefold() not in {".xlsx", ".xls"}:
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
            raise ValueError("以下路径不在 XLSX/XLS 索引中：" + "；".join(missing))
    return records


def main() -> int:
    args = build_parser().parse_args()
    root = args.root.resolve()
    index_path = args.index.resolve() if args.index else root / "清洗结果" / "source_index.csv"
    output_dir = args.output_dir.resolve() if args.output_dir else root / "清洗结果" / "text"
    report_path = args.report.resolve() if args.report else root / "清洗结果" / "excel_extraction_report.csv"
    selected_paths = {path.replace("\\", "/") for path in args.relative_path}

    try:
        records = load_excel_records(index_path, selected_paths)
        results = extract_excel_records(root, records, output_dir)
        write_excel_report(results, report_path)
    except (OSError, ValueError) as exc:
        print(f"Excel 提取失败：{exc}", file=sys.stderr)
        return 1

    statuses = Counter(result.status for result in results)
    extensions = Counter(result.source_extension.casefold() for result in results)
    print(f"提取文件数：{len(results)}")
    print("状态统计：" + "，".join(f"{name}={count}" for name, count in sorted(statuses.items())))
    print("文件类型：" + "，".join(f"{name}={count}" for name, count in sorted(extensions.items())))
    print(f"工作表数：{sum(result.sheet_count for result in results)}")
    print(f"有效单元格数：{sum(result.cell_count for result in results)}")
    print(f"公式单元格数：{sum(result.formula_cell_count for result in results)}")
    print(f"忽略图片对象数：{sum(result.ignored_image_objects for result in results)}")
    print(f"忽略图表对象数：{sum(result.ignored_chart_objects for result in results)}")
    print(f"忽略形状对象数：{sum(result.ignored_shape_objects for result in results)}")
    print(f"忽略嵌入对象数：{sum(result.ignored_embedded_objects for result in results)}")
    print(f"文字输出：{output_dir}")
    print(f"提取报告：{report_path}")
    return 0 if not any(result.status == "FAILED" for result in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
