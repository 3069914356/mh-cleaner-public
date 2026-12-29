from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.advisor_decision import AdvisorDecisionEngine
from mh_growth_assistant.ai_advisor_context import (
    AI_ADVISOR_CONTEXT_VERSION,
    AIAdvisorContextService,
    format_daily_advisor_summary,
)
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter, StructuredAccountAPI
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.china_user_decision import ChinaUserDecisionProfile
from mh_growth_assistant.repository import GrowthRepository


class _DailyDecision:
    def __init__(self, accounts: GrowthRepository) -> None:
        self.accounts = accounts
        self.calls = 0
        self.knowledge_repository = _ModelDesignKnowledge()

    def build(self, group_id: int):
        self.calls += 1
        rows = self.accounts.list_accounts(group_id)
        advice = []
        for row in rows:
            if int(row["slot_no"]) == 5:
                advice.append(
                    {
                        "account_id": row["account_id"], "slot_no": 5,
                        "character_name": row["character_name"], "auxiliary": True,
                        "position": "摆摊和库存", "stage": "109资料确认期",
                        "advantages": ["变现辅助"], "shortfalls": [],
                    }
                )
                continue
            current = 5 if int(row["slot_no"]) == 2 else 9
            advice.append(
                {
                    "account_id": row["account_id"], "slot_no": row["slot_no"],
                    "character_name": row["character_name"], "auxiliary": False,
                    "position": row.get("role_position"), "stage": "109资料确认期",
                    "advantages": ["已有当前快照"],
                    "shortfalls": [f"攻修{current}低于当前核对线"],
                    "priority": "先核对修炼",
                    "cultivation": [
                        {
                            "label": "攻修", "current": current, "target": 10,
                            "priority": "高" if current == 5 else "中",
                            "stage_target": "109阶段核对线",
                        }
                    ],
                    "equipment": [], "pets": [], "evidence": [],
                }
            )
        return {
            "stage": "109资料确认期",
            "account_growth_advice": advice,
            "team_growth_advice": {
                "stage": "109资料确认期",
                "maximum_shortfall": {
                    "direction": "2号先补攻修",
                    "reason": "2号攻修5是当前已确认最低项",
                },
                "top_directions": [
                    {
                        "slot_no": 2,
                        "direction": "2号攻修5→10",
                        "reason": "当前确认事实直接支持",
                    }
                ],
                "stay_level_decision": "先完善109阶段，不自动推荐110/120",
                "data_health": {"score": 82},
            },
            "daily_inspection": {"risk_reminders": []},
        }


class _ModelDesignLibrary:
    @staticmethod
    def coverage():
        return {
            "library_type": "AI_MODEL_DESIGN_LIBRARY",
            "document_count": 6,
            "covered_categories": 7,
            "rule_reference_count": 120,
            "documents": [{"document_id": f"MODEL-DESIGN-{index}"} for index in range(1, 7)],
        }


class _ModelDesignKnowledge:
    model_design_library = _ModelDesignLibrary()

    @staticmethod
    def model_design_rules(modules, *, query="", limit=40):
        return [
            {
                "model_rule_reference_id": 1,
                "document_id": "MODEL-DESIGN-1",
                "document_name": "五开效率模型.docx",
                "version": "V1.0",
                "related_module": modules[0],
                "rule_type": "DESIGN_GUIDANCE",
                "rule_text": "优先处理影响五开整体效率的确认短板",
                "status": "APPROVED_REFERENCE",
                "executable": 0,
            }
        ]


class _GrowthRoute:
    def __init__(self) -> None:
        self.calls = 0

    def build(self, group_id: int):
        self.calls += 1
        return {
            "current_team_level": 109,
            "target_level": 129,
            "target_label": "用户长期目标129",
            "goal_source": "已确认战略目标",
            "one_month": ["先补确认短板"],
            "three_months": ["复核效率变化"],
            "long_term": ["满足条件后再评估129"],
            "focuses": ["补主修", "补齐主宠数字"],
            "source_documents": ["document_id:guide-109"],
            "source_signature": "route-fixture",
        }


class _InvestmentDashboard:
    @staticmethod
    def build(group_id: int):
        return {
            "total_value_yuan": None,
            "valued_accounts": 0,
            "recent_value_change_yuan": None,
            "cash_flow": {"game_coin_wan": 500},
            "warehouse_assets": {"recorded_count": 2},
            "investment_advice": "零人民币优先，保护运营游戏币",
            "data_health": {"score": 82, "pending_conflicts": 0, "stale_price_count": 0},
        }


