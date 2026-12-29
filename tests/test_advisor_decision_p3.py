from __future__ import annotations

import unittest

from mh_growth_assistant.advisor_decision import (
    ADVISOR_DECISION_ENGINE_VERSION,
    AdvisorDecisionEngine,
)


class AdvisorDecisionEngineP3Tests(unittest.TestCase):
    def setUp(self):
        self.engine = AdvisorDecisionEngine()
        self.base = {
            "stage": "109基础补缺期",
            "core_issue": "2号攻修当前5，阶段核对线8",
            "priorities": [
                {"project": "2号攻修5→8", "reason": "当前5，阶段核对线8"},
                {"project": "按109攻略核对主宠", "reason": "攻略共识要求先确认成长和技能"},
                {"project": "计算伤害提升收益", "reason": "需要比较提升百分比"},
            ],
            "not_recommended": ["不要一次花完运营游戏币"],
            "evidence": ["snapshot_id:78", "document_id:DOC-109"],
        }

    def test_advice_is_graded_a_b_c_and_c_waits_for_formula(self):
        result = self.engine.build(
            route_type="TEAM_ANALYSIS",
            question="分析我的五开下一步提升什么",
            account_facts=[{"snapshot_id": 78}],
            guide_rules={"recommendation_layer": ["先补修炼"]},
            investment_records=[],
            task_rules={},
            confirmed_formulas=[],
            draft=self.base,
        )
        self.assertEqual(["A", "B", "C"], [row["trust_level"] for row in result["priorities"]])
        self.assertEqual("WAITING_FORMULA", result["priorities"][2]["status"])
        self.assertFalse(result["formula_action_required"])
        self.assertIn("待公式确认", result["priorities"][2]["project"])

    def test_confirmed_formula_allows_c_grade_calculation_advice(self):
        draft = dict(self.base)
        draft["evidence"] = [*self.base["evidence"], "formula_id:9"]
        result = self.engine.build(
            route_type="INVESTMENT_ANALYSIS",
            question="500万游戏币怎么投入",
            account_facts=[{"snapshot_id": 78}],
            guide_rules={},
            investment_records=[],
            task_rules={},
            confirmed_formulas=[{"formula_id": 9, "status": "CONFIRMED"}],
            draft=draft,
        )
        self.assertEqual("C", result["priorities"][2]["trust_level"])
        self.assertEqual("ACTIONABLE", result["priorities"][2]["status"])
        self.assertTrue(result["formula_action_required"])

    def test_render_contains_team_action_contract(self):
        result = self.engine.build(
            route_type="TEAM_ANALYSIS",
            question="分析我的五开下一步提升什么",
            account_facts=[{"snapshot_id": 78}],
            guide_rules={"recommendation_layer": []},
            investment_records=[],
            task_rules={},
            confirmed_formulas=[],
            draft=self.base,
        )
        text = self.engine.render(result)
        for heading in (
            "【当前阶段】", "【最大短板】", "【当前优先事项】",
            "【暂不建议】", "【依据】", "【决策引擎】",
        ):
            self.assertIn(heading, text)
        self.assertEqual(3, text.count("建议可靠程度："))
        self.assertIn(ADVISOR_DECISION_ENGINE_VERSION, text)


if __name__ == "__main__":
    unittest.main()
