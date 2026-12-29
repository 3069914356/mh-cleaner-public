from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.daily_decision import DailyDecisionService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


class DailyDecisionServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.repository = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.service = DailyDecisionService(
            self.repository, self.analysis, self.knowledge
        )
        self.group_id = self.repository.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        names = {
            1: ("执念莫有情", "普陀山", 9),
            2: ("龙V傲云0003", "天宫", 5),
            3: ("飞梦e", "天宫", 7),
            4: ("海城苏娜美", "普陀山", 12),
            5: ("曼歌引情ε", "普陀山", None),
            6: ("S礼VII佳人", "普陀山", 6),
        }
        self.account_ids = {}
        for slot, (name, sect, cultivation) in names.items():
            account_type = "辅助账号" if slot == 5 else "参战账号"
            account_id = self.repository.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": name,
                    "sect": sect,
                    "account_type": account_type,
                    "role_position": "摆摊专用·不参战" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {"character": {"level": 109}}
            if slot != 5:
                sections["equipment"] = [
                    {
                        "slot": "武器",
                        "item_level": 100,
                        "primary_stats": "伤331·四孔空" if slot == 6 else "伤357",
                    },
                    {"slot": "鞋子", "item_level": 70, "primary_stats": "敏29·速40"},
                ]
                sections["pets"] = [
                    {
                        "pet_name": f"{slot}号任务宠",
                        "pet_level": 115,
                        "skills_summary": "连击" if slot in (1, 2) else "",
                    }
                ]
                field = "attack_cultivation" if sect == "天宫" else "spell_cultivation"
                sections["cultivation"] = {field: cultivation}
            self.repository.save_sections_snapshot(
                account_id, sections, snapshot_note="真实资料测试快照"
            )

    def tearDown(self):
        self.temp.cleanup()

    def test_auxiliary_account_is_excluded_from_combat_analysis(self):
        result = self.service.build(self.group_id)
        self.assertEqual(
            {self.account_ids[1], self.account_ids[2], self.account_ids[3], self.account_ids[4], self.account_ids[6]},
            set(result["combat_account_ids"]),
        )
        self.assertEqual([self.account_ids[5]], result["auxiliary_account_ids"])
        self.assertFalse(
            any(task["account_id"] == self.account_ids[5] for task in result["tasks"])
        )
        auxiliary = result["auxiliary_tasks"][0]
        self.assertEqual(
            ["仓库资产", "摆摊功能", "历史价格记录", "物品变现"],
            auxiliary["allowed_scope"],
        )

    def test_legacy_combat_type_with_noncombat_role_is_still_excluded(self):
        account_id = self.account_ids[5]
        self.repository.upsert_account(
            self.group_id,
            5,
            {
                "character_name": "曼歌引情ε",
                "sect": "普陀山",
                "account_type": "参战账号",
                "role_position": "摆摊专用·不参战",
                "status": "ACTIVE",
            },
        )
        result = self.service.build(self.group_id)
        self.assertNotIn(account_id, result["combat_account_ids"])
        self.assertIn(account_id, result["auxiliary_account_ids"])

    def test_each_combat_account_has_one_home_task(self):
        result = self.service.build(self.group_id)
        self.assertEqual({1, 2, 3, 4, 6}, {task["slot_no"] for task in result["home_tasks"]})
        self.assertEqual("数据化养号期", result["stage"])
        task_by_slot = {task["slot_no"]: task for task in result["home_tasks"]}
        self.assertEqual("RED", task_by_slot[2]["priority"])
        self.assertIn("攻修5", task_by_slot[2]["current_status"])
        self.assertIn("攻修7", task_by_slot[3]["current_status"])

    def test_explicit_empty_rune_is_reported_without_inventing_other_equipment(self):
        result = self.service.build(self.group_id)
        check = next(
            item for item in result["account_checks"] if item["account"]["slot_no"] == 6
        )
        self.assertEqual("0%（仅计算1件有明确符石记录的装备）", check["runes"]["display"])
        self.assertEqual("武器", check["runes"]["items"][0]["slot"])
        self.assertIn("行云流水", check["runes"]["items"][0]["missing"])
        waist = next(item for item in check["equipment"] if item["slot"] == "腰带")
        self.assertEqual("DATA_MISSING", waist["status"])
        self.assertEqual("资料不足，不判断为缺少装备", waist["finding"])

    def test_pet_missing_fields_are_data_gaps_not_guessed_defects(self):
        result = self.service.build(self.group_id)
        check = next(
            item for item in result["account_checks"] if item["account"]["slot_no"] == 4
        )
        self.assertEqual("4号任务宠", check["pet"]["current_pet"])
        self.assertIn("成长", check["pet"]["missing"])
        self.assertIn("资质", check["pet"]["missing"])
        self.assertIn("宠装", check["pet"]["missing"])
        self.assertIn("不猜测", check["pet"]["note"])


if __name__ == "__main__":
    unittest.main()