class AIAdvisorV5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.behavior = UserBehaviorProfileService(self.analysis)
        self.group_id = self.accounts.create_group(
            {
                "group_name": "威海卫109五开", "server_name": "威海卫",
                "strategic_goal": "SELL_GROWTH",
            }
        )
        self.account_ids = {}
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": "龙V傲云0003" if slot == 2 else f"真实角色{slot}",
                    "sect": "天宫" if slot in {2, 3} else "普陀山",
                    "role_position": "摆摊专用·不参战" if slot == 5 else "参战",
                    # 兼容正式库旧值：5号类型仍可能是“参战账号”，但明确定位不参战。
                    "account_type": "参战账号",
                    "status": "ACTIVE",
                },
            )
            self.account_ids[slot] = account_id
            sections = {
                "character": {"level": 109, "speed": 520 + slot},
                "resources": {"game_coin_wan": 500 if slot == 1 else 0},
            }
            if slot != 5:
                sections.update(
                    {
                        "equipment": [
                            {
                                "slot": "武器", "item_level": 100,
                                "damage_stat": 320 + slot, "gem_level": 7,
                            }
                        ],
                        "pets": [
                            {
                                "pet_name": f"{slot}号任务宠", "pet_level": 119,
                                "growth": 1.23, "attack_qualification": 1450,
                                "skill_count": 5,
                            }
                        ],
                        "cultivation": {"attack_cultivation": 5 if slot == 2 else 9},
                    }
                )
            self.accounts.save_sections_snapshot(account_id, sections)

        daily = _DailyDecision(self.accounts)
        route = _GrowthRoute()
        self.daily = daily
        self.route = route
        self.service = AIAdvisorContextService(
            self.accounts,
            StructuredAccountAPI(self.accounts),
            daily,
            self.behavior,
            growth_route_planner=route,
            investment_dashboard_service=_InvestmentDashboard(),
            china_user_decision_profile=ChinaUserDecisionProfile(),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_unified_context_reuses_all_existing_advisor_modules(self) -> None:
        context = self.service.build(
            self.group_id,
            question="分析我的五开下一步提升什么？",
            route_type="TEAM_ANALYSIS",
        )
        self.assertEqual(AI_ADVISOR_CONTEXT_VERSION, context["context_type"])
        self.assertEqual(5, context["account_facts"]["combat_account_count"])
        self.assertEqual(1, context["account_facts"]["auxiliary_account_count"])
        self.assertEqual(6, len(context["account_facts"]["snapshot_ids"]))
        self.assertEqual("109资料确认期", context["current_growth_stage"])
        self.assertIn("2号攻修5", context["maximum_shortfall"])
        modules = {row["module"] for row in context["module_trace"] if row["called"]}
        self.assertTrue(
            {
                "AI大脑稳定性P0", "中国用户决策思维层", "账号价值分析模型",
                "装备投资分析模型", "召唤兽投资分析模型", "五开效率分析模型",
                "AI主动成长管理模型", "用户行为画像系统",
            }.issubset(modules)
        )
        self.assertTrue(context["safety_policy"]["read_only"])
        self.assertFalse(context["safety_policy"]["facts_mutated"])
        self.assertEqual(6, context["model_design_library"]["document_count"])
        self.assertEqual(1, len(context["model_design_library"]["rules"]))
        self.assertIn(
            "AI_MODEL_DESIGN_LIBRARY",
            {row["module"] for row in context["module_trace"]},
        )
        summary = format_daily_advisor_summary(context)
        for heading in ("【今日账号状态】", "【当前最大问题】", "【今日建议】", "【暂不建议】", "【重要提醒】"):
            self.assertIn(heading, summary)

    def test_daily_summary_keeps_account_name_and_removes_duplicate_reason(self) -> None:
        summary = format_daily_advisor_summary(
            {
                "daily_advisor_summary": {
                    "current_max_issue": "2号 龙V傲云0003：人物攻修当前5，阶段核对线8",
                    "recommendations": [
                        {
                            "account_slot": 2,
                            "account_name": "龙V傲云0003",
                            "project": "人物攻修当前5，阶段核对线8",
                            "reason": "人物攻修当前5，阶段核对线8",
                        },
                        {
                            "account_slot": 1,
                            "account_name": "执念莫有情",
                            "project": "资料缺失：气血、防御、速度",
                            "reason": "只补关键缺失字段",
                        },
                    ],
                }
            }
        )
        self.assertIn("1. 2号 龙V傲云0003：人物攻修当前5，阶段核对线8", summary)
        self.assertIn("2. 1号 执念莫有情：资料缺失：气血、防御、速度", summary)
        self.assertEqual(2, summary.count("人物攻修当前5，阶段核对线8"))
        self.assertNotIn("人物攻修当前5，阶段核对线8｜人物攻修当前5", summary)

    def test_daily_signature_cache_and_fact_change_invalidation(self) -> None:
        first = self.service.build(self.group_id)
        second = self.service.build(self.group_id)
        self.assertFalse(first["cache"]["daily_cache_hit"])
        self.assertTrue(second["cache"]["daily_cache_hit"])
        self.assertEqual(1, self.daily.calls)
        current = self.accounts.get_latest_snapshot(self.account_ids[2])
        character = dict(current.get("character") or {})
        character["speed"] = 666
        self.accounts.save_sections_snapshot(self.account_ids[2], {"character": character})
        third = self.service.build(self.group_id)
        self.assertFalse(third["cache"]["daily_cache_hit"])
        self.assertNotEqual(first["source_signature"], third["source_signature"])
        self.assertEqual(2, self.daily.calls)

    def test_confirmed_profile_is_loaded_but_never_changes_facts(self) -> None:
        candidates = []
        for message_id in range(1, 4):
            candidates = self.behavior.observe_message(
                self.group_id,
                "我希望低成本性价比方案，不投入人民币",
                conversation_id="v5-test",
                message_id=message_id,
            )
        profile = next(row for row in candidates if row["category"] == "INVESTMENT_STYLE")
        self.behavior.confirm(profile["profile_id"])
        snapshot_before = self.accounts.get_latest_snapshot(self.account_ids[2])["snapshot_id"]
        context = self.service.build(
            self.group_id,
            question="500万游戏币怎么投入？",
            route_type="INVESTMENT_ANALYSIS",
        )
        self.assertEqual(1, context["confirmed_user_profile"]["profile_count"])
        self.assertEqual(
            "只影响建议排序、表达方式和提醒优先级",
            context["safety_policy"]["profile_scope"],
        )
        self.assertEqual(
            snapshot_before,
            self.accounts.get_latest_snapshot(self.account_ids[2])["snapshot_id"],
        )

    def test_query_router_separates_equipment_pet_and_investment(self) -> None:
        router = QueryRouter()
        self.assertEqual("TEAM_ANALYSIS", router.route("我的五开下一步提升什么？").primary_type)
        self.assertEqual("INVESTMENT_ANALYSIS", router.route("500万游戏币怎么投入？").primary_type)
        self.assertEqual("EQUIPMENT_DECISION", router.route("这个装备适合买哪个号？").primary_type)
        self.assertEqual("PET_DECISION", router.route("这个宝宝值得买吗？").primary_type)

    def test_decision_renderer_has_v5_contract_and_model_trace(self) -> None:
        decision = AdvisorDecisionEngine().build(
            route_type="PET_DECISION",
            question="这个宝宝值得买吗？",
            account_facts=[{"snapshot_id": 1}],
            guide_rules={},
            investment_records=[],
            task_rules={},
            confirmed_formulas=[],
            draft={
                "stage": "109资料确认期",
                "core_issue": "价格样本不足",
                "priorities": [
                    {"project": "先核对成长与资质", "reason": "当前数字不完整"}
                ],
                "not_recommended": ["暂不精准估价"],
                "evidence": ["snapshot_id:1"],
                "module_trace": [
                    {"module": "召唤兽投资分析模型", "called": True}
                ],
                "pet_investment_assessment": {
                    "market_value": "样本不足，无法确定",
                    "team_value": "需与当前主宠比较",
                },
            },
        )
        response = AdvisorDecisionEngine.render(decision)
        for heading in (
            "【结论】", "【当前情况】", "【核心问题】", "【当前优先事项】",
            "【暂不建议】", "【风险提醒】", "【依据】", "【市场价值】",
            "【五开价值】", "【账号适配】",
        ):
            self.assertIn(heading, response)
        self.assertIn("召唤兽投资分析模型", response)


if __name__ == "__main__":
    unittest.main()
