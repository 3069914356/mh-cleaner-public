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

from mh_cleaner.doc_extractor import (
    DocExtractionResult,
    _normalize_paragraph,
    find_libreoffice,
    write_doc_report,
)


class DocExtractorTests(unittest.TestCase):
    def test_normalizes_docx_paragraph_after_conversion(self) -> None:
        normalized = _normalize_paragraph("第一行\r\n第二行  \x00")
        self.assertEqual("第一行\n第二行", normalized)

    def test_finds_explicit_libreoffice_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            executable = Path(temp_dir) / "soffice.com"
            executable.write_bytes(b"test")
            self.assertEqual(executable.resolve(), find_libreoffice(executable))

    def test_writes_traceable_doc_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report = Path(temp_dir) / "doc_extraction_report.csv"
            result = DocExtractionResult(
                "DOC-TEST",
                "攻略资料/测试.doc",
                ".doc",
                "LibreOffice 26.2.5.2",
                "E:/输出/DOC-TEST.txt",
                3,
                1,
                2,
                6,
                1,
                1,
                20,
                "SUCCESS",
                "",
            )
            write_doc_report([result], report)
            with report.open("r", encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual("攻略资料/测试.doc", rows[0]["relative_path"])
            self.assertEqual("SUCCESS", rows[0]["status"])
            self.assertEqual("1", rows[0]["ignored_image_objects"])


if __name__ == "__main__":
    unittest.main()
