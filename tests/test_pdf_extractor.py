from __future__ import annotations

import base64
import csv
import sys
import tempfile
import unittest
from pathlib import Path

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.pdf_extractor import (
    PDF_CLASS_MIXED,
    PDF_CLASS_NO_TEXT,
    PDF_CLASS_TEXT,
    extract_pdf_records,
    write_pdf_report,
    write_pending_ocr,
)
from mh_cleaner.scanner import scan_files


PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _make_pdf(path: Path, pages: list[tuple[str | None, bool]], image_path: Path) -> None:
    document = canvas.Canvas(str(path))
    image = ImageReader(str(image_path))
    for text, include_image in pages:
        if text:
            document.drawString(72, 760, text)
        if include_image:
            document.drawImage(image, 72, 600, width=40, height=40)
        document.showPage()
    document.save()


class PdfExtractorTests(unittest.TestCase):
    def _extract(self, root: Path):
        records = [record for record in scan_files(root) if record.extension == ".pdf"]
        return extract_pdf_records(root, records, root / "清洗结果" / "text")

    def test_extracts_text_by_page_and_keeps_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            image = root / "pixel.png"
            image.write_bytes(PNG_1X1)
            _make_pdf(root / "普通文字.pdf", [("FIRST PAGE TEXT", False), ("SECOND PAGE TEXT", False)], image)

            result = self._extract(root)[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual(PDF_CLASS_TEXT, result.pdf_class)
            self.assertEqual("SUCCESS", result.status)
            self.assertEqual(2, result.page_count)
            self.assertEqual("1|2", result.text_page_numbers)
            self.assertEqual("", result.no_text_page_numbers)
            self.assertIn("来源信息：本地资料目录；相对路径=普通文字.pdf", output)
            self.assertIn("document_id：", output)
            self.assertIn("【第 1 页｜有文字】", output)
            self.assertIn("FIRST PAGE TEXT", output)
            self.assertIn("【第 2 页｜有文字】", output)
            self.assertIn("SECOND PAGE TEXT", output)
            self.assertLess(output.index("FIRST PAGE TEXT"), output.index("SECOND PAGE TEXT"))

    def test_classifies_mixed_pdf_and_ignores_image_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            image = root / "secret-image-name.png"
            image.write_bytes(PNG_1X1)
            _make_pdf(root / "混合.pdf", [("VISIBLE TEXT", False), (None, True)], image)

            result = self._extract(root)[0]
            output = Path(result.output_path).read_text(encoding="utf-8")

            self.assertEqual(PDF_CLASS_MIXED, result.pdf_class)
            self.assertEqual("SUCCESS", result.status)
            self.assertEqual("1", result.text_page_numbers)
            self.assertEqual("2", result.no_text_page_numbers)
            self.assertGreaterEqual(result.ignored_image_objects, 1)
            self.assertIn("【第 2 页｜无可提取文字】", output)
            self.assertIn("[本页无可提取文字，未执行OCR]", output)
            self.assertNotIn("secret-image-name.png", output)

    def test_no_text_pdf_enters_pending_ocr(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "梦幻西游"
            root.mkdir()
            image = root / "pixel.png"
            image.write_bytes(PNG_1X1)
            _make_pdf(root / "纯图片.pdf", [(None, True), (None, True)], image)

            results = self._extract(root)
            result = results[0]
            report = root / "清洗结果" / "pdf_extraction_report.csv"
            pending = root / "清洗结果" / "pending_ocr.csv"
            write_pdf_report(results, report)
            write_pending_ocr(results, pending)

            self.assertEqual(PDF_CLASS_NO_TEXT, result.pdf_class)
            self.assertEqual("PENDING_OCR", result.status)
            self.assertEqual(0, result.text_page_count)
            self.assertEqual("1|2", result.no_text_page_numbers)
            with pending.open("r", encoding="utf-8-sig", newline="") as stream:
                pending_rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(pending_rows))
            self.assertEqual("纯图片.pdf", pending_rows[0]["relative_path"])
            self.assertEqual("PENDING_OCR", pending_rows[0]["status"])
            with report.open("r", encoding="utf-8-sig", newline="") as stream:
                report_rows = list(csv.DictReader(stream))
            self.assertEqual(PDF_CLASS_NO_TEXT, report_rows[0]["pdf_class"])


if __name__ == "__main__":
    unittest.main()
