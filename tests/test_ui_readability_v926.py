from __future__ import annotations

import unittest

from mh_growth_assistant.ai_solution_generator import AISolutionGenerator
from mh_growth_assistant.ui_plain_language import schedule_text, status_text, user_friendly_text
from mh_growth_assistant.ui_table_text import split_wrapped_row


def _context(route_type: str) -> dict:
    return {
        "question": "测试问题",
        "query_route": {"primary_type": route_type},
        "advisor_decision_output_required": True,
        "group": {"group_name": "威海卫109五开"},
        "accounts": [
            {
                "slot_no": 2,
                "character_name": "龙V傲云0003",
                "cultivation": {"attack_cultivation": 5},
            }
        ],
        "advisor_decision_seed": {
            "stage": "基础补缺",
            "core_issue": "人物攻修现在是5级，建议升到8级",
            "priorities": [
                {
                    "project": "人物攻修现在是5级，建议升到8级",
                    "reason": "提升建议",
                },
                {
                    "project": "气血、防御尚未补齐",
                    "reason": "资料补充",
                },
            ],
            "not_recommended": ["没有可靠开放时间时不安排活动"],
        },
        "auxiliary_accounts": [],
        "price_records": [],
        "market_observations": [],
        "unconfirmed_data_gaps": [],
    }


class UIReadabilityV926Tests(unittest.TestCase):
    def test_plain_language_translates_internal_terms(self) -> None:
        self.assertEqual(
            "人物攻修现在是5级，建议升到8级",
            user_friendly_text("人物攻修当前5，阶段核对线8"),
        )
        self.assertEqual("已确认", status_text("CONFIRMED"))
        self.assertEqual(
            "周一 19点至21点10分",
            schedule_text(
                "{'start': '19:00', 'end': '21:10'}",
                weekdays=[1],
            ),
        )

    def test_wrapped_rows_keep_all_content_without_horizontal_scroll(self) -> None:
        source = ("账号", "项目", "这是一段需要显示完整的长内容" * 12)
        chunks = split_wrapped_row(source, (8, 8, 16), max_lines=2)
        self.assertGreater(len(chunks), 1)
        rebuilt = "".join(row[2].replace("\n", "") for row in chunks)
        self.assertEqual(source[2], rebuilt)

    def test_improvement_items_are_not_called_plans(self) -> None:
        result = AISolutionGenerator().generate(
            question="我的五开下一步提升什么？",
            context=_context("TEAM_ANALYSIS"),
            model_response="",
            mode="BOSS",
        ).response
        self.assertIn("【当前优先事项】", result)
        self.assertNotIn("【推荐方案】", result)
        self.assertIn("提升建议", result)
        self.assertIn("资料补充", result)

    def test_only_activity_route_uses_activity_plan_heading(self) -> None:
        result = AISolutionGenerator().generate(
            question="这周适合做什么活动和副本？",
            context=_context("ACTIVITY_RECOMMENDATION"),
            model_response="",
            mode="BOSS",
        ).response
        self.assertIn("【活动与副本规划】", result)
        self.assertIn("【建议参加】", result)


if __name__ == "__main__":
    unittest.main()
