from __future__ import annotations

import base64
import csv
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.shared import Inches


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.docx_extractor import extract_docx_records, write_docx_report
from mh_cleaner.scanner import scan_files


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class DocxExtractorTests(unittest.TestCase):
    def test_preserves_paragraph_and_table_order_and_cells(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            source = root / "顺序和表格.docx"
            document = Document()
            document.add_paragraph("表格之前的正文")
            table = document.add_table(rows=2, cols=3)
            values = (("名称", "等级", "价格"), ("无级别剑", "150", "80000000"))
            for row_index, row in enumerate(values):
                for column_index, value in enumerate(row):
                    table.cell(row_index, column_index).text = value
            document.add_paragraph("表格之后的正文")
            document.save(source)

            records = [record for record in scan_files(root) if record.extension == ".docx"]
            results = extract_docx_records(root, records, root / "清洗结果" / "text")
            self.assertEqual(1, len(results))
            result = results[0]
            self.assertEqual("SUCCESS", result.status)
            self.assertEqual(2, result.paragraph_count)
            self.assertEqual(1, result.table_count)
            self.assertEqual(2, result.table_row_count)
            self.assertEqual(6, result.table_cell_count)

            output = Path(result.output_path).read_text(encoding="utf-8")
            before = output.index("表格之前的正文")
            table_pos = output.index("【表格 1】")
            after = output.index("表格之后的正文")
            self.assertLess(before, table_pos)
            self.assertLess(table_pos, after)
            self.assertIn("第1行：名称 | 等级 | 价格", output)
            self.assertIn("第2行：无级别剑 | 150 | 80000000", output)
            self.assertIn("来源信息：本地资料目录；相对路径=顺序和表格.docx", output)
            self.assertIn("document_id：", output)

    def test_ignores_image_content_and_graphic_objects(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            image = root / "测试图片.png"
            image.write_bytes(PNG_1X1)
            source = root / "含图片.docx"
            document = Document()
            document.add_paragraph("图片之前")
            document.add_picture(str(image), width=Inches(0.2))
            document.add_paragraph("图片之后")
            document.save(source)

            records = [record for record in scan_files(root) if record.extension == ".docx"]
            result = extract_docx_records(root, records, root / "清洗结果" / "text")[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual("SUCCESS", result.status)
            self.assertGreaterEqual(result.ignored_image_objects, 1)
            self.assertGreaterEqual(result.ignored_graphic_objects, 1)
            self.assertIn("图片之前", output)
            self.assertIn("图片之后", output)
            self.assertNotIn("测试图片.png", output)
            self.assertNotIn("[图片]", output)

    def test_writes_traceable_docx_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            source = root / "普通文字.docx"
            document = Document()
            document.add_paragraph("正文内容")
            document.save(source)
            records = [record for record in scan_files(root) if record.extension == ".docx"]
            results = extract_docx_records(root, records, root / "清洗结果" / "text")
            report = root / "清洗结果" / "docx_extraction_report.csv"
            write_docx_report(results, report)

            with report.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual("普通文字.docx", rows[0]["relative_path"])
            self.assertEqual("SUCCESS", rows[0]["status"])
            self.assertTrue(Path(rows[0]["output_path"]).exists())


if __name__ == "__main__":
    unittest.main()
