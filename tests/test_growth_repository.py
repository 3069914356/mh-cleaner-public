from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.database import SCHEMA_VERSION, connect_database
from mh_growth_assistant.repository import GrowthRepository, ValidationError


class GrowthRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_directory.name) / "account_growth.sqlite3"
        self.repository = GrowthRepository(self.database_path)

    def tearDown(self) -> None:
        self.temp_directory.cleanup()

    def _create_group_and_account(self) -> tuple[int, int]:
        group_id = self.repository.create_group(
            {
                "group_name": "109五开测试组",
                "server_name": "测试区",
                "game_mode": "日常养号",
                "daily_minutes": 180,
                "sale_horizon_months": 12,
                "cash_budget_yuan": 3000,
            }
        )
        account_id = self.repository.upsert_account(
            group_id,
            1,
            {
                "character_name": "一号测试角色",
                "sect": "无底洞",
                "role_position": "队长/固伤",
                "status": "ACTIVE",
                "current_estimated_value_yuan": 2500,
            },
        )
        return group_id, account_id

    def test_database_initializes_expected_schema_and_foreign_keys(self) -> None:
        with connect_database(self.database_path) as connection:
            version = connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()[0]
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]

        self.assertEqual(str(SCHEMA_VERSION), version)
        self.assertEqual(1, foreign_keys)
        self.assertTrue(
            {
                "five_open_groups",
                "accounts",
                "account_snapshots",
                "character_attributes",
                "equipment_summaries",
                "pet_summaries",
                "cultivation_records",
                "resource_records",
                "investment_records",
            }.issubset(tables)
        )

    def test_group_supports_extended_unique_slots_and_account_types(self) -> None:
        group_id = self.repository.create_group({"group_name": "五开组"})
        account_ids = []
        for slot in range(1, 6):
            account_ids.append(
                self.repository.upsert_account(
                    group_id,
                    slot,
                    {"character_name": f"{slot}号角色", "status": "ACTIVE"},
                )
            )
        self.assertEqual(5, len(set(account_ids)))
        self.assertEqual(5, len(self.repository.list_accounts(group_id)))

        sixth_id = self.repository.upsert_account(
            group_id,
            6,
            {
                "character_name": "第六个",
                "status": "ACTIVE",
                "account_type": "辅助账号",
            },
        )
        self.assertEqual("辅助账号", self.repository.get_account(sixth_id)["account_type"])
        self.assertEqual(6, len(self.repository.list_accounts(group_id)))
        with self.assertRaisesRegex(ValidationError, "大于0"):
            self.repository.upsert_account(
                group_id, 0, {"character_name": "非法号位", "status": "ACTIVE"}
            )

        updated_id = self.repository.upsert_account(
            group_id,
            1,
            {"character_name": "一号已更新", "sect": "女儿村", "status": "ACTIVE"},
        )
        self.assertEqual(account_ids[0], updated_id)
        self.assertEqual("一号已更新", self.repository.get_account(updated_id)["character_name"])
        self.assertEqual("参战账号", self.repository.get_account(updated_id)["account_type"])

    def test_section_saves_clone_latest_complete_snapshot(self) -> None:
        _, account_id = self._create_group_and_account()

        first = self.repository.save_sections_snapshot(
            account_id,
            {
                "character": {
                    "level": 109,
                    "hp": 5200,
                    "damage": 1600,
                    "defense": 1200,
                    "speed": 850,
                    "other_attributes": "固伤=1100",
                }
            },
            snapshot_note="首次人物属性",
        )
        second = self.repository.save_sections_snapshot(
            account_id,
            {
                "equipment": [
                    {
                        "slot": "武器",
                        "item_name": "100级敏捷武器",
                        "item_level": 100,
                        "primary_stats": "敏捷+32",
                        "gem_summary": "太阳石8段",
                        "acquisition_cost_yuan": 380,
                    },
                    {
                        "slot": "鞋子",
                        "item_name": "100级鞋子",
                        "primary_stats": "速度+42",
                    },
                ]
            },
        )
        third = self.repository.save_sections_snapshot(
            account_id,
            {
                "cultivation": {
                    "attack_cultivation": 10,
                    "spell_cultivation": 17,
                    "defense_cultivation": 15,
                    "resistance_cultivation": 15,
                },
                "resources": {
                    "available_cash_yuan": 500,
                    "game_coin_wan": 3200,
                    "reserve_coin_wan": 8000,
                    "inventory_summary": "强化石、宝石",
                },
            },
        )

        self.assertEqual([1, 2, 3], [first["version_no"], second["version_no"], third["version_no"]])
        latest = self.repository.get_latest_snapshot(account_id)
        self.assertEqual(3, latest["version_no"])
        self.assertEqual(5200, latest["character"]["hp"])
        self.assertEqual(2, len(latest["equipment"]))
        self.assertEqual("武器", latest["equipment"][0]["slot"])
        self.assertEqual(17, latest["cultivation"]["spell_cultivation"])
        self.assertEqual(3200, latest["resources"]["game_coin_wan"])

        with connect_database(self.database_path) as connection:
            version_one_hp = connection.execute(
                """
                SELECT c.hp
                FROM account_snapshots s
                JOIN character_attributes c ON c.snapshot_id = s.snapshot_id
                WHERE s.account_id = ? AND s.version_no = 1
                """,
                (account_id,),
            ).fetchone()[0]
            version_two_equipment = connection.execute(
                """
                SELECT COUNT(*)
                FROM account_snapshots s
                JOIN equipment_summaries e ON e.snapshot_id = s.snapshot_id
                WHERE s.account_id = ? AND s.version_no = 2
                """,
                (account_id,),
            ).fetchone()[0]
        self.assertEqual(5200, version_one_hp)
        self.assertEqual(2, version_two_equipment)

    def test_pet_and_investment_records_are_traceable(self) -> None:
        group_id, account_id = self._create_group_and_account()
        self.repository.save_sections_snapshot(
            account_id,
            {
                "pets": [
                    {
                        "pet_name": "日常须弥",
                        "pet_type": "法宠",
                        "pet_level": 119,
                        "growth": 1.24,
                        "qualification_summary": "法资2800，速资1400",
                        "skills_summary": "高魔心/高法暴/须弥",
                        "purpose": "日常任务",
                        "acquisition_cost_yuan": 1200,
                    }
                ]
            },
        )
        investment_id = self.repository.add_investment(
            {
                "group_id": group_id,
                "account_id": account_id,
                "investment_date": "2026-08-08",
                "category": "PET",
                "target_name": "更换日常须弥",
                "description": "用五开自产游戏币补差价",
                "cash_cost_yuan": 0,
                "game_coin_cost_wan": 2800,
                "resource_source": "五开自产",
                "expected_value_gain_yuan": 600,
                "status": "COMPLETED",
            }
        )

        latest = self.repository.get_latest_snapshot(account_id)
        records = self.repository.list_investments(group_id)
        self.assertEqual("日常须弥", latest["pets"][0]["pet_name"])
        self.assertEqual(investment_id, records[0]["investment_id"])
        self.assertEqual("一号测试角色", records[0]["character_name"])
        self.assertEqual("五开自产", records[0]["resource_source"])

        counts = self.repository.database_counts()
        self.assertEqual(1, counts["five_open_groups"])
        self.assertEqual(1, counts["accounts"])
        self.assertEqual(1, counts["pet_summaries"])
        self.assertEqual(1, counts["investment_records"])


if __name__ == "__main__":
    unittest.main()
