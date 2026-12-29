from __future__ import annotations

import unittest

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_solution_generator import (
    AI_SOLUTION_GENERATOR_VERSION,
    OUTPUT_MODE_BOSS,
    OUTPUT_MODE_DETAILED,
    OUTPUT_MODE_EXPERT,
    AISolutionGenerator,
    translate_field_names,
)


class _MemoryStub:
    def __init__(self) -> None:
        self.replaced: list[tuple[str, str, str]] = []

    def replace_latest_message_content(self, conversation_id, *, role, content):
        self.replaced.append((conversation_id, role, content))
        return True


def _context(route: str) -> dict:
    return {
        "question": "测试问题",
        "query_route": {"primary_type": route},
        "advisor_decision_output_required": True,
        "accounts": [
            {
                "slot_no": 1,
                "character_name": "执念莫有情",
                "snapshot_id": 47,
                "team_role": "队长/输出",
                "character": {"level": 109, "damage_stat": 1350},
            },
            {
                "slot_no": 2,
                "character_name": "龙V傲云0003",
                "snapshot_id": 48,
                "team_role": "输出",
                "character": {"level": 109},
            },
        ],
        "auxiliary_accounts": [
            {"slot_no": 5, "character_name": "曼歌引情ε", "team_role": "辅助/摆摊"}
        ],
        "advisor_decision_seed": {
            "stage": "109基础完善期",
            "core_issue": "最低主修和现有资源利用率限制当前效率",
            "priorities": [
                {
                    "project": "先补最低主修",
                    "reason": "当前确认修炼存在差距，先用储备金处理",
                    "trust_label": "A级｜当前确认事实直接支持",
                    "status": "ACTIONABLE",
                },
                {
                    "project": "激活已有开孔装备价值",
                    "reason": "先利用库存符石，再考虑新购",
                    "trust_label": "B级｜已审核攻略或规则共识支持",
                    "status": "ACTIONABLE",
                },
                {
                    "project": "补齐宝宝可比较资料",
                    "reason": "成长和价格样本未完整，不把未知当缺陷",
                    "trust_label": "A级｜当前确认事实直接支持",
                    "status": "ACTIONABLE",
                },
            ],
            "not_recommended": ["不要一次花完运营游戏币"],
            "evidence": ["snapshot_id:47", "document_id:DOC-109"],
            "explicit_budget_wan": 500 if route == "INVESTMENT_ANALYSIS" else None,
            "pet_investment_assessment": {
                "team_value": "需要比较当前主宠和团队职责"
            },
        },
        "equipment_candidate": {"slot": "武器", "damage_stat": 380},
        "equipment_baseline": {"conclusion": "候选属性处于可继续比较范围"},
        "price_records": [],
        "market_observations": [],
        "unconfirmed_data_gaps": ["候选价格", "部分宝宝成长"],
    }


