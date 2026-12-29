from __future__ import annotations

import base64
import csv
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.excel_extractor import extract_excel_records, write_excel_report
from mh_cleaner.scanner import scan_files


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ExcelExtractorTests(unittest.TestCase):
    def _extract(self, root: Path):
        records = [record for record in scan_files(root) if record.extension in {".xlsx", ".xls"}]
        return extract_excel_records(root, records, root / "清洗结果" / "text")

    def test_extracts_cells_formulas_and_row_column_relationships(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            source = root / "普通表格.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "价格表"
            sheet["A1"] = "物品"
            sheet["C1"] = "价格"
            sheet["A2"] = "五宝"
            sheet["C2"] = 150000
            sheet["D2"] = "=C2*2"
            sheet["A3"] = "第一行\n第二行"
            sheet.merge_cells("A4:C4")
            sheet["A4"] = "合并标题"
            workbook.save(source)

            result = self._extract(root)[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual("SUCCESS", result.status)
            self.assertEqual(1, result.sheet_count)
            self.assertEqual(7, result.cell_count)
            self.assertEqual(1, result.formula_cell_count)
            self.assertEqual(1, result.merged_range_count)
            self.assertIn("工作表名称：[\"价格表\"]", output)
            self.assertIn("【第 1 行】", output)
            self.assertIn("A1（第 1 列｜文本）：物品", output)
            self.assertIn("C1（第 3 列｜文本）：价格", output)
            self.assertIn("D2（第 4 列｜公式）：=C2*2", output)
            self.assertIn("A3（第 1 列｜文本）：第一行\\n第二行", output)
            self.assertIn("A4:C4", output)
            self.assertIn("来源信息：本地资料目录；相对路径=普通表格.xlsx", output)
            self.assertIn("document_id：", output)

    def test_preserves_multiple_sheet_names_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            source = root / "多工作表.xlsx"
            workbook = Workbook()
            first = workbook.active
            first.title = "收货价格"
            first["A1"] = "宝石"
            second = workbook.create_sheet("库存清单")
            second["B3"] = "月华露"
            workbook.create_sheet("备用空表")
            workbook.save(source)

            result = self._extract(root)[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual(3, result.sheet_count)
            self.assertEqual(2, result.non_empty_sheet_count)
            first_pos = output.index("【工作表 1：收货价格】")
            second_pos = output.index("【工作表 2：库存清单】")
            third_pos = output.index("【工作表 3：备用空表】")
            self.assertLess(first_pos, second_pos)
            self.assertLess(second_pos, third_pos)
            self.assertIn("B3（第 2 列｜文本）：月华露", output)
            self.assertIn("[空工作表]", output)

    def test_ignores_images_and_charts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            image_path = root / "secret-image-name.png"
            image_path.write_bytes(PNG_1X1)
            source = root / "含图表.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "数据"
            sheet.append(["月份", "数量"])
            sheet.append(["一月", 10])
            sheet.append(["二月", 20])
            sheet.add_image(Image(str(image_path)), "D2")
            chart = BarChart()
            chart.title = "不可写入文字输出的图表标题"
            chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
            sheet.add_chart(chart, "F2")
            workbook.save(source)

            result = self._extract(root)[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual("SUCCESS", result.status)
            self.assertGreaterEqual(result.ignored_image_objects, 1)
            self.assertGreaterEqual(result.ignored_chart_objects, 1)
            self.assertIn("A1（第 1 列｜文本）：月份", output)
            self.assertIn("B3（第 2 列｜数字）：20", output)
            self.assertNotIn("secret-image-name.png", output)
            self.assertNotIn("不可写入文字输出的图表标题", output)

    def test_writes_traceable_excel_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            source = root / "清单.xlsx"
            workbook = Workbook()
            workbook.active["A1"] = "内容"
            workbook.save(source)
            results = self._extract(root)
            report = root / "清洗结果" / "excel_extraction_report.csv"
            write_excel_report(results, report)

            with report.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual("清单.xlsx", rows[0]["relative_path"])
            self.assertEqual("SUCCESS", rows[0]["status"])
            self.assertTrue(Path(rows[0]["output_path"]).exists())


if __name__ == "__main__":
    unittest.main()
