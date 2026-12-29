from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.scanner import DEFAULT_SCAN_ROOT, scan_files, write_index_csv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="扫描资料目录并生成基础文件索引")
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_SCAN_ROOT,
        help=f"扫描根目录，默认：{DEFAULT_SCAN_ROOT}",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="索引 CSV 路径，默认：<扫描根目录>\\清洗结果\\source_index.csv",
    )
    parser.add_argument(
        "--open-output",
        action="store_true",
        help="扫描成功后打开索引所在文件夹",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = args.root.resolve()
    output = args.output.resolve() if args.output else root / "清洗结果" / "source_index.csv"

    try:
        records = scan_files(root)
        write_index_csv(records, output)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"扫描失败：{exc}", file=sys.stderr)
        return 1

    categories = Counter(record.category for record in records)
    statuses = Counter(record.status for record in records)

    print(f"扫描目录：{root}")
    print(f"索引文件：{output}")
    print(f"文件总数：{len(records)}")
    print("分类统计：" + "，".join(f"{name}={count}" for name, count in sorted(categories.items())))
    print("状态统计：" + "，".join(f"{name}={count}" for name, count in sorted(statuses.items())))
    if args.open_output:
        os.startfile(output.parent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
