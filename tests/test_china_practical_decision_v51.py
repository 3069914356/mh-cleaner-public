from __future__ import annotations

import unittest

from mh_growth_assistant.advisor_decision import AdvisorDecisionEngine
from mh_growth_assistant.china_user_decision import (
    CHINA_PRACTICAL_DECISION_PROFILE_VERSION,
    ChinaPracticalDecisionProfile,
    ChinaUserDecisionProfile,
)


class ChinaPracticalDecisionV51Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = ChinaPracticalDecisionProfile()

    def test_formal_name_keeps_old_import_compatible(self) -> None:
        self.assertIs(ChinaUserDecisionProfile, ChinaPracticalDecisionProfile)
        self.assertEqual(CHINA_PRACTICAL_DECISION_PROFILE_VERSION, self.profile.version)

    def test_profile_has_two_sources_and_exact_seven_rules(self) -> None:
        payload = self.profile.build(
            question="500万游戏币怎么投入？",
            context={"strategic_goal": "SELL_GROWTH"},
        )
        style = payload["decision_style_context"]
        self.assertEqual("中国用户务实决策模型", style["profile_name"])
        self.assertEqual(2, len(style["source_files"]))
        self.assertEqual(7, len(style["principles"]))
        self.assertFalse(style["regional_persona_enabled"])
        self.assertEqual(
            ["账号事实", "装备属性", "游戏公式", "官方规则", "价格数据"],
            style["protected_facts"],
        )

    def test_confirmed_user_preference_only_enters_ordering_scope(self) -> None:
        payload = self.profile.build(
            question="购买装备怎么选？",
            context={
                "confirmed_user_profile": {
                    "profiles": [
                        {
                            "category": "INVESTMENT_STYLE",
                            "preference": "偏好低成本方案",
                            "confidence": 0.9,
                            "status": "ACTIVE",
                        }
                    ]
                }
            },
        )
        style = payload["decision_style_context"]
        self.assertEqual("偏好低成本方案", style["confirmed_user_preferences"][0]["preference"])
        self.assertIn("只影响建议排序", style["preference_scope"])
        prompt = self.profile.system_prompt(payload)
        self.assertIn("偏好低成本方案", prompt)
        self.assertIn("不能改变事实或计算", prompt)
        self.assertNotIn("山东人思维", prompt)

    def test_investment_and_purchase_output_is_practical_and_risk_first(self) -> None:
        profile = self.profile.build(
            question="500万游戏币怎么投入？",
            context={"strategic_goal": "SELL_GROWTH"},
        )
        decision = AdvisorDecisionEngine().build(
            route_type="INVESTMENT_ANALYSIS",
            question="500万游戏币怎么投入？",
            account_facts=[{"snapshot_id": 1}],
            guide_rules={},
            investment_records=[],
            task_rules={},
            confirmed_formulas=[],
            draft={
                "stage": "109基础完善期",
                "core_issue": "保护运营资金",
                "priorities": [
                    {"project": "先核对修炼", "reason": "当前投入可控"},
                    {"project": "再比较装备", "reason": "需要前后数字"},
                    {"project": "宝宝暂缓", "reason": "价格样本不足"},
                ],
                "not_recommended": ["不一次投入全部游戏币"],
                "evidence": ["snapshot_id:1"],
                "china_user_decision_profile": profile,
                "decision_style_context": profile["decision_style_context"],
            },
        )
        response = AdvisorDecisionEngine.render(decision)
        for text in (
            "性价比", "长期价值", "资金保留", "禁止一次投入全部游戏币",
            "风险提醒", "中国用户务实决策模型", "豆包总结思维规则.docx",
            "马维斯总结思维规则.docx",
        ):
            self.assertIn(text, response)


if __name__ == "__main__":
    unittest.main()
