from __future__ import annotations

import tempfile
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.daily_decision import (
    DailyDecisionService,
    format_account_growth_advice,
    format_team_growth_advice,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


class GrowthAdviceAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.repository = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = KnowledgeRepository(root / "knowledge.sqlite3")
        self.group_id = self.repository.create_group({
            "group_name": "109五开测试", "server_name": "测试服",
            "game_mode": "低成本养号", "strategic_goal": "SELL_GROWTH",
        })
        for slot in range(1, 7):
            account_type = "辅助账号" if slot == 5 else "参战账号"
            role = "摆摊专用·不参战" if slot == 5 else ("副物理" if slot in (2, 3) else "固伤")
            sect = "天宫" if slot in (2, 3) else "普陀山"
            account_id = self.repository.upsert_account(self.group_id, slot, {
                "character_name": f"角色{slot}", "sect": sect, "account_type": account_type,
                "role_position": role,
            })
            self.repository.save_sections_snapshot(
                account_id,
                {
                "character": {"level": 109, "damage": 1000 + slot},
                "equipment": [
                    {"slot": "武器", "item_level": 100, "damage_stat": 300 + slot},
                ],
                "pets": [{"pet_name": "吸血鬼", "pet_level": 109, "skill_count": 5}],
                "cultivation": {
                    "attack_cultivation": 5 if slot == 2 else 8,
                    "spell_cultivation": 6 if slot not in (2, 3) else 0,
                },
                "resources": {},
                },
                snapshot_note="隔离测试",
            )
        self.service = DailyDecisionService(self.repository, self.analysis, self.knowledge)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_team_card_excludes_auxiliary_and_preserves_109_ecosystem(self) -> None:
        payload = self.service.build(self.group_id)
        team = payload["team_growth_advice"]
        self.assertEqual(team["combat_slots"], [1, 2, 3, 4, 6])
        self.assertEqual(team["auxiliary_slots"], [5])
        text = format_team_growth_advice(team)
        self.assertIn("继续按109成熟生态", text)
        self.assertIn("不推荐把110或120当作培养路线", text)
        self.assertNotIn("5号角色5：", text)

    def test_per_account_advice_has_slots_pets_cultivation_and_partial_data(self) -> None:
        payload = self.service.build(self.group_id)
        two = next(item for item in payload["account_growth_advice"] if item["slot_no"] == 2)
        self.assertEqual([row["slot"] for row in two["equipment"]], [
            "武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子", "灵饰",
        ])
        attack = next(row for row in two["cultivation"] if row["field"] == "attack_cultivation")
        self.assertEqual(attack["current"], 5)
        self.assertEqual(attack["target"], 8)
        text = format_account_growth_advice(two)
        self.assertIn("当前5", text)
        self.assertIn("5→8", text)
        self.assertIn("宝宝提升建议", text)
        self.assertIn("资料缺失", text)

    def test_auxiliary_account_has_no_battle_advice(self) -> None:
        payload = self.service.build(self.group_id)
        five = next(item for item in payload["account_growth_advice"] if item["slot_no"] == 5)
        self.assertTrue(five["auxiliary"])
        self.assertEqual(five["equipment"], [])
        self.assertEqual(five["pets"], [])
        self.assertEqual(five["cultivation"], [])
        self.assertIn("不生成战斗培养要求", format_account_growth_advice(five))

    def test_router_handles_seven_acceptance_questions(self) -> None:
        router = QueryRouter()
        questions = (
            "请分析我的五开整体情况，指出当前阶段和最需要处理的问题。",
            "逐个账号告诉我当前装备应该提升什么属性。",
            "每个账号适合使用什么类型的宝宝？",
            "每个账号的人物修炼当前是多少，近期建议点到多少？",
            "我应该继续停109还是考虑129？",
        )
        for question in questions:
            self.assertEqual(router.route(question).primary_type, "TEAM_ANALYSIS")
        investment = router.route("如果只有500万游戏币，应该先提升谁、提升什么？")
        self.assertEqual(investment.primary_type, "INVESTMENT")
        self.assertTrue(investment.planner_required)
        self.assertEqual(
            router.route("只根据已有资料回答，缺少的字段列出来。").primary_type,
            "ACCOUNT",
        )

    def test_ui_source_contains_required_cards_and_no_task_center(self) -> None:
        source = (Path(__file__).parents[1] / "src/mh_growth_assistant/app.py").read_text(encoding="utf-8")
        self.assertIn('text="五开驾驶舱"', source)
        self.assertIn('text="五开投资顾问"', source)
        self.assertIn('text="个人成长路线"', source)
        self.assertIn('text="AI成长路线规划"', source)
        self.assertNotIn('text="新建方案"', source)
        self.assertNotIn('text="方案管理"', source)
        self.assertIn('text="打开AI聊天窗口"', source)


if __name__ == "__main__":
    unittest.main()
