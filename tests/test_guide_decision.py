from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


def _write(path: Path, document_id: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\攻略\\{path.name}\n"
        "文件类型：MD\n"
        "修改时间：2026-08-14T08:00:00+08:00\n"
        f"来源信息：隔离测试；原文件={path.name}\n"
        "【正文】\n"
        f"# {path.stem}\n{content}\n",
        encoding="utf-8",
    )


class GuideDecisionEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(root / "runtime.sqlite3")
        self.guide_dir = root / "guides"
        self.guide_dir.mkdir()
        _write(
            self.guide_dir / "109五开修炼提升攻略.md", "DECISION-1",
            "建议优先提升修炼，因为修炼能提高日常输出稳定性。"
            "条件是基础装备槽位已经齐全。适用于低投入109五开。",
        )
        _write(
            self.guide_dir / "109五开装备与修炼攻略.md", "DECISION-2",
            "装备基础达标以后，推荐补修炼，再逐步完善符石和宝石。"
            "这样可以降低游戏币投入并保持现金流。",
        )
        _write(
            self.guide_dir / "109五开低投入争议路线.md", "DECISION-3",
            "低投入玩家不建议优先补修炼，应该先补齐缺失装备。"
            "如果装备已经完整，可以再提升修炼。",
        )
        _write(
            self.guide_dir / "129五开升级路线.md", "DECISION-129",
            "129五开建议升级后购买高价装备。",
        )
        self.knowledge.sync_knowledge_directory(self.guide_dir)
        self.group_id = self.accounts.create_group({
            "group_name": "109决策测试五开", "server_name": "威海卫",
            "strategic_goal": "SELL_GROWTH",
        })
        self.snapshot_ids = []
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id, slot,
                {
                    "character_name": f"决策角色{slot}", "sect": "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                },
            )
            snapshot = self.accounts.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109, "health": 4000, "defense": 1000},
                    "equipment": [{"slot": "武器", "item_name": "测试武器", "damage_stat": 350}],
                    "pets": [] if slot in {3, 5} else [{"pet_name": "任务宠", "growth": 1.22}],
                    "cultivation": {"attack_cultivation": 5},
                },
            )
            self.snapshot_ids.append(int(snapshot["snapshot_id"]))
        center = GuideCenterService(self.accounts, self.knowledge, self.runtime)
        self.engine = GuideDecisionEngine(center, self.accounts, self.runtime)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_multiple_guides_are_fused_with_consensus_and_dispute(self) -> None:
        result = self.engine.analyze_question(self.group_id, "我的109五开如何提升")
        titles = {row["title"] for row in result["source_documents"]}
        self.assertGreaterEqual(result["guide_count"], 3)
        self.assertTrue(any("修炼提升" in title for title in titles))
        self.assertTrue(any("装备与修炼" in title for title in titles))
        self.assertFalse(any("129" in title for title in titles))
        self.assertTrue(any(row["concept"] == "修炼" for row in result["consensus"]))
        self.assertTrue(any(row["concept"] == "修炼" for row in result["disputes"]))
        self.assertEqual(5, result["fact_layer"]["combat_account_count"])
        self.assertEqual(1, result["fact_layer"]["auxiliary_account_count"])
        self.assertEqual(sorted(self.snapshot_ids), sorted(result["fact_layer"]["snapshot_ids"]))

    def test_understanding_and_topic_summary_are_cached(self) -> None:
        first = self.engine.analyze_question(self.group_id, "109五开装备和修炼怎么提升")
        second = self.engine.analyze_question(self.group_id, "109五开装备和修炼怎么提升")
        counts = self.runtime.guide_understanding_counts()
        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertGreaterEqual(counts["understandings"], 2)
        self.assertGreater(counts["relations"], 0)
        self.assertGreaterEqual(counts["topic_summaries"], 1)

    def test_full_refresh_reuses_unchanged_understanding_cache(self) -> None:
        first = self.engine.refresh_all_understandings()
        second = self.engine.refresh_all_understandings()
        self.assertEqual(first["total"], second["total"])
        self.assertGreater(first["analysed"], 0)
        self.assertEqual(0, second["analysed"])
        self.assertEqual(second["total"], second["cache_hits"])
        self.assertEqual(0, second["failed"])
        self.assertIn("养成攻略", second["type_counts"])
        self.engine.guide_center.invalidate()
        cards = self.engine.guide_center.list_guides(limit=100)
        self.assertTrue(all(row["guide_category"] == "养成攻略" for row in cards))

    def test_guide_change_refreshes_source_signature(self) -> None:
        before = self.engine.analyze_question(self.group_id, "我的109五开如何提升")
        _write(
            self.guide_dir / "109五开修炼提升攻略.md", "DECISION-1",
            "新版建议优先补齐装备数字，再决定是否提升修炼。禁止把旧版本当当前规则。",
        )
        self.knowledge.sync_knowledge_directory(self.guide_dir)
        self.engine.guide_center.invalidate()
        after = self.engine.analyze_question(self.group_id, "我的109五开如何提升")
        self.assertNotEqual(before["source_signature"], after["source_signature"])
        self.assertFalse(after["cache_hit"])

    def test_compact_decision_payload_does_not_send_full_guide_bodies(self) -> None:
        result = self.engine.analyze_question(self.group_id, "我的109五开如何提升")
        compact = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("full_text", compact)
        self.assertNotIn("content", result["source_documents"][0])
        self.assertLess(len(compact), 30000)
        self.assertIn("只生成攻略理解", result["safety"])


if __name__ == "__main__":
    unittest.main()
