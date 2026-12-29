from __future__ import annotations

import tempfile
import unittest
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_cleaner.markdown_parser import parse_markdown
from mh_growth_assistant.ai_analysis import AIAnalysisEngine
from mh_growth_assistant.batch_import import BatchImportService
from mh_growth_assistant.content_analysis import ContentAnalysisRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository, ValidationError


ACCOUNT_MD = """# 109五开账号详情

## 1号账号
- 角色名称：测试无底洞
- 服务器：测试区
- 五开位置：1号
- 门派：无底洞
- 等级：109
- 气血：5200
- 速度：880

## 人物装备
| 装备部位 | 装备名称 | 装备等级 | 属性 |
| --- | --- | --- | --- |
| 鞋子 | 疾风履 | 120 | 速度55 |

## 宝宝
- 宝宝名称：日常须弥
- 类型：法宠
- 成长：1.25
- 技能：须弥、高魔心

## 修炼资源
- 人物法修：17
- 游戏币：3000万
"""


class MarkdownAndContentAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.account_repository = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis_path = self.root / "content_analysis.sqlite3"
        self.knowledge_repository = KnowledgeRepository(
            self.root / "knowledge.sqlite3",
            content_analysis_database_path=self.analysis_path,
        )
        self.batch_service = BatchImportService(
            self.root / "imports.sqlite3",
            self.account_repository,
            self.knowledge_repository,
            content_analysis_database_path=self.analysis_path,
        )
        self.group_id = self.account_repository.create_group(
            {"group_name": "Markdown测试五开", "server_name": "测试区"}
        )
        self.account_id = self.account_repository.upsert_account(
            self.group_id,
            1,
            {"character_name": "测试无底洞", "sect": "无底洞", "status": "ACTIVE"},
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def _confirm(self, batch_id: int):
        for row in self.batch_service.get_account_preview(batch_id)["accounts"]:
            if row["review_status"] != "SKIPPED":
                self.batch_service.confirm_preview_account(batch_id, row["account_key"])
        return self.batch_service.confirm_batch(batch_id)

    def test_markdown_structure_tables_code_and_links_are_safe_text(self):
        parsed = parse_markdown(
            ACCOUNT_MD
            + "\n```python\nprint('只保存，不执行')\n```\n"
            + "[攻略链接](https://example.com/never-opened)\n"
        )
        self.assertEqual("109五开账号详情", parsed.title)
        self.assertTrue(any(item.title == "人物装备" for item in parsed.headings))
        self.assertIn("| 装备部位 | 装备名称 | 装备等级 | 属性 |", parsed.content)
        self.assertIn("【代码块：python】", parsed.content)
        self.assertIn("print('只保存，不执行')", parsed.content)
        self.assertIn("攻略链接", parsed.content)
        self.assertNotIn("https://example.com", parsed.content)

    def test_markdown_account_import_reads_list_and_table_and_keeps_source(self):
        source = self._write("账号详情.md", ACCOUNT_MD)
        preview = self.batch_service.create_preview([source], self.group_id)
        self.assertEqual(1, preview.parsed_files)
        account_preview = self.batch_service.get_account_preview(preview.batch_id)
        account = account_preview["accounts"][0]
        self.assertEqual(1, account["equipment_count"])
        self.assertEqual(1, account["pet_count"])
        result = self._confirm(preview.batch_id)
        self.assertEqual(1, len(result.snapshot_ids))
        latest = self.account_repository.get_latest_snapshot(self.account_id)
        self.assertEqual(109, latest["character"]["level"])
        self.assertEqual("疾风履", latest["equipment"][0]["item_name"])
        self.assertEqual("日常须弥", latest["pets"][0]["pet_name"])
        self.assertEqual("MD", latest["source_links"][0]["source_file_type"])

    def test_markdown_ai_plan_is_automatically_reference_only(self):
        path = self._write(
            "AI培养方案.md",
            "# AI分析方案\n## 方案A\n- 投资建议：先提升鞋子\n- 风险：价格波动\n- 可信度：中\n",
        )
        imported = self.knowledge_repository.import_personal_file(
            path,
            content_type="用户个人备注",
            source_type="用户笔记",
            source="本地AI历史文件",
            linked_group_id=self.group_id,
        )
        result = self.knowledge_repository.search_personal(
            "提升鞋子", linked_group_id=self.group_id
        )[0]
        self.assertEqual(imported.personal_document_id, result["personal_document_id"])
        self.assertEqual("历史AI分析方案", result["content_type"])
        self.assertEqual("AI历史方案", result["source_type"])
        self.assertTrue(result["reference_only"])
        self.assertEqual("AI分析方案", result["document_title"])

    def test_markdown_guide_title_body_search_and_ai_deduplicate_sources(self):
        guide_dir = self.root / "guides"
        guide_dir.mkdir()
        guide = "# 109五开装备攻略\n\n## 鞋子提升\n正文建议先核对速度短板。\n"
        (guide_dir / "来源A.md").write_text(guide, encoding="utf-8")
        (guide_dir / "来源B.md").write_text(guide, encoding="utf-8")
        report = self.knowledge_repository.sync_knowledge_directory(guide_dir)
        self.assertEqual(2, report.added)
        title_results = self.knowledge_repository.search_knowledge("109五开装备攻略")
        self.assertEqual(1, len(title_results))
        self.assertEqual("标题完全匹配", title_results[0]["match_type"])
        self.assertEqual(2, title_results[0]["duplicate_source_count"])
        self.assertEqual(1, title_results[0]["line_no"])
        body = self.knowledge_repository.search_knowledge("速度短板")
        self.assertEqual(1, len(body))
        self.assertEqual("正文匹配", body[0]["match_type"])
        engine = AIAnalysisEngine(None, self.knowledge_repository, None)
        collected = engine._collect_guide_results("109五开装备攻略")
        fingerprints = [item["content_fingerprint"] for item in collected]
        self.assertEqual(len(fingerprints), len(set(fingerprints)))

    def test_identical_account_documents_merge_sources_without_new_snapshot(self):
        first = self._write("账号来源A.md", ACCOUNT_MD)
        second = self._write("账号来源B.md", ACCOUNT_MD)
        preview = self.batch_service.create_preview([first, second], self.group_id)
        smart = self.batch_service.get_smart_check_report(preview.batch_id)
        self.assertGreater(smart["counts"]["duplicate"], 0)
        self._confirm(preview.batch_id)
        self.assertEqual(1, len(self.account_repository.list_snapshots(self.account_id)))

        again = self.batch_service.create_preview([second], self.group_id)
        result = self._confirm(again.batch_id)
        self.assertEqual((), result.snapshot_ids)
        self.assertEqual(1, len(self.account_repository.list_snapshots(self.account_id)))
        self.assertEqual(
            3,
            len(self.account_repository.get_latest_snapshot(self.account_id)["source_links"]),
        )

    def test_equipment_change_is_version_and_pet_disagreement_is_conflict(self):
        original = self._write("旧档案.md", ACCOUNT_MD)
        self._confirm(self.batch_service.create_preview([original], self.group_id).batch_id)

        changed = self._write(
            "新档案.md",
            ACCOUNT_MD.replace("疾风履 | 120 | 速度55", "追云逐电 | 130 | 速度65"),
        )
        changed.touch()
        preview = self.batch_service.create_preview([changed], self.group_id)
        smart = self.batch_service.get_smart_check_report(preview.batch_id)
        self.assertGreater(smart["counts"]["version"], 0)
        self._confirm(preview.batch_id)
        self.assertEqual(2, len(self.account_repository.list_snapshots(self.account_id)))

        pet_a = self._write(
            "宝宝A.md",
            "# 宝宝资料\n角色名称：测试无底洞\n宝宝名称：日常须弥\n技能：须弥、高魔心\n",
        )
        pet_b = self._write(
            "宝宝B.md",
            "# 宝宝资料\n角色名称：测试无底洞\n宝宝名称：日常须弥\n技能：须弥、高法爆\n",
        )
        conflict_preview = self.batch_service.create_preview(
            [pet_a, pet_b], self.group_id
        )
        conflict_report = self.batch_service.get_smart_check_report(
            conflict_preview.batch_id
        )
        self.assertGreater(conflict_report["counts"]["conflict"], 0)
        self.assertGreater(conflict_preview.unresolved_conflicts, 0)
        with self.assertRaises(ValidationError):
            self.batch_service.confirm_batch(conflict_preview.batch_id)

    def test_investment_duplicate_is_recorded_not_deleted(self):
        repository = ContentAnalysisRepository(self.analysis_path)
        payload = {
            "account_id": self.account_id,
            "date": "2026-08-09",
            "target": "120鞋子",
            "game_coin_wan": 3000,
        }
        first = repository.analyze(
            scope="投资记录", object_type="投资记录", object_key="1:120鞋子",
            payload=payload, raw_content=payload, source_reference="investment_id:1",
            is_confirmed=True,
        )
        second = repository.analyze(
            scope="投资记录", object_type="投资记录", object_key="1:120鞋子",
            payload=payload, raw_content=payload, source_reference="investment_id:2",
            is_confirmed=True,
        )
        self.assertEqual("merged", first.status)
        self.assertEqual("duplicate", second.status)
        self.assertEqual(2, second.source_count)


if __name__ == "__main__":
    unittest.main()
