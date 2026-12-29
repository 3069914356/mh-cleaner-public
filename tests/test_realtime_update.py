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

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.database import connect_database
from mh_growth_assistant.realtime_update import (
    RealtimeUpdateService, classify_chat_fact_update, parse_realtime_update,
)
from mh_growth_assistant.repository import GrowthRepository, ValidationError


class RealtimeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.service = RealtimeUpdateService(self.accounts, self.analysis)
        self.group_id = self.accounts.create_group(
            {"group_name": "实时更新测试五开", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        sects = {1: "无底洞", 2: "无底洞", 3: "女儿村"}
        for slot, sect in sects.items():
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"测试角色{slot}",
                    "sect": sect,
                    "role_position": "日常",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109, "speed": 500, "damage": 1200},
                    "equipment": [
                        {"slot": "武器", "item_name": "旧武器", "item_level": 100},
                        {
                            "slot": "鞋子",
                            "item_name": "旧鞋子",
                            "item_level": 100,
                            "primary_stats": "速度40",
                        },
                    ],
                    "pets": [
                        {
                            "pet_name": "旧任务宝宝",
                            "pet_type": "任务宠",
                            "pet_level": 119,
                            "skills_summary": "5技能",
                        }
                    ],
                    "cultivation": {"attack_cultivation": 15},
                    "resources": {"game_coin_wan": 10000, "reserve_coin_wan": 500},
                },
                snapshot_note="测试初始快照",
            )

    def tearDown(self):
        self.temp.cleanup()

    def test_purchase_equipment_creates_snapshot_investment_and_market_links(self):
        text = "2号无底洞买了一双120鞋子，敏捷40，速度55，花费3000万游戏币，已经穿上。"
        prepared = self.service.prepare(text, self.group_id)
        self.assertEqual(self.account_ids[2], prepared["suggested_account_id"])
        preview = self.service.build_preview(prepared, self.account_ids[2])
        self.assertEqual("REPLACE_EQUIPMENT", preview["operation_type"])
        self.assertEqual(3000, preview["game_coin_wan"])
        old_snapshot_id = preview["before_snapshot_id"]
        result = self.service.confirm(preview)

        old = self.accounts.get_snapshot(self.account_ids[2], old_snapshot_id)
        new = self.accounts.get_latest_snapshot(self.account_ids[2])
        self.assertEqual("旧鞋子", next(row for row in old["equipment"] if row["slot"] == "鞋子")["item_name"])
        new_shoes = next(row for row in new["equipment"] if row["slot"] == "鞋子")
        self.assertEqual("120级鞋子", new_shoes["item_name"])
        self.assertIn("敏捷40", new_shoes["primary_stats"])
        self.assertEqual(7000, new["resources"]["game_coin_wan"])
        self.assertEqual(result["snapshot_id"], new["snapshot_id"])
        self.assertIsNotNone(result["investment_id"])
        self.assertIsNotNone(result["market_observation_id"])
        self.assertIsNotNone(result["price_record_id"])
        self.assertAlmostEqual(
            210,
            self.analysis.get_price_record(result["price_record_id"])["cny_equivalent"],
            places=6,
        )
        history = self.accounts.list_realtime_updates(account_id=self.account_ids[2])
        self.assertEqual(result["realtime_update_id"], history[0]["realtime_update_id"])
        self.assertEqual(1, history[0]["user_confirmed"])

    def test_replace_pet_preserves_old_snapshot(self):
        prepared = self.service.prepare(
            "3号女儿村换了一只须弥宝宝，7技能，成长1.25，5000万游戏币。",
            self.group_id,
        )
        preview = self.service.build_preview(
            prepared, self.account_ids[3], operation_type="REPLACE_PET", target_key="0"
        )
        old_snapshot_id = preview["before_snapshot_id"]
        result = self.service.confirm(preview)
        old = self.accounts.get_snapshot(self.account_ids[3], old_snapshot_id)
        new = self.accounts.get_latest_snapshot(self.account_ids[3])
        self.assertEqual("旧任务宝宝", old["pets"][0]["pet_name"])
        self.assertEqual("须弥宝宝", new["pets"][0]["pet_name"])
        self.assertEqual(1.25, new["pets"][0]["growth"])
        self.assertIn("须弥", new["pets"][0]["skills_summary"])
        self.assertNotEqual(old_snapshot_id, result["snapshot_id"])

    def test_sell_equipment_adds_resource_and_keeps_history(self):
        prepared = self.service.prepare(
            "1号账号卖掉原来的武器，获得2000万游戏币。", self.group_id
        )
        preview = self.service.build_preview(prepared, self.account_ids[1])
        old_snapshot_id = preview["before_snapshot_id"]
        result = self.service.confirm(preview)
        old = self.accounts.get_snapshot(self.account_ids[1], old_snapshot_id)
        new = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertTrue(any(row["slot"] == "武器" for row in old["equipment"]))
        self.assertFalse(any(row["slot"] == "武器" for row in new["equipment"]))
        self.assertEqual(12000, new["resources"]["game_coin_wan"])
        investment = next(
            row for row in self.accounts.list_investments(self.group_id)
            if row["investment_id"] == result["investment_id"]
        )
        self.assertEqual(0, investment["game_coin_cost_wan"])
        self.assertIn("出售获得", investment["notes"])

    def test_remove_equipment_uses_formula_to_reduce_panel_and_keeps_asset(self):
        text = "2号拆下鞋子。"
        self.assertEqual("CHAT_FACT_UPDATE", classify_chat_fact_update(text)["route"])
        prepared = self.service.prepare(text, self.group_id)
        preview = self.service.build_preview(prepared, self.account_ids[2])
        self.assertEqual("REMOVE_EQUIPMENT", preview["operation_type"])
        self.assertEqual(-40, preview["equipment_panel_projection"]["deltas"]["speed"])
        before_snapshot_id = preview["before_snapshot_id"]
        self.service.confirm(preview)
        old = self.accounts.get_snapshot(self.account_ids[2], before_snapshot_id)
        latest = self.accounts.get_latest_snapshot(self.account_ids[2])
        self.assertTrue(any(row["slot"] == "鞋子" for row in old["equipment"]))
        self.assertFalse(any(row["slot"] == "鞋子" for row in latest["equipment"]))
        self.assertEqual(460, latest["character"]["speed"])
        with connect_database(self.accounts.database_path) as connection:
            row = connection.execute(
                """
                SELECT status FROM asset_registry
                WHERE group_id=? AND asset_type='EQUIPMENT'
                  AND origin_key=? ORDER BY updated_at DESC LIMIT 1
                """,
                (self.group_id, f"account:{self.account_ids[2]}:equipment:鞋子"),
            ).fetchone()
        self.assertEqual("IDLE", row["status"])

    def test_attribute_and_generic_cultivation_updates(self):
        prepared = self.service.prepare(
            "1号无底洞当前速度提升到650。", self.group_id
        )
        preview = self.service.build_preview(prepared, self.account_ids[1])
        result = self.service.confirm(preview)
        self.assertEqual(650, self.accounts.get_latest_snapshot(self.account_ids[1])["character"]["speed"])

        prepared = self.service.prepare("1号账号修炼提升到20。", self.group_id)
        preview = self.service.build_preview(
            prepared,
            self.account_ids[1],
            operation_type="MODIFY_ATTRIBUTE",
            target_key="attack_cultivation",
        )
        result2 = self.service.confirm(preview)
        self.assertNotEqual(result["snapshot_id"], result2["snapshot_id"])
        self.assertEqual(
            20,
            self.accounts.get_latest_snapshot(self.account_ids[1])["cultivation"]["attack_cultivation"],
        )

    def test_stale_preview_and_history_mutation_are_blocked(self):
        prepared = self.service.prepare("1号无底洞当前速度提升到620。", self.group_id)
        preview = self.service.build_preview(prepared, self.account_ids[1])
        self.accounts.save_sections_snapshot(
            self.account_ids[1], {"character": {"level": 109, "speed": 610}}
        )
        with self.assertRaises(ValidationError):
            self.service.confirm(preview)

        fresh = self.service.build_preview(
            self.service.prepare("1号无底洞当前速度提升到630。", self.group_id),
            self.account_ids[1],
        )
        result = self.service.confirm(fresh)
        with connect_database(self.accounts.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE realtime_update_records SET source = 'tampered' WHERE realtime_update_id = ?",
                    (result["realtime_update_id"],),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "DELETE FROM realtime_update_records WHERE realtime_update_id = ?",
                    (result["realtime_update_id"],),
                )

    def test_parser_recognizes_required_operation_types(self):
        cases = {
            "2号无底洞买了一双120鞋子，花费3000万游戏币。": "ADD_EQUIPMENT",
            "3号女儿村换了一只须弥宝宝，7技能，成长1.25，5000万游戏币。": "REPLACE_PET",
            "1号账号卖掉原来的武器，获得2000万游戏币。": "SELL_ITEM",
            "2号拆下鞋子。": "REMOVE_EQUIPMENT",
            "1号无底洞当前速度提升到650。": "MODIFY_ATTRIBUTE",
        }
        for text, operation in cases.items():
            with self.subTest(text=text):
                self.assertEqual(operation, parse_realtime_update(text).operation_type)


if __name__ == "__main__":
    unittest.main()
