from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.growth_route import DynamicGrowthRoutePlanner
from mh_growth_assistant.repository import GrowthRepository


class _GuideRepository:
    def __init__(self):
        self.revision = 1

    def synchronize(self):
        return {"changed": False}

    def relevant_guides(self, level, _question, limit=8):
        if int(level) != 129:
            return []
        text = (
            "武器伤害目标400；攻修目标20；目标：任务法宠；"
            + ("行云流水完成3件。" if self.revision >= 2 else "")
        )
        return [{
            "document_id": f"guide-{self.revision}", "title": "129五开已审核标准",
            "core_rules": [text], "recommended_routes": [], "source_excerpt": text,
        }][:limit]


class DynamicGrowthRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repository = GrowthRepository(Path(self.temp.name) / "accounts.sqlite3")
        self.group_id = self.repository.create_group({
            "group_name": "成长路线测试", "server_name": "威海卫",
            "notes": "长期目标：129五开",
        })
        self.account_id = self.repository.upsert_account(
            self.group_id, 2,
            {"character_name": "龙V傲云0003", "sect": "天宫", "account_type": "参战账号"},
        )
        self.aux_id = self.repository.upsert_account(
            self.group_id, 5,
            {"character_name": "曼歌引情ε", "sect": "普陀山", "account_type": "辅助账号"},
        )
        self.guide = _GuideRepository()
        self.planner = DynamicGrowthRoutePlanner(self.repository, self.guide)
        self._save(level=109, attack=5, damage=350, pet_name="巡游天神")
        self.repository.save_sections_snapshot(
            self.aux_id,
            {"character": {"level": 109}, "resources": {"game_coin_wan": 3000}},
        )

    def tearDown(self):
        self.temp.cleanup()

    def _save(self, *, level, attack, damage, pet_name, runes=0):
        equipment = [{"slot": "武器", "item_name": "测试武器", "damage_stat": damage}]
        equipment.extend(
            {"slot": f"测试部位{index}", "item_name": "符石装备", "rune_combination": "行云流水"}
            for index in range(runes)
        )
        self.repository.save_sections_snapshot(
            self.account_id,
            {
                "character": {"level": level}, "cultivation": {"attack_cultivation": attack},
                "equipment": equipment,
                "pets": [{"pet_name": pet_name, "purpose": "任务法宠" if "法宠" in pet_name else "日常"}],
            },
        )

    def route(self):
        payload = self.planner.build(self.group_id)
        account = next(item for item in payload["account_routes"] if item["account_id"] == self.account_id)
        auxiliary = next(item for item in payload["account_routes"] if item["account_id"] == self.aux_id)
        return payload, account, auxiliary

    def test_level_upgrade_recalculates_remaining_twenty_to_ten(self):
        before, account, _aux = self.route()
        self.assertEqual(("109/129", 20), (before["level_progress"], before["level_remaining"]))
        self._save(level=119, attack=5, damage=350, pet_name="巡游天神")
        after, account, _aux = self.route()
        self.assertEqual(("119/129", 10), (after["level_progress"], after["level_remaining"]))
        self.assertEqual("进行中", account["level"]["status"])

    def test_cultivation_weapon_and_pet_updates_change_gaps(self):
        _before, before, _aux = self.route()
        self.assertEqual((15, 50), (before["cultivation"]["remaining"], before["equipment"]["remaining"]))
        self.assertEqual("进行中", before["pet"]["status"])
        self._save(level=109, attack=8, damage=400, pet_name="109任务法宠")
        _after, after, _aux = self.route()
        self.assertEqual(12, after["cultivation"]["remaining"])
        self.assertEqual((0, "已完成"), (after["equipment"]["remaining"], after["equipment"]["status"]))
        self.assertEqual("已完成", after["pet"]["status"])

    def test_knowledge_update_changes_route_signature_and_rune_goal(self):
        first, account, _aux = self.route()
        self.assertIsNone(account["rune"]["target"])
        old_signature = first["source_signature"]
        self.guide.revision = 2
        second, account, _aux = self.route()
        self.assertNotEqual(old_signature, second["source_signature"])
        self.assertEqual((0, 3, "进行中"), (
            account["rune"]["current"], account["rune"]["target"], account["rune"]["status"],
        ))

    def test_auxiliary_account_has_no_combat_route(self):
        _payload, _account, auxiliary = self.route()
        self.assertTrue(auxiliary["auxiliary"])
        self.assertIn("不生成战斗成长路线", auxiliary["priorities"][0])


if __name__ == "__main__":
    unittest.main()
