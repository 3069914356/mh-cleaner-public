from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.architecture_v1 import StructuredAccountAPI
from mh_growth_assistant.combat_assets import (
    ACCESSORY_SLOTS,
    ALL_CHARACTER_SLOTS,
    CombatAssetRepository,
)
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.repository import GrowthRepository


class CombatAssetV2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.rules = GameRuleRepository(root / "rules.sqlite3")
        self.assets = CombatAssetRepository(self.accounts.database_path)
        self.group_id = self.accounts.create_group(
            {"group_name": "完整战斗资产测试", "server_name": "威海卫"}
        )
        self.account_ids: dict[int, int] = {}
        for slot in (1, 2, 3, 4, 6):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"角色{slot}", "sect": "普陀山",
                    "role_position": "输出" if slot in (2, 3) else "辅助",
                    "account_type": "参战账号",
                },
            )
            self.account_ids[slot] = account_id
            equipment = []
            for index, equipment_slot in enumerate(ALL_CHARACTER_SLOTS, start=1):
                equipment.append(
                    {
                        "slot": equipment_slot,
                        "item_name": f"{slot}号{equipment_slot}",
                        "item_level": 100,
                        "damage_stat": 100 + slot + index,
                        "defense_stat": 50 + index,
                        "star_stone_level": 4 if equipment_slot in ACCESSORY_SLOTS else None,
                        "star_stone_count": 4 if equipment_slot in ACCESSORY_SLOTS else None,
                    }
                )
            pet_equipment = [
                {
                    "equipment_type": equipment_type,
                    "item_name": f"任务宠{equipment_type}",
                    "item_level": 105,
                    "linked_pet_name": "任务宠",
                    "damage_stat": 10 + index,
                    "spirit_stat": 5 + index,
                    "equipped_state": "CURRENT",
                }
                for index, equipment_type in enumerate(("项圈", "铠甲", "护腕"), start=1)
            ]
            self.accounts.save_sections_snapshot(
                account_id,
                {
                    "identity": {
                        "character_name": f"角色{slot}", "server_name": "威海卫",
                        "sect": "普陀山", "slot_no": slot, "account_type": "参战账号",
                    },
                    "character": {"level": 109, "damage": 900 + slot, "defense": 800},
                    "equipment": equipment,
                    "pets": [
                        {
                            "pet_name": "任务宠", "pet_level": 109, "growth": 1.24,
                            "attack_qualification": 1450, "defense_qualification": 1300,
                            "health_qualification": 4200, "speed_qualification": 1200,
                            "skill_count": 5, "skill_names": "连击,必杀,偷袭,夜战,吸血",
                        }
                    ],
                    "pet_equipment": pet_equipment,
                    "cultivation": {
                        "attack_cultivation": 8, "defense_cultivation": 8,
                        "pet_attack_cultivation": 8,
                    },
                },
                source_type="ACCOUNT_FACT", source_priority=100,
                confirmation_status="CONFIRMED",
            )
        self.assets.bootstrap_profiles(self.group_id)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_four_accessory_slots_keep_numeric_fields(self) -> None:
        snapshot = self.accounts.get_latest_snapshot(self.account_ids[1])
        accessories = [
            item for item in snapshot["equipment"] if item["slot"] in ACCESSORY_SLOTS
        ]
        self.assertEqual(4, len(accessories))
        self.assertTrue(all(item["star_stone_level"] == 4 for item in accessories))
        self.assertTrue(all(item["equipped_state"] == "CURRENT" for item in accessories))

    def test_02_each_pet_supports_three_equipment_slots(self) -> None:
        snapshot = self.accounts.get_latest_snapshot(self.account_ids[1])
        items = [
            item for item in snapshot["pet_equipment"]
            if item["linked_pet_name"] == "任务宠"
        ]
        self.assertEqual(3, len(items))
        self.assertEqual({"项圈", "铠甲", "护腕"}, {item["equipment_type"] for item in items})
        self.assertTrue(all(item["spirit_stat"] is not None for item in items))

    def test_03_diagnostic_reports_six_plus_four(self) -> None:
        diagnostic = self.assets.diagnose_account(self.account_ids[1])
        self.assertEqual({"known": 6, "expected": 6}, diagnostic["character_equipment"])
        self.assertEqual({"known": 4, "expected": 4}, diagnostic["accessories"])
        self.assertEqual(3, diagnostic["pet_equipment"]["known"])

    def test_04_three_loadouts_include_character_and_pet_equipment(self) -> None:
        current = self.assets.list_assets(
            group_id=self.group_id, account_id=self.account_ids[1], statuses=("CURRENT",), limit=50
        )
        by_slot = {item["slot_code"]: item["asset_id"] for item in current if item["slot_code"]}
        pet_assets = [item for item in current if item["asset_category"] == "PET_EQUIPMENT"]
        for code in ("DAILY", "HARD", "INVEST"):
            self.assets.save_loadout(
                {
                    "group_id": self.group_id, "account_id": self.account_ids[1],
                    "plan_code": code,
                    "items": [
                        {"slot_code": slot, "asset_id": by_slot.get(slot)}
                        for slot in ALL_CHARACTER_SLOTS
                    ],
                    "linked_pet_name": "任务宠",
                    "pet_equipment": [
                        {
                            "linked_pet_name": "任务宠", "pet_equipment_slot": index,
                            "asset_id": item["asset_id"],
                        }
                        for index, item in enumerate(pet_assets[:3], start=1)
                    ],
                }
            )
        plans = self.assets.list_loadouts(self.account_ids[1])
        self.assertEqual(3, len(plans))
        self.assertTrue(all(plan["completion_percent"] == 100 for plan in plans))
        self.assertTrue(all(len(plan["pet_equipment"]) == 3 for plan in plans))

    def test_05_backup_and_warehouse_never_change_current_snapshot(self) -> None:
        before = self.accounts.get_latest_snapshot(self.account_ids[1])
        created = self.assets.register_inventory_asset(
            {
                "group_id": self.group_id, "asset_category": "ACCESSORY",
                "slot_code": "戒指", "item_name": "仓库备用戒指",
                "combat_status": "BACKUP", "attributes": {
                    "slot": "戒指", "item_name": "仓库备用戒指", "damage_stat": 33,
                },
                "source": "隔离测试仓库",
            }
        )
        after = self.accounts.get_latest_snapshot(self.account_ids[1])
        self.assertEqual(before["snapshot_id"], after["snapshot_id"])
        self.assertFalse(any(item["item_name"] == "仓库备用戒指" for item in after["equipment"]))
        row = self.assets.list_assets(
            group_id=self.group_id, statuses=("BACKUP",), limit=10
        )
        self.assertEqual(created["asset_id"], row[0]["asset_id"])

    def test_06_new_equipment_allocation_scans_only_combat_roster(self) -> None:
        created = self.assets.register_inventory_asset(
            {
                "group_id": self.group_id, "asset_category": "CHARACTER_EQUIPMENT",
                "slot_code": "武器", "item_name": "高伤武器", "combat_status": "STORAGE",
                "attributes": {"slot": "武器", "item_name": "高伤武器", "damage_stat": 500},
            }
        )
        report = self.assets.recommend_allocation(created["asset_id"], self.accounts)
        self.assertEqual({1, 2, 3, 4, 6}, {int(item["slot_no"]) for item in report["candidates"]})
        self.assertEqual("TRANSFER", report["recommendation"])
        self.assertFalse(report["automatic_action"])

    def test_07_pet_equipment_allocation_compares_main_pets(self) -> None:
        created = self.assets.register_inventory_asset(
            {
                "group_id": self.group_id, "asset_category": "PET_EQUIPMENT",
                "slot_code": "项圈", "linked_pet_name": "任务宠",
                "item_name": "高伤项圈", "combat_status": "STORAGE",
                "attributes": {
                    "equipment_type": "项圈", "item_name": "高伤项圈",
                    "damage_stat": 50, "linked_pet_name": "任务宠",
                },
            }
        )
        report = self.assets.recommend_allocation(created["asset_id"], self.accounts)
        self.assertEqual("TRANSFER", report["recommendation"])
        self.assertEqual("任务宠", report["recommended"]["pet_name"])
        self.assertEqual({1, 2, 3, 4, 6}, {int(item["slot_no"]) for item in report["candidates"]})

    def test_08_structured_api_uses_selective_combat_asset_index(self) -> None:
        api = StructuredAccountAPI(self.accounts)
        team = api.get_team_bundle(self.group_id)
        self.assertTrue(team["combat_asset_api_chain"])
        self.assertTrue(all(row["combat_assets"] for row in team["combat_accounts"]))
        accessory = api.get_relevant_combat_assets(self.group_id, "分析当前灵饰")
        self.assertEqual(["ACCESSORY"], accessory["categories"])
        self.assertEqual(["CURRENT"], accessory["statuses"])
        pet = api.get_relevant_combat_assets(self.group_id, "分析宝宝装备")
        self.assertEqual(["PET", "PET_EQUIPMENT"], pet["categories"])
        self.assertLessEqual(pet["count"], 80)


if __name__ == "__main__":
    unittest.main()

