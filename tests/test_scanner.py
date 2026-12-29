from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.scanner import generate_file_id, scan_files, write_index_csv


class ScannerTests(unittest.TestCase):
    def test_scan_excludes_program_output_and_office_lock_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            (root / "资料" / "子目录").mkdir(parents=True)
            (root / "梦幻西游资料清洗器").mkdir()
            (root / "清洗结果").mkdir()

            (root / "资料" / "说明.txt").write_text("测试文本", encoding="utf-8")
            (root / "资料" / "子目录" / "价格表.xlsx").write_bytes(b"test-xlsx")
            (root / "角色图片.PNG").write_bytes(b"test-image")
            (root / "暂不支持.pptx").write_bytes(b"test-pptx")
            (root / "梦幻西游资料清洗器" / "scanner.py").write_text("ignored", encoding="utf-8")
            (root / "清洗结果" / "old.txt").write_text("ignored", encoding="utf-8")
            (root / "资料" / "~$锁定.docx").write_bytes(b"ignored")

            records = scan_files(root)

            self.assertEqual(4, len(records))
            self.assertEqual(
                {
                    "资料/说明.txt",
                    "资料/子目录/价格表.xlsx",
                    "角色图片.PNG",
                    "暂不支持.pptx",
                },
                {record.relative_path for record in records},
            )
            self.assertEqual(4, len({record.file_id for record in records}))
            self.assertEqual(
                {"TEXT", "EXCEL", "IMAGE", "UNSUPPORTED"},
                {record.category for record in records},
            )
            self.assertTrue(all(record.status == "INDEXED" for record in records))

    def test_file_id_is_stable_and_index_does_not_scan_itself(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            source = root / "资料" / "中文文件.txt"
            source.parent.mkdir(parents=True)
            source.write_text("内容", encoding="utf-8")

            first_records = scan_files(root)
            output = root / "清洗结果" / "source_index.csv"
            write_index_csv(first_records, output)
            second_records = scan_files(root)

            self.assertEqual(1, len(first_records))
            self.assertEqual(first_records, second_records)
            self.assertEqual(
                generate_file_id(Path("资料") / "中文文件.txt"),
                first_records[0].file_id,
            )

            with output.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual(first_records[0].file_id, rows[0]["file_id"])
            self.assertEqual("资料/中文文件.txt", rows[0]["relative_path"])


if __name__ == "__main__":
    unittest.main()
