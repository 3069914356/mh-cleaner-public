from __future__ import annotations

import unittest

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_solution_generator import (
    BOSS_FORBIDDEN_FIELDS,
    OUTPUT_MODE_BOSS,
    AISolutionGenerator,
)
from mh_growth_assistant.architecture_v1 import QueryRouter


class _CacheMemoryStub:
    def __init__(self) -> None:
        self.saved: dict | None = None

    def replace_latest_message_content(self, *args, **kwargs):
        return True

    def response_cache_key(self, *args, **kwargs):
        return "v12-cache-key"

    def save_cached_response(
        self, cache_key, group_id, question_type, question, source_signature,
        response, context_summary, prompt_chars,
    ):
        self.saved = {
            "cache_key": cache_key,
            "response": response,
            "context_summary": dict(context_summary),
        }


def _equipment_context() -> dict:
    return {
        "query_route": {
            "primary_type": "EQUIPMENT_DECISION",
            "analysis_modes": ["AI_SOLUTION_GENERATOR"],
        },
        "advisor_decision_output_required": True,
        "accounts": [
            {
                "slot_no": 1,
                "character_name": "执念莫有情",
                "team_role": "队长/输出",
                "snapshot_id": 47,
                "character": {"level": 109, "damage_stat": 1350},
                "equipment": [
                    {
                        "slot": "鞋子",
                        "item_name": "测试鞋子",
                        "item_level": 100,
                        "rune_socket_count": 4,
                    }
                ],
            }
        ],
        "advisor_decision_seed": {
            "stage": "109基础完善期",
            "core_issue": "snapshot_id:47 的 rune_socket_count 尚未完成组合核对",
            "priorities": [
                {
                    "project": "核对 damage_stat 与符石用途",
                    "reason": "先确认 rune_socket_count 和门派组合，再购买",
                    "trust_label": "A级｜当前确认事实直接支持",
                },
                {
                    "project": "检查灵饰错配",
                    "reason": "先跨号调整，再考虑购买",
                    "trust_label": "B级｜已审核攻略支持",
                },
                {
                    "project": "补充候选价格",
                    "reason": "没有可靠价格不下购买结论",
                    "trust_label": "A级｜价格证据要求",
                },
            ],
            "not_recommended": ["暂不一次性更换全部装备"],
            "evidence": ["snapshot_id:47", "document_id:DOC-109"],
        },
        "equipment_baseline": {
            "conclusion": "snapshot_id:47 item_level=100 rune_socket_count=4"
        },
        "price_records": [],
        "market_observations": [],
    }


