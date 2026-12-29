from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from docx import Document

from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.model_design_library import AIModelDesignLibraryService


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ModelDesignLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.source = root / "source"
        self.source.mkdir()
        self.database = root / "knowledge.sqlite3"
        self.archive = root / "archive"
        self.service = AIModelDesignLibraryService(self.database, self.archive)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _docx(self, name: str, title: str, lines: list[str]) -> Path:
        path = self.source / name
        document = Document()
        document.add_heading(title, level=1)
        for line in lines:
            document.add_paragraph(line)
        document.save(path)
        return path

    def test_append_only_archive_index_search_and_duplicate_filter(self) -> None:
        first = self._docx(
            "梦幻账号成长投资助手_五开效率与成长规划模型V1.docx",
            "五开效率与成长规划模型 V1",
            ["宝宝25%，修炼20%，装备20%。", "必须优先处理影响全队效率的确认短板。"],
        )
        second = self._docx(
            "梦幻账号成长投资助手_召唤兽技能价值分析模型V1.docx",
            "召唤兽技能价值分析模型 V1",
            ["须弥价值判断必须比较技能组合、成长、资质和当前五开用途。"],
        )
        before = {_path.name: _sha(_path) for _path in (first, second)}
        report = self.service.import_directory(self.source)
        self.assertEqual(2, report.scanned)
        self.assertEqual(2, report.imported)
        self.assertEqual(0, report.failed)
        self.assertGreater(report.rule_reference_count, 0)
        self.assertEqual(before, {_path.name: _sha(_path) for _path in (first, second)})
        self.assertEqual(2, len(self.service.list_index()))
        self.assertTrue(self.service.search("五开效率模型"))
        skill = self.service.search("须弥价值判断")
        self.assertTrue(skill)
        self.assertIn("召唤兽技能价值模型", skill[0]["category"])
        repeated = self.service.import_directory(self.source)
        self.assertEqual(0, repeated.imported)
        self.assertEqual(2, repeated.unchanged)
        self.assertEqual(2, len(self.service.list_index()))

    def test_existing_knowledge_repository_returns_design_document(self) -> None:
        self._docx(
            "梦幻账号成长投资助手_AI分析模型设计V1.docx",
            "AI分析模型设计 V1",
            ["装备评分必须比较装备属性、当前账号需求和投资风险。"],
        )
        self.service.import_directory(self.source)
        repository = KnowledgeRepository(
            self.database,
            content_analysis_database_path=Path(self.temp.name) / "content.sqlite3",
        )
        results = repository.search_model_designs("装备为什么这样评分")
        self.assertTrue(results)
        self.assertEqual("AI_MODEL_DESIGN_LIBRARY", results[0]["library_type"])
        combined = repository.search_knowledge("装备评分", limit=5)
        self.assertTrue(
            any(row.get("library_type") == "AI_MODEL_DESIGN_LIBRARY" for row in combined)
        )
        coverage = repository.model_design_library.coverage()
        self.assertEqual(1, coverage["document_count"])
        self.assertGreater(coverage["rule_reference_count"], 0)


if __name__ == "__main__":
    unittest.main()