class AISolutionGeneratorV1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.generator = AISolutionGenerator()

    def test_boss_mode_is_plan_not_database_dump(self) -> None:
        packet = self.generator.generate(
            question="我的五开下一步提升什么？",
            context=_context("TEAM_ANALYSIS"),
            model_response="snapshot_id:47 damage_stat=1350 rune_socket_count=4",
            mode=OUTPUT_MODE_BOSS,
        )
        for heading in (
            "【结论】", "【当前情况】", "【核心问题】", "【当前优先事项】",
            "【执行顺序】", "【预算/成本】", "【暂不建议】", "【需要补充资料】",
            "【队伍定位】", "【阶段规划】",
        ):
            self.assertIn(heading, packet.response)
        self.assertNotIn("snapshot_id", packet.response)
        self.assertNotIn("damage_stat", packet.response)
        self.assertNotIn("rune_socket_count", packet.response)
        self.assertGreaterEqual(len(packet.response), 300)
        self.assertLessEqual(len(packet.response), 1000)

    def test_detailed_and_expert_modes(self) -> None:
        detailed = self.generator.generate(
            question="详细分析我的五开",
            context=_context("TEAM_ANALYSIS"),
            model_response="snapshot_id:47 damage_stat=1350",
            mode=OUTPUT_MODE_DETAILED,
        )
        self.assertIn("【详细分析】", detailed.response)
        self.assertIn("依据等级", detailed.response)
        self.assertNotIn("snapshot_id", detailed.response)

        expert = self.generator.generate(
            question="专家数据",
            context=_context("TEAM_ANALYSIS"),
            model_response="snapshot_id:47 damage_stat=1350 rune_socket_count=4",
            mode=OUTPUT_MODE_EXPERT,
        )
        self.assertIn("【专家数据】", expert.response)
        self.assertIn("数据快照编号", expert.response)
        self.assertIn("伤害", expert.response)
        self.assertIn("开孔数量", expert.response)

    def test_equipment_template(self) -> None:
        context = _context("ACCOUNT")
        packet = self.generator.generate(
            question="分析我的装备还有哪些需要提升？",
            context=context,
            model_response="技术字段",
            mode=OUTPUT_MODE_BOSS,
        )
        for heading in (
            "【当前装备情况】", "【最大提升点】", "【符石调整方案】",
            "【灵饰调整方案】", "【购买建议】", "【风险提醒】",
        ):
            self.assertIn(heading, packet.response)

    def test_investment_template_has_budget_and_risk(self) -> None:
        packet = self.generator.generate(
            question="500万游戏币怎么投入？",
            context=_context("INVESTMENT_ANALYSIS"),
            model_response="技术字段",
            mode=OUTPUT_MODE_BOSS,
        )
        self.assertIn("【方案比较】", packet.response)
        self.assertIn("500万游戏币", packet.response)
        self.assertIn("风险", packet.response)

    def test_pet_template(self) -> None:
        packet = self.generator.generate(
            question="这个宝宝值得买吗？",
            context=_context("PET_DECISION"),
            model_response="技术字段",
            mode=OUTPUT_MODE_BOSS,
        )
        for heading in (
            "【当前宝宝情况】", "【是否值得培养】", "【技能方向】", "【投资优先级】",
        ):
            self.assertIn(heading, packet.response)

    def test_field_translation(self) -> None:
        translated = translate_field_names(
            "snapshot_id damage_stat spell_cultivation rune_socket_count"
        )
        self.assertEqual("数据快照编号 伤害 法修 开孔数量", translated)

    def test_service_wrapper_updates_display_history(self) -> None:
        service = object.__new__(AdvisorChatService)
        service.memory_manager = _MemoryStub()
        service._ask_internal = lambda *args, **kwargs: {
            "response": "snapshot_id:47 damage_stat=1350",
            "context": _context("TEAM_ANALYSIS"),
            "conversation_id": "conversation-1",
        }
        result = service.ask(1, "我的五开下一步提升什么？", output_mode="BOSS")
        self.assertEqual(AI_SOLUTION_GENERATOR_VERSION, result["solution_generator_version"])
        self.assertIn("【当前优先事项】", result["response"])
        self.assertTrue(result["solution_details"])
        self.assertEqual(1, len(service.memory_manager.replaced))
        self.assertEqual(result["response"], service.memory_manager.replaced[0][2])

    def test_safe_provider_fallback_remains_actionable_in_boss_mode(self) -> None:
        service = object.__new__(AdvisorChatService)
        service.memory_manager = _MemoryStub()
        fallback_context = _context("TEAM_ANALYSIS")
        fallback_context["accounts"][0].pop("team_role")
        fallback_context["accounts"][0]["role_position"] = "队长/物理输出"
        service._ask_internal = lambda *args, **kwargs: {
            "response": "模型正文未通过校验，已切换本地确定性建议。",
            "context": fallback_context,
            "conversation_id": "conversation-fallback",
            "blocked": False,
            "provider_blocked": True,
            "degraded": True,
        }
        result = service.ask(1, "分析我的五开下一步提升什么？", output_mode="BOSS")
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertIn("【当前优先事项】", result["response"])
        self.assertIn("提升建议1", result["response"])
        self.assertIn("队长/物理输出", result["response"])
        self.assertNotIn("当前资料不足，无法确定完整方案", result["response"])


if __name__ == "__main__":
    unittest.main()
