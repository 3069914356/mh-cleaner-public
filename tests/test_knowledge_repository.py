from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document

from mh_growth_assistant.knowledge_database import CATEGORY_NAMES
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.ai_analysis import AIAnalysisEngine


def _write_cleaned(
    path: Path,
    *,
    document_id: str,
    original_name: str,
    file_type: str,
    content: str,
) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\资料\\{original_name}\n"
        f"文件类型：{file_type}\n"
        "修改时间：2026-08-08T12:00:00+08:00\n"
        f"来源信息：单元测试；原文件={original_name}\n"
        "【正文】\n"
        f"{content}\n",
        encoding="utf-8",
    )


class KnowledgeRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.database = self.root / "knowledge.sqlite3"
        self.knowledge_dir = self.root / "knowledge" / "text"
        self.knowledge_dir.mkdir(parents=True)
        self.repository = KnowledgeRepository(self.database)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _seed_guides(self) -> None:
        _write_cleaned(
            self.knowledge_dir / "DOC-EQUIP.txt",
            document_id="DOC-EQUIP",
            original_name="109级装备提升路线.docx",
            file_type="DOCX",
            content="先升级武器和灵饰。装备提升应记录投入成本。",
        )
        _write_cleaned(
            self.knowledge_dir / "DOC-PET.txt",
            document_id="DOC-PET",
            original_name="宝宝内丹与技能.txt",
            file_type="TXT",
            content="宝宝提升需要检查成长、资质、兽决和内丹。",
        )
        _write_cleaned(
            self.knowledge_dir / "DOC-TASK.txt",
            document_id="DOC-TASK",
            original_name="看戏八行书攻略.pdf",
            file_type="PDF",
            content="【第 3 页｜有文字】\n八行书副本先完成对应任务。",
        )

    def test_syncs_classifies_and_full_text_searches_with_provenance(self) -> None:
        self._seed_guides()
        report = self.repository.sync_knowledge_directory(self.knowledge_dir)
        self.assertEqual(report.scanned, 3)
        self.assertEqual(report.added, 3)
        self.assertEqual(report.failed, 0)
        self.assertEqual(sum(report.category_counts.values()), 3)
        self.assertEqual(set(report.category_counts), set(CATEGORY_NAMES))

        results = self.repository.search_knowledge("装备提升")
        self.assertEqual(results[0]["document_id"], "DOC-EQUIP")
        self.assertEqual(results[0]["file_name"], "109级装备提升路线.docx")
        self.assertEqual(results[0]["category"], "装备提升")
        self.assertIn("正文第", results[0]["source_position"])
        self.assertIn("装备提升", results[0]["snippet"])

        page_result = self.repository.search_knowledge("八行书")[0]
        self.assertIn("原文第3页", page_result["source_position"])

    def test_sync_is_idempotent_and_marks_missing_files_inactive(self) -> None:
        self._seed_guides()
        self.repository.sync_knowledge_directory(self.knowledge_dir)
        second = self.repository.sync_knowledge_directory(self.knowledge_dir)
        self.assertEqual(second.unchanged, 3)
        self.assertEqual(second.added, 0)
        (self.knowledge_dir / "DOC-PET.txt").unlink()
        third = self.repository.sync_knowledge_directory(self.knowledge_dir)
        self.assertEqual(third.inactive, 1)
        self.assertEqual(self.repository.knowledge_counts()["knowledge_active"], 2)

    def test_title_body_tags_and_category_are_searched_with_title_priority(self) -> None:
        _write_cleaned(
            self.knowledge_dir / "DOC-TITLE-EXACT.txt",
            document_id="DOC-TITLE-EXACT",
            original_name="109五开.docx",
            file_type="DOCX",
            content="这是基础队伍说明，正文故意不重复目标短语。",
        )
        _write_cleaned(
            self.knowledge_dir / "DOC-TITLE-PARTIAL.txt",
            document_id="DOC-TITLE-PARTIAL",
            original_name="109五开-装备选择手册.docx",
            file_type="DOCX",
            content="本文只写选择原则。",
        )
        _write_cleaned(
            self.knowledge_dir / "DOC-BODY.txt",
            document_id="DOC-BODY",
            original_name="普通记录.txt",
            file_type="TXT",
            content="正文包含109五开，也介绍装备、宝宝、修炼和副本。",
        )
        self.repository.sync_knowledge_directory(self.knowledge_dir)

        exact = self.repository.search_knowledge("109五开")
        self.assertEqual("DOC-TITLE-EXACT", exact[0]["document_id"])
        self.assertEqual("标题完全匹配", exact[0]["match_type"])
        self.assertEqual("标题匹配", exact[0]["match_badge"])
        self.assertIn("【标题匹配】", exact[0]["match_position"])
        self.assertEqual("DOC-TITLE-PARTIAL", exact[1]["document_id"])
        self.assertEqual("标题匹配", exact[1]["match_type"])
        combined = self.repository.search_knowledge("109五开装备")
        self.assertEqual("DOC-TITLE-PARTIAL", combined[0]["document_id"])
        self.assertEqual("标题匹配", combined[0]["match_type"])
        body = next(item for item in exact if item["document_id"] == "DOC-BODY")
        self.assertEqual("正文匹配", body["match_type"])
        self.assertIsNotNone(body["line_no"])

        for keyword in ("109五开", "装备", "宝宝", "修炼", "副本"):
            self.assertTrue(self.repository.search_knowledge(keyword), keyword)

    def test_ai_guide_collection_keeps_title_only_matches(self) -> None:
        _write_cleaned(
            self.knowledge_dir / "DOC-AI-TITLE.txt",
            document_id="DOC-AI-TITLE",
            original_name="109五开装备投资路线.docx",
            file_type="DOCX",
            content="正文只保存核对后的步骤，不重复文件标题。",
        )
        self.repository.sync_knowledge_directory(self.knowledge_dir)
        engine = AIAnalysisEngine(None, self.repository, None)
        guides = engine._collect_guide_results("109五开装备投资路线")
        title_guide = next(item for item in guides if item["document_id"] == "DOC-AI-TITLE")
        self.assertEqual("标题完全匹配", title_guide["match_type"])
        self.assertEqual("TITLE_EXACT", title_guide["matched_field"])

    def test_personal_file_import_preserves_versions_and_latest_search(self) -> None:
        account_file = self.root / "一号账号详情.txt"
        account_file.write_text("人物109级，气血5200，当前现金300元。", encoding="utf-8")
        first = self.repository.import_personal_file(
            account_file,
            content_type="账号详情资料",
            source_type="账号资料",
            source="玩家本人整理",
            linked_group_id=1,
            linked_account_id=11,
            linked_account_label="1号·测试角色",
        )
        self.assertEqual(first.version_no, 1)
        unchanged = self.repository.import_personal_file(
            account_file,
            content_type="账号详情资料",
            source_type="账号资料",
            source="玩家本人整理",
            linked_group_id=1,
            linked_account_id=11,
            linked_account_label="1号·测试角色",
        )
        self.assertEqual(unchanged.status, "UNCHANGED")
        self.assertEqual(unchanged.version_no, 1)

        account_file.write_text("人物109级，气血5600，当前现金280元。", encoding="utf-8")
        second = self.repository.import_personal_file(
            account_file,
            content_type="账号详情资料",
            source_type="账号资料",
            source="玩家本人整理",
            linked_group_id=1,
            linked_account_id=11,
            linked_account_label="1号·测试角色",
        )
        self.assertEqual(second.version_no, 2)
        latest = self.repository.search_personal("人物109级")
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0]["version_no"], 2)
        self.assertFalse(latest[0]["reference_only"])
        all_versions = self.repository.search_personal(
            "人物109级", include_old_versions=True
        )
        self.assertEqual({item["version_no"] for item in all_versions}, {1, 2})

    def test_ai_history_is_reference_only_and_search_all_keeps_priority(self) -> None:
        self._seed_guides()
        self.repository.sync_knowledge_directory(self.knowledge_dir)
        imported = self.repository.import_personal_text(
            title="外部AI装备方案",
            content="建议先更换武器，再评估装备提升成本。",
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            source="外部AI对话整理",
            linked_account_id=11,
        )
        self.assertEqual(imported.version_no, 1)
        results = self.repository.search_all("装备提升", linked_account_id=11)
        self.assertEqual(results[0]["library_type"], "个人资料库")
        self.assertTrue(results[0]["reference_only"])
        self.assertTrue(any(item["library_type"] == "游戏攻略知识库" for item in results))
        bundle = self.repository.build_future_ai_context("装备提升", account_id=11)
        self.assertEqual(bundle["priority_policy"][0], "1. 当前真实账号数据库")
        self.assertIn("仅供参考", bundle["policy_note"])

    def test_docx_personal_import_reuses_existing_text_extractor(self) -> None:
        path = self.root / "AI五开规划.docx"
        document = Document()
        document.add_paragraph("五开规划方案正文")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "项目"
        table.cell(0, 1).text = "建议"
        table.cell(1, 0).text = "装备"
        table.cell(1, 1).text = "先补灵饰"
        document.save(path)

        self.repository.import_personal_file(
            path,
            content_type="历史AI分析方案",
            source_type="AI历史方案",
            source="其他AI生成",
        )
        result = self.repository.search_personal("先补灵饰")[0]
        self.assertEqual(result["file_type"], "DOCX")
        self.assertEqual(result["source_type"], "AI历史方案")

    def test_personal_search_does_not_mix_other_five_open_groups(self) -> None:
        self.repository.import_personal_text(
            title="二组专用备注",
            content="第二个五开组合专用的独立资源计划。",
            content_type="用户个人备注",
            source_type="用户笔记",
            source="玩家手工备注",
            linked_group_id=2,
        )
        own_group = self.repository.search_personal(
            "独立资源计划", linked_group_id=2, linked_account_id=21
        )
        other_group = self.repository.search_personal(
            "独立资源计划", linked_group_id=1, linked_account_id=11
        )
        self.assertEqual(len(own_group), 1)
        self.assertEqual(other_group, [])


if __name__ == "__main__":
    unittest.main()