class QueryRouteV12Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.router = QueryRouter()

    def test_rune_optimization_routes_to_equipment_decision(self) -> None:
        route = self.router.route("我的符石组合还没有真正配好，详细分析一下。")
        self.assertEqual("EQUIPMENT_DECISION", route.primary_type)
        self.assertIn("AI_SOLUTION_GENERATOR", route.analysis_modes)

    def test_other_solution_intents_use_existing_decision_routes(self) -> None:
        cases = {
            "我的灵饰怎么调整？": "EQUIPMENT_DECISION",
            "这个宝宝怎么配技能？": "PET_DECISION",
            "我的五开下一步提升什么？": "TEAM_ANALYSIS",
            "500万游戏币怎么投资？": "INVESTMENT_ANALYSIS",
            "仓库资源怎么最大化利用？": "INVESTMENT_ANALYSIS",
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(expected, self.router.route(question).primary_type)

    def test_pure_knowledge_query_is_unchanged(self) -> None:
        self.assertEqual(
            "KNOWLEDGE_QUERY",
            self.router.route("梦幻西游高级必杀技能效果是什么？").primary_type,
        )


class SolutionOutputV12Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.generator = AISolutionGenerator()

    def test_boss_equipment_answer_is_filtered_plan(self) -> None:
        packet = self.generator.generate(
            question="我的符石组合还没有真正配好，详细分析一下。",
            context=_equipment_context(),
            model_response=(
                "snapshot_id:47 item_level=100 damage_stat=380 "
                "rune_socket_count=4 spell_cultivation=8 document_id:DOC-109"
            ),
            mode=OUTPUT_MODE_BOSS,
        )
        for heading in (
            "【结论】", "【当前装备情况】", "【最大提升点】",
            "【符石调整方案】", "【灵饰调整方案】", "【购买建议】",
            "【执行顺序】", "【风险提醒】",
        ):
            self.assertIn(heading, packet.response)
        for field in BOSS_FORBIDDEN_FIELDS:
            self.assertNotIn(field, packet.response)
        self.assertTrue(packet.details)

    def test_partial_answer_is_short_and_does_not_dump_known_facts(self) -> None:
        context = _equipment_context()
        context["_solution_partial"] = True
        context["unconfirmed_data_gaps"] = [
            "当前符石组合",
            "灵饰属性",
            "可靠价格样本",
        ]
        packet = self.generator.generate(
            question="这个账号装备资料不完整，怎么优化？",
            context=context,
            model_response="snapshot_id:47 damage_stat=380 document_id:DOC-109",
            mode=OUTPUT_MODE_BOSS,
        )
        self.assertEqual(
            ["【当前判断】", "【缺少资料】", "【补充后】"],
            [line for line in packet.response.splitlines() if line.startswith("【")],
        )
        self.assertNotIn("执念莫有情", packet.response)
        self.assertNotIn("snapshot_id", packet.response)
        self.assertLess(len(packet.response), 360)

    def test_fact_lookup_does_not_turn_into_solution(self) -> None:
        context = _equipment_context()
        context["fact_lookup_only"] = True
        self.assertFalse(self.generator.supports(context))

    def test_plain_equipment_fit_does_not_require_a_damage_formula(self) -> None:
        context = _equipment_context()
        context["question"] = "这把100级武器适合买给哪个号？"
        context["formula_database"] = {
            "available": True,
            "confirmed_formulas": [],
            "calculation_previews": [],
        }
        gaps = AdvisorChatService._context_gaps(context, "装备分析")
        self.assertNotIn("已审核的对应游戏公式（公式候选需先审核）", gaps)

        context["question"] = "请计算这把武器能提升多少总伤？"
        gaps = AdvisorChatService._context_gaps(context, "装备分析")
        self.assertIn("已审核的对应游戏公式（公式候选需先审核）", gaps)

    def test_visible_filtered_answer_is_the_cached_answer(self) -> None:
        memory = _CacheMemoryStub()
        service = object.__new__(AdvisorChatService)
        service.memory_manager = memory
        service.query_router = QueryRouter()
        context = _equipment_context()
        context["memory_stats"] = {"source_signature": "source-v12"}
        service._ask_internal = lambda *args, **kwargs: {
            "question_type": "装备分析",
            "response": "snapshot_id:47 damage_stat=380",
            "context": context,
            "conversation_id": "conversation-v12",
            "analysis_debug": {"route": "EQUIPMENT_DECISION"},
            "prompt_chars": 100,
        }
        first = service.ask(
            1,
            "我的符石组合还没有真正配好，详细分析一下。",
            output_mode=OUTPUT_MODE_BOSS,
        )
        self.assertIsNotNone(memory.saved)
        self.assertEqual(first["response"], memory.saved["response"])
        self.assertNotIn("snapshot_id", memory.saved["response"])

        cached_summary = memory.saved["context_summary"]
        service._ask_internal = lambda *args, **kwargs: {
            "question_type": "装备分析",
            "response": memory.saved["response"],
            "context": cached_summary,
            "conversation_id": "conversation-v12",
            "cache_hit": True,
        }
        second = service.ask(
            1,
            "我的符石组合还没有真正配好，详细分析一下。",
            output_mode=OUTPUT_MODE_BOSS,
        )
        self.assertTrue(second["cache_hit"])
        self.assertEqual(first["response"], second["response"])
        self.assertNotIn("snapshot_id", second["response"])


if __name__ == "__main__":
    unittest.main()
