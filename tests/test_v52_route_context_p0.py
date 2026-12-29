from __future__ import annotations

import json
import unittest

from mh_growth_assistant.advisor_chat import (
    AdvisorChatService,
    TEAM_ANALYSIS_CONTEXT_MAX_CHARS,
)
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.model_router import AIModelRouter


class _Knowledge:
    @staticmethod
    def search_knowledge(query: str, limit: int = 8):
        return [
            {
                "document_id": "DOC-V7-EXACT",
                "document_title": "梦幻西游109五开-终极方案V7（交叉验证修正版）",
                "file_name": "梦幻西游109五开-终极方案V7（交叉验证修正版）.docx",
                "category": "成长规划",
                "snippet": (
                    "核心目标：109阶段先补修炼、装备、宝宝与现金流。\n"
                    "前置要求：逐号核对装备、灵饰、召唤兽和人物修炼。\n"
                    "风险：没有当前价格样本时不得直接执行采购预算。"
                ),
            }
        ]


class V52RouteContextP0Tests(unittest.TestCase):
    def test_exact_p0_routes_and_composite_modes(self) -> None:
        router = QueryRouter()
        v7 = router.route("我的109五开适合执行终极方案V7吗？")
        self.assertEqual("TEAM_ANALYSIS", v7.primary_type)
        self.assertIn("DOCUMENT_ADAPTATION_ANALYSIS", v7.analysis_modes)
        self.assertIn("document_requirements", v7.required_sources)

        priority = router.route("哪个账号最需要优先提升？")
        self.assertEqual("TEAM_ANALYSIS", priority.primary_type)
        self.assertIn("MULTI_ACCOUNT_PRIORITY", priority.analysis_modes)

        warehouse = router.route("仓库里面哪些资源可以利用？")
        self.assertEqual("INVESTMENT_ANALYSIS", warehouse.primary_type)
        self.assertIn("ASSET_REFERENCE", warehouse.analysis_modes)
        self.assertIn("warehouse_assets", warehouse.required_sources)
        self.assertIn("price_samples", warehouse.required_sources)

    def test_document_adaptation_extracts_requirements_not_full_document(self) -> None:
        service = AdvisorChatService.__new__(AdvisorChatService)
        service.knowledge_repository = _Knowledge()
        context, guides = service._document_adaptation_context(
            "我的109五开适合执行终极方案V7吗？", []
        )
        self.assertEqual("DOCUMENT_ADAPTATION_ANALYSIS", context["mode"])
        self.assertFalse(context["full_document_sent"])
        self.assertEqual(["DOC-V7-EXACT"], context["matched_document_ids"])
        self.assertGreater(context["documents"][0]["requirement_count"], 0)
        self.assertEqual("DOC-V7-EXACT", guides[0]["document_id"])

    def test_warehouse_asset_reference_filters_current_assets(self) -> None:
        rows = AdvisorChatService._compact_asset_reference(
            [
                {
                    "asset_id": "current", "combat_status": "CURRENT",
                    "asset_category": "CHARACTER_EQUIPMENT",
                },
                {
                    "asset_id": "stored", "combat_status": "STORAGE",
                    "asset_category": "CHARACTER_EQUIPMENT", "slot_code": "武器",
                    "canonical_name": "备用武器",
                    "indexed_attributes": {"item_level": 100, "damage_stat": 380},
                },
            ]
        )
        self.assertEqual(1, len(rows))
        self.assertEqual("stored", rows[0]["asset_id"])
        self.assertEqual(380, rows[0]["attributes"]["damage_stat"])

    def test_compact_team_payload_is_bounded_and_keeps_all_roles(self) -> None:
        accounts = []
        for slot in (1, 2, 3, 4, 6):
            accounts.append(
                {
                    "account_id": slot, "slot_no": slot,
                    "character_name": f"角色{slot}", "sect": "测试门派",
                    "role_position": "参战", "snapshot_id": 80 + slot,
                    "character": {"level": 109, "speed": 500 + slot},
                    "cultivation": {"attack_cultivation": slot},
                    "equipment": [{"slot": "武器", "damage_stat": 300 + slot}],
                    "pets": [{"pet_name": "任务宠", "skill_count": 5}],
                    "resources": {"inventory_summary": "资料" * 200},
                }
            )
        context = {
            "question": "我的109五开适合执行终极方案V7吗？",
            "query_route": QueryRouter().route(
                "我的109五开适合执行终极方案V7吗？"
            ).as_dict(),
            "accounts": accounts,
            "auxiliary_accounts": [
                {
                    "account_id": 5, "slot_no": 5, "character_name": "辅助5",
                    "snapshot_id": 85, "account_type": "辅助账号",
                }
            ],
            "all_snapshot_ids": [81, 82, 83, 84, 86, 85],
            "document_adaptation": {
                "mode": "DOCUMENT_ADAPTATION_ANALYSIS",
                "requirements_first": True,
                "documents": [
                    {
                        "document_id": "DOC-V7-EXACT", "title": "终极方案V7",
                        "requirements": ["必须核对装备和修炼" * 20 for _ in range(20)],
                    }
                ],
            },
            "guide_decision": {
                "guide_count": 20,
                "consensus": [
                    {"concept": "修炼", "representative_view": "先补修炼" * 100}
                    for _ in range(10)
                ],
                "source_documents": [
                    {"document_id": f"DOC-{index}", "title": "攻略" * 100}
                    for index in range(10)
                ],
            },
            "advisor_decision_seed": {
                "stage": "109阶段", "core_issue": "修炼",
                "priorities": [{"project": "先补修炼", "reason": "事实支持"}],
            },
            "asset_reference": {"requested": False, "items": []},
            "fact_priority_policy": "当前事实优先",
        }
        payload = AdvisorChatService._build_team_analysis_context(context)
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        self.assertLessEqual(len(serialized), TEAM_ANALYSIS_CONTEXT_MAX_CHARS)
        self.assertEqual([1, 2, 3, 4, 6], [row["slot_no"] for row in payload["combat_accounts"]])
        self.assertEqual(5, payload["auxiliary_accounts"][0]["slot_no"])
        self.assertEqual(
            "DOCUMENT_ADAPTATION_ANALYSIS",
            payload["document_adaptation"]["mode"],
        )

    def test_document_analysis_is_complex_for_model_router(self) -> None:
        complexity, _reason = AIModelRouter().classify_complexity(
            "分析V7方案适配",
            {"primary_type": "DOCUMENT_ADAPTATION_ANALYSIS", "planner_required": True},
        )
        self.assertEqual("COMPLEX", complexity)


if __name__ == "__main__":
    unittest.main()
