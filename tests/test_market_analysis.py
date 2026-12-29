from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.market_analysis import MarketPurchaseAnalyzer, format_market_analysis
from mh_growth_assistant.market_parser import parse_market_observation
from mh_growth_assistant.repository import GrowthRepository


class FakeKnowledgeRepository:
    def search_knowledge(self, query: str, *, limit: int = 5, **_kwargs):
        return [
            {
                "document_id": "DOC-MARKET-GUIDE",
                "file_name": "109五开装备宝宝选择攻略.txt",
                "file_path": "C:/knowledge/guide.txt",
                "original_file_path": "C:/source/guide.docx",
                "file_type": "TXT",
                "category": "装备提升",
                "tags": "109五开,装备提升,宝宝提升",
                "source_type": "游戏攻略",
                "source_info": "本地攻略",
                "content_summary": query,
                "snippet": "速度装备要结合门派、当前面板与副本需求核对。",
                "source_position": "正文第8行第1字",
                "reference_only": True,
            }
        ][:limit]


class MarketAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = FakeKnowledgeRepository()

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def observation_payload(price: float, *, name: str = "鞋子", kind: str = "EQUIPMENT"):
        is_pet = kind == "PET"
        return {
            "item_kind": kind,
            "item_type": "法宠" if is_pet else "装备",
            "standard_name": "须弥宝宝" if is_pet else name,
            "attribute_spec": "成长1.25、7技能" if is_pet else "109级、女儿村、敏捷40、速度60",
            "item_level": 109,
            "sect_requirement": "" if is_pet else "女儿村",
            "primary_attributes": "" if is_pet else "敏捷40、速度60",
            "special_effects": "",
            "set_effect": "",
            "gem_summary": "",
            "growth": 1.25 if is_pet else None,
            "qualification_summary": "",
            "skill_count": 7 if is_pet else None,
            "skill_combo": "须弥" if is_pet else "",
            "pet_equipment": "",
            "price_amount": price,
            "input_currency": "GAME_COIN_WAN",
            "server_name": "威海卫",
            "observed_at": "2026-08-09",
            "source": "用户市场观察",
            "user_note": "真实摊位",
            "raw_text": f"测试{name}{price}万游戏币",
        }

    def _complete_group(self) -> tuple[int, int, int]:
        group_id = self.accounts.create_group(
            {"group_name": "109市场分析测试", "server_name": "威海卫"}
        )
        account_id = self.accounts.upsert_account(
            group_id,
            1,
            {
                "character_name": "女儿村1号",
                "sect": "女儿村",
                "role_position": "速度位",
                "status": "ACTIVE",
            },
        )
        snapshot = self.accounts.save_sections_snapshot(
            account_id,
            {
                "character": {"level": 109, "speed": 500, "damage": 1000},
                "equipment": [{"slot": "鞋子", "item_name": "旧鞋", "item_level": 100}],
                "pets": [],
                "cultivation": {"attack_cultivation": 15},
                "resources": {"game_coin_wan": 9000},
            },
        )
        return group_id, account_id, snapshot["snapshot_id"]

    def test_natural_language_parses_equipment_and_pet(self):
        equipment = parse_market_observation(
            "109女儿村鞋子，敏捷40，速度60，价格3000万游戏币"
        )
        self.assertEqual("EQUIPMENT", equipment.item_kind)
        self.assertEqual("鞋子", equipment.standard_name)
        self.assertEqual(109, equipment.item_level)
        self.assertEqual("女儿村", equipment.sect_requirement)
        self.assertIn("速度60", equipment.primary_attributes)
        self.assertEqual(3000, equipment.price_amount)
        self.assertEqual("GAME_COIN_WAN", equipment.input_currency)

        pet = parse_market_observation(
            "须弥宝宝，7技能，成长1.25，价格5000万游戏币"
        )
        self.assertEqual("PET", pet.item_kind)
        self.assertEqual("须弥宝宝", pet.standard_name)
        self.assertEqual(7, pet.skill_count)
        self.assertEqual(1.25, pet.growth)

    def test_low_price_and_account_fit_use_samples_snapshot_and_guide(self):
        group_id, account_id, snapshot_id = self._complete_group()
        self.analysis.add_market_observation(self.observation_payload(3500))
        self.analysis.add_market_observation(self.observation_payload(4500))
        current_id = self.analysis.add_market_observation(self.observation_payload(3000))
        analyzer = MarketPurchaseAnalyzer(self.accounts, self.analysis, self.knowledge)
        result = analyzer.analyze(current_id, group_id)
        self.assertEqual(account_id, result["account_match"]["recommended_account_id"])
        self.assertEqual(snapshot_id, result["account_match"]["snapshot_id"])
        self.assertGreaterEqual(result["account_match"]["fit_score"], 70)
        self.assertEqual("偏低", result["price_analysis"]["judgement"])
        self.assertEqual(2, result["price_analysis"]["sample_count"])
        self.assertEqual(3500, result["price_analysis"]["range_low"])
        self.assertEqual(4500, result["price_analysis"]["range_high"])
        self.assertIn("可能存在捡漏", result["recommendation"])
        self.assertEqual("DOC-MARKET-GUIDE", result["guides"][0]["document_id"])
        output = format_market_analysis(result)
        self.assertIn("snapshot_id:", output)
        self.assertIn("market_observation_id:", output)
        self.assertIn("document_id:DOC-MARKET-GUIDE", output)
        self.assertIn("3000万游戏币", output)
        self.assertEqual(6000, result["funding_analysis"]["remaining_game_coin_wan"])
        self.assertIn("方案A：零人民币方案", output)
        self.assertIn("【资金来源】", output)

    def test_insufficient_samples_or_account_data_cannot_give_certain_advice(self):
        group_id = self.accounts.create_group(
            {"group_name": "空档案五开", "server_name": "威海卫"}
        )
        self.accounts.upsert_account(
            group_id,
            1,
            {"character_name": "未建快照", "sect": "女儿村", "status": "ACTIVE"},
        )
        current_id = self.analysis.add_market_observation(self.observation_payload(3000))
        result = MarketPurchaseAnalyzer(
            self.accounts, self.analysis, self.knowledge
        ).analyze(current_id, group_id)
        self.assertFalse(result["account_match"]["available"])
        self.assertEqual("样本不足", result["price_analysis"]["judgement"])
        self.assertIn("样本不足，仅供参考", result["price_analysis"]["message"])
        self.assertIn("无法判断", result["recommendation"])

    def test_market_observations_and_analysis_history_are_immutable(self):
        group_id, _account_id, _snapshot_id = self._complete_group()
        observation_id = self.analysis.add_market_observation(self.observation_payload(3000))
        result = MarketPurchaseAnalyzer(
            self.accounts, self.analysis, self.knowledge
        ).analyze(observation_id, group_id)
        with connect_analysis_database(self.analysis.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE market_observations SET source = 'tampered' WHERE market_observation_id = ?",
                    (observation_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "DELETE FROM market_purchase_analyses WHERE market_analysis_id = ?",
                    (result["market_analysis_id"],),
                )


if __name__ == "__main__":
    unittest.main()
