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

from mh_cleaner.scanner import scan_files
from mh_cleaner.text_extractor import extract_text_records, write_extraction_report


class TextExtractorTests(unittest.TestCase):
    def test_extracts_utf8_gb18030_and_empty_files_with_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            source_dir = root / "攻略资料"
            source_dir.mkdir(parents=True)
            (source_dir / "说明.md").write_bytes("# 标题\r\n\r\n正文内容  \r\n".encode("utf-8"))
            (source_dir / "旧编码.txt").write_bytes("梦幻西游中文测试".encode("gb18030"))
            (source_dir / "空文件.txt").write_bytes(b"")

            records = [record for record in scan_files(root) if record.category == "TEXT"]
            output_dir = root / "清洗结果" / "text"
            results = extract_text_records(root, records, output_dir)

            self.assertEqual(3, len(results))
            self.assertEqual({"SUCCESS", "EMPTY"}, {result.status for result in results})
            self.assertFalse(any(result.status == "FAILED" for result in results))

            by_path = {result.relative_path: result for result in results}
            markdown = Path(by_path["攻略资料/说明.md"].output_path).read_text(encoding="utf-8")
            legacy = Path(by_path["攻略资料/旧编码.txt"].output_path).read_text(encoding="utf-8")
            empty = Path(by_path["攻略资料/空文件.txt"].output_path).read_text(encoding="utf-8")

            self.assertIn("来源信息：本地资料目录；相对路径=攻略资料/说明.md", markdown)
            self.assertIn("document_id：", markdown)
            self.assertIn("# 标题\n\n正文内容", markdown)
            self.assertIn("梦幻西游中文测试", legacy)
            self.assertIn("原始编码：", legacy)
            self.assertTrue(empty.endswith("【正文】\n"))

    def test_writes_utf8_report_with_traceable_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            (root / "测试.txt").write_text("可追溯内容", encoding="utf-8")
            records = [record for record in scan_files(root) if record.category == "TEXT"]
            results = extract_text_records(root, records, root / "清洗结果" / "text")
            report = root / "清洗结果" / "text_extraction_report.csv"
            write_extraction_report(results, report)

            with report.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual("测试.txt", rows[0]["relative_path"])
            self.assertEqual("SUCCESS", rows[0]["status"])
            self.assertTrue(Path(rows[0]["output_path"]).exists())


if __name__ == "__main__":
    unittest.main()
