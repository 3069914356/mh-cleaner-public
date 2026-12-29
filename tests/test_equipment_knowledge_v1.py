from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.equipment_knowledge import (
    EquipmentKnowledgeService,
    parse_equipment_knowledge_docx,
)
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


SOURCE_DOCX = Path(r"C:\Users\Administrator\Desktop\60-120级装备名称及属性.docx")


class EquipmentKnowledgeV1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not SOURCE_DOCX.is_file():
            raise unittest.SkipTest(f"验收源文档不存在：{SOURCE_DOCX}")

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.rules_path = self.root / "rules.sqlite3"
        self.service = EquipmentKnowledgeService(self.rules_path)
        self.import_result = self.service.import_reviewed_docx(SOURCE_DOCX)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_full_document_parser_and_idempotent_import(self) -> None:
        parsed = parse_equipment_knowledge_docx(SOURCE_DOCX)
        self.assertEqual([60, 70, 80, 90, 100, 110, 120], parsed["levels"])
        self.assertEqual(248, len(parsed["items"]))
        self.assertEqual(915, sum(len(row.attributes) for row in parsed["items"]))
        self.assertEqual(30, len(parsed["rules"]))
        self.assertEqual(248, int(self.import_result["item_count"]))
        repeated = self.service.import_reviewed_docx(SOURCE_DOCX)
        self.assertTrue(repeated["already_imported"])
        self.assertEqual(1, len(self.service.repository.list_imports()))

    def test_02_query_100_weapon_and_120_equipment_ranges(self) -> None:
        weapons = self.service.get_by_part("武器", level=100)
        self.assertEqual(32, len(weapons))
        ranges = {
            (row["production_method"], row["attribute_name"], row["minimum_value"], row["maximum_value"])
            for item in weapons for row in item["attributes"]
        }
        self.assertIn(("NORMAL", "命中", 360.0, 468.0), ranges)
        self.assertIn(("NORMAL", "伤害", 310.0, 403.0), ranges)
        self.assertIn(("ENHANCED", "命中", 378.0, 491.0), ranges)
        self.assertIn(("ENHANCED", "伤害", 325.0, 423.0), ranges)

        level_120 = self.service.get_by_level(120)
        self.assertEqual(45, len(level_120))
        necklace = self.service.get_by_name("衔珠金风链")
        self.assertEqual(1, len(necklace))
        self.assertIn(
            ("ENHANCED", "灵力", 156.0, 202.0),
            {(r["production_method"], r["attribute_name"], r["minimum_value"], r["maximum_value"])
             for r in necklace[0]["attributes"]},
        )

    def test_03_attribute_range_query_and_rating(self) -> None:
        rows = self.service.find_by_attribute_range(
            "伤害", value=390, level=100, part="武器"
        )
        self.assertEqual(32, len(rows))
        evaluation = self.service.evaluate({
            "item_level": 100,
            "slot": "武器",
            "production_method": "普通打造",
            "damage_stat": 390,
            "hit_stat": 460,
        })
        self.assertEqual("EVALUATED", evaluation["status"])
        self.assertEqual("极品", evaluation["method_ratings"]["NORMAL"])
        self.assertTrue(evaluation["equipment_knowledge_ids"])
        above = self.service.evaluate({
            "item_level": 120, "slot": "项链", "production_method": "强化",
            "spirit_stat": 210,
        })
        self.assertIn("需核验", above["comparisons"][0]["rating"])

    def test_04_equipment_query_route_and_advisor_chat_use_formal_baseline(self) -> None:
        route = QueryRouter().route("查询100级武器属性范围")
        self.assertEqual("KNOWLEDGE_QUERY", route.primary_type)
        accounts = GrowthRepository(self.root / "accounts.sqlite3")
        analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")
        group_id = accounts.create_group({"group_name": "装备知识查询", "server_name": "威海卫"})
        advisor = AdvisorChatService(
            accounts,
            analysis,
            knowledge,
            game_rule_repository=GameRuleRepository(self.rules_path),
            equipment_knowledge_service=self.service,
        )
        result = advisor.ask(group_id, "查询100级武器属性范围")
        self.assertFalse(result["blocked"])
        self.assertIn("普通打造｜伤害：310-403", result["response"])
        self.assertIn("强化打造｜命中：378-491", result["response"])
        self.assertTrue(result["context"]["equipment_knowledge"]["used"])
        self.assertEqual([], result["context"]["all_snapshot_ids"])

    def test_05_purchase_analysis_context_calls_equipment_baseline(self) -> None:
        evaluation = self.service.evaluate({
            "item_name": "刑天之逆", "item_level": 100, "slot": "武器",
            "production_method": "强化", "damage_stat": 410, "hit_stat": 480,
            "game_coin_price_wan": 500,
        })
        self.assertEqual("EVALUATED", evaluation["status"])
        self.assertIn("ENHANCED", evaluation["method_ratings"])
        self.assertGreater(len(evaluation["matched_items"]), 0)
        self.assertTrue(all(row.get("source_sha256") for row in evaluation["matched_items"]))


if __name__ == "__main__":
    unittest.main()

