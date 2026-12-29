from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.knowledge_management import KnowledgeManagementService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


class KnowledgeManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.service = KnowledgeManagementService(self.runtime, self.knowledge)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_account_fact_is_routed_without_modifying_fact_or_knowledge(self) -> None:
        before = self.runtime.counts()["knowledge_candidates"]
        result = self.service.analyze_text(
            title="2号账号属性.md",
            source_path=r"E:\开发者\梦幻西游\威海卫\账号属性\2号.md",
            content=(
                "角色名称：龙V傲云0003\n门派：天宫\n人物属性\n气血：3200\n"
                "伤害：1450\n防御：980\n速度：420\n当前装备：武器\n人物修炼：攻修8"
            ),
        )
        self.assertEqual("ACCOUNT_FACT", result.destination)
        self.assertEqual("FACT_ROUTED", result.status)
        self.assertEqual(before, self.runtime.counts()["knowledge_candidates"])

    def test_guide_is_classified_tagged_summarized_and_reviewable(self) -> None:
        result = self.service.analyze_text(
            title="109五开装备提升攻略.md",
            content="109级五开装备建议：优先补齐符石和宝石，再考虑更换武器。",
            trust_level="B",
            file_type="MD",
        )
        self.assertEqual("GUIDE", result.destination)
        self.assertEqual("CANDIDATE_CREATED", result.status)
        self.assertIn("装备提升", result.tags)
        self.assertIn("【AI检索摘要】", result.summary)
        candidate = self.runtime.list_knowledge_candidates()[0]
        self.assertEqual("B", candidate["source_trust_level"])
        self.assertEqual("PENDING", candidate["status"])
        self.assertTrue(candidate["ai_retrieval_summary"])

    def test_exact_duplicate_is_one_candidate_with_multiple_evidence(self) -> None:
        payload = {
            "title": "109宝宝攻略.md",
            "content": "109级五开宝宝选择：须弥用于日常法系输出。",
            "source_path": "",
        }
        first = self.service.analyze_text(**payload)
        second = self.service.analyze_text(**payload)
        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(first.candidate_id, second.candidate_id)
        self.assertEqual(1, self.runtime.counts()["knowledge_candidates"])
        self.assertEqual(1, self.runtime.list_knowledge_candidates()[0]["duplicate_count"])

    def test_numeric_conflict_is_pending_and_never_overwrites(self) -> None:
        first = self.service.analyze_text(
            title="109五开修炼标准V1",
            content="109级五开修炼建议。法修：10。攻修：8。",
        )
        second = self.service.analyze_text(
            title="109五开修炼标准V2",
            content="109级五开修炼建议。法修：12。攻修：10。",
        )
        self.assertNotEqual(first.candidate_id, second.candidate_id)
        self.assertGreaterEqual(second.conflict_count, 1)
        conflicts = self.runtime.list_knowledge_conflicts()
        self.assertGreaterEqual(len(conflicts), 1)
        self.assertEqual("PENDING", conflicts[0]["status"])

    def test_historical_ai_plan_is_reference_only(self) -> None:
        result = self.service.analyze_text(
            title="DeepSeek五开分析方案.md",
            content="DeepSeek分析方案：投资建议先补修炼，培养方案仅供参考。",
            source_path="workbuddy://deepseek-plan",
        )
        self.assertEqual("REFERENCE", result.destination)
        self.assertEqual("REFERENCE_ROUTED", result.status)
        rows = [
            row for row in self.knowledge.search_personal("DeepSeek")
            if row["source_type"] == "AI历史方案"
        ]
        self.assertEqual(1, len(rows))
        self.assertTrue(rows[0]["reference_only"])


if __name__ == "__main__":
    unittest.main()
