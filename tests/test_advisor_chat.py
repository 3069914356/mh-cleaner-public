from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.advisor_chat import (
    AdvisorChatService,
    _normalize_safe_response_structure,
    classify_question,
)
from mh_growth_assistant.ai_provider import ModelContentUnavailableError
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.repository import GrowthRepository


class FakeKnowledgeRepository:
    def __init__(self):
        self.module_calls = []

    def search_knowledge(self, query: str, *, limit=8, **_kwargs):
        return [
            {
                "document_id": "DOC-GUIDE-1",
                "document_title": "109五开装备提升攻略",
                "category": "装备提升",
                "tags": "109 五开 装备",
                "location": "正文第18行",
                "snippet": "装备提升应先核对当前短板。",
            }
        ][:limit]

    def search_personal(self, *_args, **_kwargs):
        return [
            {
                "personal_document_id": 1,
                "file_name": "DeepSeek历史方案.md",
                "source_type": "AI历史方案",
                "content_type": "历史AI分析方案",
                "reference_only": True,
                "reference_role": "reference_only",
                "source": "DeepSeek",
                "snippet": "旧方案建议先更换装备。",
            }
        ]

    def list_personal_by_module(self, module_key, query="", **_kwargs):
        self.module_calls.append((module_key, query))
        return [
            {
                "personal_document_id": 20,
                "file_name": "符石系统全解.md",
                "document_title": "符石系统全解",
                "source_type": "玩家攻略",
                "content_type": "用户个人备注",
                "module_keys": ["EQUIPMENT", "GAME_RULES"],
                "knowledge_status": "CURRENT_REFERENCE",
                "reference_only": True,
                "reference_role": "REFERENCE_ONLY",
                "source": "其他AI知识库同步",
                "source_position": "第12行",
                "snippet": "符石组合必须核对装备孔位和当前角色定位。",
            }
        ]


class FakeModelClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = []

    def chat(self, profile, api_key, messages):
        self.calls.append({"profile": profile, "api_key": api_key, "messages": messages})
        return {
            "content": self.response,
            "response_model": "mock-actual-model",
            "usage": {"total_tokens": 100},
        }


class FakeGuideDecisionEngine:
    def analyze_question(self, group_id: int, question: str, *, limit: int = 10):
        return {
            "topic": "109五开路线",
            "guide_count": 3,
            "consensus": [{
                "concept": "修炼", "source_count": 3,
                "representative_view": "多篇攻略建议先核对修炼短板",
            }],
            "disputes": [{
                "concept": "装备", "view_a": "先补装备", "view_b": "先补修炼",
                "source_count": 2,
            }],
            "source_documents": [{
                "document_key": "legacy:DOC-GUIDE-2", "document_id": "DOC-GUIDE-2",
                "title": "109五开修炼综合攻略", "topic": "修炼养成",
                "trust_level": "B", "published_at": "2026-08-01",
                "retrieval_summary": "先核对装备底板，再比较修炼投入。",
            }],
            "fact_layer": {"snapshot_ids": []},
            "knowledge_layer": {"guide_count": 3},
            "analysis_layer": {"confirmed_gaps": []},
            "recommendation_layer": ["结合当前快照后再决定"],
            "cache_hit": False,
        }


class EmptyThenContentClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = []

    def chat(self, profile, api_key, messages, on_delta=None):
        self.calls.append({"profile": dict(profile), "messages": list(messages)})
        if len(self.calls) == 1:
            raise ModelContentUnavailableError(
                "模型流式响应没有可用文字",
                finish_reason="length",
                usage={"prompt_tokens": 8200, "completion_tokens": 4000, "total_tokens": 12200},
                reasoning_chars=12000,
                response_model=str(profile.get("model_name") or ""),
                streamed=on_delta is not None,
            )
        return {
            "content": self.response,
            "response_model": str(profile.get("model_name") or ""),
            "usage": {"prompt_tokens": 3600, "completion_tokens": 900, "total_tokens": 4500},
        }


class AlwaysEmptyClient:
    def __init__(self):
        self.calls = []

    def chat(self, profile, api_key, messages, on_delta=None):
        self.calls.append({"profile": dict(profile), "messages": list(messages)})
        raise ModelContentUnavailableError(
            "模型没有可用文字",
            finish_reason="length",
            usage={"prompt_tokens": 3500, "completion_tokens": 4000, "total_tokens": 7500},
            reasoning_chars=8000,
            response_model=str(profile.get("model_name") or ""),
            streamed=on_delta is not None,
        )


class ConnectionFailClient:
    def __init__(self):
        self.calls = 0

    def chat(self, profile, api_key, messages, on_delta=None):
        self.calls += 1
        raise RuntimeError("simulated connection reset")


class FailPrimaryThenBackupClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = []

    def chat(self, profile, api_key, messages, on_delta=None):
        model_id = str(profile.get("model_name") or "")
        self.calls.append(model_id)
        if model_id == "deepseek-v4-pro":
            raise RuntimeError("simulated primary timeout")
        return {
            "content": self.response,
            "response_model": model_id,
            "response_provider": "DeepSeek",
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }


def valid_answer(snapshot_id: int, *, price_ids: tuple[int, ...] = ()) -> str:
    price_evidence = "、".join(f"price_record_id:{value}" for value in price_ids)
    return (
        "【结论】\n先核对当前短板，再决定是否购买。\n\n"
        f"【依据】\n【已知事实】\nsnapshot_id:{snapshot_id}、document_id:DOC-GUIDE-1"
        + (f"、{price_evidence}" if price_evidence else "")
        + "\n\n【分析】\n【分析推测】\n当前结论只使用本地确认资料。\n\n"
        "【风险】\n历史样本会随服务器和时间波动。\n\n"
        "【建议】\n【建议方案】\n先比较多个方案，确认后再执行。"
    )


def valid_team_answer(snapshot_ids: dict[int, int]) -> str:
    evidence = "、".join(
        f"snapshot_id:{snapshot_ids[slot]}" for slot in (1, 2, 3, 4, 6, 5)
    )
    return (
        "【结论】\n## 五开整体\n当前处于109数据化养号阶段，下一步先补确认短板。\n\n"
        f"【依据】\n【已知事实】\n{evidence}、document_id:DOC-GUIDE-1\n\n"
        "【分析】\n【分析推测】\n"
        "## 1号\n按当前快照核对装备、宝宝和修炼。\n"
        "## 2号\n按当前快照核对装备、宝宝和修炼。\n"
        "## 3号\n按当前快照核对装备、宝宝和修炼。\n"
        "## 4号\n按当前快照核对装备、宝宝和修炼。\n"
        "## 6号\n按当前快照核对装备、宝宝和修炼。\n"
        "## 5号\n只分析摆摊、仓库、市场和变现，不做战斗培养建议。\n\n"
        "【风险】\n未记录字段不作推测；攻略规则不能覆盖当前事实。\n\n"
        "【建议】\n【建议方案】\n按当前结构化短板排序，确认数据后再投入游戏币。\n"
        "方案A：零人民币方案，先用储备金和现有资源补低成本缺口。\n"
        "方案B：低成本游戏币投入方案，保护日常运营现金流。\n"
        "方案C：高投入方案，当前暂缓，不默认使用人民币。\n"
        "【资金来源】优先储备金、仓库可变现资源和日常游戏币产出。\n"
        "【游戏币成本】当前可用游戏币未记录，无法确定具体投入。\n"
        "【提升效果】只确认能够补齐已记录短板，不预测无依据收益。\n"
        "【周期】当前日常产出未记录，无法确定完成周期。\n"
        "【替代方案】先补资料或使用现有资源，避免占用运营资金。\n"
        "【回本逻辑】以效率和未来账号出售价值为目标，未记录数据不估算回本。"
    )


class AdvisorChatServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.knowledge = FakeKnowledgeRepository()
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.snapshot_ids = {}
        for slot in range(1, 7):
            account_type = "辅助账号" if slot == 5 else "参战账号"
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"真实角色{slot}",
                    "sect": "普陀山" if slot != 2 else "天宫",
                    "account_type": account_type,
                    "role_position": "摆摊专用·不参战" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            sections = {
                "character": {"level": 109, "speed": 600 + slot},
                "resources": {"inventory_summary": "摆摊仓库" if slot == 5 else "日常资源"},
            }
            if slot != 5:
                sections.update(
                    {
                        "equipment": [{"slot": "鞋子", "item_name": "速度鞋"}],
                        "pets": [{"pet_name": "任务宠", "skills_summary": "任务技能"}],
                        "cultivation": {"spell_cultivation": 10},
                    }
                )
            saved = self.accounts.save_sections_snapshot(account_id, sections)
            self.snapshot_ids[slot] = int(saved["snapshot_id"])

        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-model",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 2000,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"

    def tearDown(self):
        self.temp.cleanup()

    def _service(self, response: str):
        client = FakeModelClient(response)
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
        )
        return service, client

    def _enable_v4_auto_models(self):
        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "model_profile_id": 1,
            "current_version_id": 1,
            "profile_name": "DeepSeek V4",
            "provider_name": "DeepSeek",
            "model_name": "deepseek-v4-flash",
            "api_base_url": "https://api.deepseek.com",
            "temperature": 0.1,
            "max_output_tokens": 4000,
            "timeout_seconds": 90,
            "retry_count": 0,
            "reasoning_effort": "high",
            "thinking_mode": "enabled",
            "extra_parameters": {},
        }
        self.analysis.list_available_models = lambda: [
            {
                "model_profile_id": 1,
                "model_id": "deepseek-v4-flash",
                "model_name": "DeepSeek V4 Flash",
                "model_type": "FAST",
                "capability_tags": ["chat", "fast"],
                "is_available": True,
            },
            {
                "model_profile_id": 1,
                "model_id": "deepseek-v4-pro",
                "model_name": "DeepSeek V4 PRO",
                "model_type": "REASONING",
                "capability_tags": ["chat", "reasoning"],
                "is_available": True,
            },
        ]
        self.analysis.get_model_routing_settings = lambda: {
            "selection_mode": "MANUAL",
            "manual_model_profile_id": 1,
            "manual_model_id": "deepseek-v4-flash",
        }

    def _p2_decision_result(self, question: str):
        client = AlwaysEmptyClient()
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(self.group_id, question)
        response = result["response"]
        for heading in (
            "【当前阶段】", "【核心问题】", "【当前优先事项】",
            "【暂不建议】", "【依据】",
        ):
            self.assertIn(heading, response)
        priority = response.split("【当前优先事项】", 1)[1].split("【暂不建议】", 1)[0]
        self.assertGreaterEqual(
            priority.count("资料补充") + priority.count("提升建议"), 3
        )
        self.assertGreaterEqual(priority.count("原因："), 3)
        self.assertNotIn("模型流式响应没有可用文字", response)
        return result, client

    def test_p2_team_analysis_outputs_action_priorities(self):
        result, _client = self._p2_decision_result("分析我的五开下一步提升什么？")
        self.assertEqual("TEAM_ANALYSIS", result["analysis_debug"]["route"])
        self.assertIn("游戏币", result["response"])

    def test_p2_provider_connection_failure_uses_local_advisor_rules(self):
        client = ConnectionFailClient()
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(self.group_id, "分析我的五开下一步提升什么？")
        self.assertTrue(result["degraded"])
        self.assertEqual(1, client.calls)
        self.assertIn("【当前优先事项】", result["response"])
        self.assertGreaterEqual(
            result["response"].count("资料补充")
            + result["response"].count("提升建议"),
            3,
        )

    def test_v6_primary_model_failure_switches_to_backup_and_records_event(self):
        self._enable_v4_auto_models()
        client = FailPrimaryThenBackupClient(valid_team_answer(self.snapshot_ids))
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(self.group_id, "分析我的五开下一步提升什么？")
        self.assertEqual("deepseek-v4-pro", result["requested_model"])
        self.assertEqual("deepseek-v4-flash", result["actual_model"])
        self.assertTrue(result["model_failover"]["used"])
        self.assertEqual(
            ["deepseek-v4-pro", "deepseek-v4-flash"], client.calls[:2]
        )
        events = self.analysis.list_model_failovers(limit=10)
        self.assertEqual(1, len(events))
        self.assertEqual(1, events[0]["fallback_success"])

    def test_p2_single_account_advice_outputs_priority(self):
        result, _client = self._p2_decision_result("真实角色2下一步提升什么？")
        self.assertEqual("ACCOUNT", result["analysis_debug"]["route"])
        self.assertIn("修", result["response"])

    def test_p2_activity_recommendation_has_distinct_route(self):
        result, _client = self._p2_decision_result("哪些任务适合我现在做？")
        self.assertEqual("ACTIVITY_RECOMMENDATION", result["analysis_debug"]["route"])
        self.assertIn("【活动与副本规划】", result["response"])

    def test_p2_budget_investment_has_distinct_route_and_comparison(self):
        result, _client = self._p2_decision_result("500万游戏币怎么投入？")
        self.assertEqual("INVESTMENT_ANALYSIS", result["analysis_debug"]["route"])
        self.assertIn("修炼", result["response"])
        self.assertIn("装备", result["response"])
        self.assertIn("宝宝", result["response"])
        self.assertIn("500万游戏币为可用上限", result["response"])

    def test_p2_equipment_decision_has_distinct_route(self):
        result, _client = self._p2_decision_result("这个装备适合买哪个号？")
        self.assertEqual("EQUIPMENT_DECISION", result["analysis_debug"]["route"])
        self.assertIn("候选装备数字", result["response"])

    def test_p3_team_output_has_max_shortfall_and_confidence_grades(self):
        result, _client = self._p2_decision_result("分析我的五开下一步提升什么？")
        self.assertIn("【最大短板】", result["response"])
        self.assertIn("【当前优先事项】", result["response"])
        self.assertGreaterEqual(result["response"].count("建议可靠程度："), 3)
        self.assertIn("ADVISOR_DECISION_ENGINE_P3", result["response"])

    def test_p3_account_output_has_role_advantage_shortfall_and_next_step(self):
        result, _client = self._p2_decision_result("真实角色2下一步提升什么？")
        for heading in ("【角色定位】", "【当前优势】", "【最大短板】", "【下一步建议】"):
            self.assertIn(heading, result["response"])

    def test_p3_activity_output_has_recommended_and_rejected_sections(self):
        result, _client = self._p2_decision_result("哪些任务适合我现在做？")
        for heading in ("【建议参加】", "【适合原因】", "【不推荐任务】"):
            self.assertIn(heading, result["response"])

    def test_p3_investment_output_compares_three_categories(self):
        result, _client = self._p2_decision_result("500万游戏币怎么投入？")
        self.assertIn("【投资比较】", result["response"])
        for category in ("修炼：", "装备：", "宝宝："):
            self.assertIn(category, result["response"])

    def test_p3_equipment_output_has_recommendation_contract(self):
        result, _client = self._p2_decision_result("这个装备适合买哪个号？")
        for heading in ("【推荐角色】", "【推荐原因】", "【不推荐角色】"):
            self.assertIn(heading, result["response"])

    def test_p3_field_dump_from_model_cannot_replace_decision_engine(self):
        model_text = (
            "【当前阶段】\n人物属性列表\n【核心问题】\n装备字段列表\n"
            "【当前优先事项】\n等级、伤害、防御、速度、装备、宝宝、修炼\n"
            "【暂不建议】\n字段未记录\n【依据】\nsnapshot_id:1"
        )
        service, _client = self._service(model_text)
        result = service.ask(self.group_id, "分析我的五开下一步提升什么？")
        self.assertIn("ADVISOR_DECISION_ENGINE_P3", result["response"])
        self.assertGreaterEqual(
            result["response"].count("资料补充")
            + result["response"].count("提升建议"),
            3,
        )
        self.assertNotIn("等级、伤害、防御、速度、装备、宝宝、修炼", result["response"])

    @staticmethod
    def _price_payload(name: str, amount: float):
        return {
            "item_type": "装备",
            "standard_name": name,
            "attribute_spec": "109级任务装备",
            "server_name": "威海卫",
            "price_amount": amount,
            "currency": "GAME_COIN_WAN",
            "quantity": 1,
            "price_unit": "件",
            "observed_date": "2026-08-10",
            "source": "用户历史记录",
            "user_note": "非实时行情",
            "raw_text": f"{name}{amount}万",
        }

    def test_question_classification(self):
        self.assertEqual("装备分析", classify_question("我的鞋子需要换吗"))
        self.assertEqual("价格分析", classify_question("这件鞋价格贵不贵"))
        self.assertEqual("培养路线", classify_question("制定三个月养号路线"))
        self.assertEqual("任务规划", classify_question("今天推荐什么副本"))

    def test_missing_advice_plan_label_is_repaired_without_changing_facts(self):
        original = "【结论】\n保持现状。\n【建议】\n先核对资料。"
        repaired = _normalize_safe_response_structure(original)
        self.assertTrue(repaired.startswith(original))
        self.assertIn("【建议方案】", repaired)
        self.assertIn("不自动修改账号数据", repaired)

    def test_no_account_context_refuses_to_guess(self):
        service, client = self._service(valid_answer(self.snapshot_ids[1]))
        result = service.ask(None, "分析我的五开")
        self.assertTrue(result["blocked"])
        self.assertIn("当前资料不足，无法确定。", result["response"])
        self.assertEqual([], client.calls)

    def test_account_answer_uses_current_snapshot_and_reference_only_history(self):
        service, client = self._service(valid_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "分析我的五开当前短板")
        self.assertFalse(result["blocked"])
        self.assertEqual(1, len(client.calls))
        prompt = client.calls[0]["messages"][-1]["content"]
        self.assertIn("AI历史方案仅供参考", prompt)
        self.assertIn('"reference_only": true', prompt)
        self.assertIn("辅助账号：只允许仓库资产、摆摊、历史价格和物品变现分析", prompt)
        self.assertNotIn('"latest_snapshot": {"snapshot_id": ' + str(self.snapshot_ids[5]), prompt)
        self.assertIn(f"snapshot_id:{self.snapshot_ids[1]}", prompt)
        self.assertIn("编号与冒号之间不得留空格", prompt)
        self.assertIn("严禁补算或猜测证据中没有的血量、防御、速度", prompt)

    def test_multi_guide_decision_context_is_sent_instead_of_one_guide_copy(self):
        client = FakeModelClient(valid_answer(self.snapshot_ids[1]))
        service = AdvisorChatService(
            self.accounts, self.analysis, self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(self.group_id, "分析真实角色1应该提升什么")
        self.assertTrue(client.calls)
        prompt = client.calls[0]["messages"][-1]["content"]
        self.assertIn('"guide_count": 3', prompt)
        self.assertIn("多篇攻略建议先核对修炼短板", prompt)
        self.assertIn("先补装备", prompt)
        self.assertIn("DOC-GUIDE-2", prompt)

    def test_two_unrelated_prices_cannot_support_shoe_estimate(self):
        self.analysis.add_price_record(self._price_payload("女衣", 3000))
        self.analysis.add_price_record(self._price_payload("女衣", 3600))
        service, client = self._service(valid_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "109鞋子3000万，这个价格贵不贵？")
        self.assertTrue(result["blocked"])
        self.assertIn("至少2条与当前物品明确可比", result["response"])
        self.assertEqual([], client.calls)

    def test_price_answer_requires_two_matching_samples_and_snapshot_source(self):
        ids = (
            self.analysis.add_price_record(self._price_payload("女衣", 3000)),
            self.analysis.add_price_record(self._price_payload("女衣", 3600)),
        )
        service, client = self._service(valid_answer(self.snapshot_ids[1], price_ids=ids))
        result = service.ask(self.group_id, "109无底洞女衣3000万，这个价格贵不贵？")
        self.assertFalse(result["blocked"])
        self.assertEqual(2, len(result["context"]["price_records"]))
        self.assertEqual(1, len(client.calls))

    def test_invalid_or_missing_evidence_uses_safe_decision_fallback(self):
        response = (
            "【结论】\n可以买。\n【依据】\n没有编号。\n【分析】\n很好。\n"
            "【风险】\n会波动。\n【建议】\n立即买。"
        )
        service, client = self._service(response)
        result = service.ask(self.group_id, "我的五开怎么提升")
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertTrue(result["degraded"])
        self.assertIn("【决策引擎】", result["response"])
        self.assertIn("没有提供可追溯的本地依据编号", result["response"])
        self.assertEqual(2, len(client.calls))
        self.assertEqual("disabled", client.calls[1]["profile"]["thinking_mode"])
        self.assertEqual(1800, client.calls[1]["profile"]["max_output_tokens"])
        self.assertLessEqual(client.calls[1]["profile"]["timeout_seconds"], 30)

    def test_full_team_analysis_uses_structured_api_and_returns_one_complete_answer(self):
        evidence = "、".join(
            f"snapshot_id:{self.snapshot_ids[slot]}" for slot in (1, 2, 3, 4, 6, 5)
        )
        response = (
            "【结论】\n## 五开整体\n当前处于109数据化养号阶段。\n\n"
            f"【依据】\n【已知事实】\n{evidence}、document_id:DOC-GUIDE-1\n\n"
            "【分析】\n【分析推测】\n"
            "## 1号\n按当前快照分析。\n## 2号\n按当前快照分析。\n"
            "## 3号\n按当前快照分析。\n## 4号\n按当前快照分析。\n"
            "## 6号\n按当前快照分析。\n## 5号\n仅分析摆摊、仓库、市场和变现。\n\n"
            "【风险】\n未记录字段不作推测。\n\n"
            "【建议】\n【建议方案】\n先补齐结构化缺口，再比较游戏币投入。"
        )
        service, client = self._service(response)
        result = service.ask(
            self.group_id,
            "请根据最新事实和109攻略，逐个分析1、2、3、4、6号账号，并说明五开整体阶段。",
        )
        self.assertFalse(result["blocked"])
        self.assertEqual("TEAM_ANALYSIS", result["analysis_debug"]["route"])
        self.assertTrue(result["analysis_debug"]["structured_api_used"])
        self.assertEqual(
            ["get_current_bundle", "get_character", "get_equipment", "get_pet", "get_xiulian"],
            result["analysis_debug"]["api_chain"],
        )
        self.assertFalse(result["analysis_debug"]["planner_called"])
        self.assertEqual(1, len(client.calls))
        self.assertIn("【本次分析依据】", result["response"])
        self.assertIn("相关攻略：1篇", result["response"])
        self.assertIn("使用模型：mock-actual-model", result["response"])
        for slot in (1, 2, 3, 4, 6, 5):
            self.assertIn(f"{slot}号", result["response"])

    def test_team_p1_context_is_bounded_and_auto_routes_to_pro(self):
        self._enable_v4_auto_models()
        client = FakeModelClient(valid_team_answer(self.snapshot_ids))
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(self.group_id, "分析我的五开下一步提升什么？")
        self.assertFalse(result["blocked"])
        self.assertEqual("TEAM_ANALYSIS", result["analysis_debug"]["route"])
        self.assertEqual("COMPLEX", result["model_routing"]["complexity"])
        self.assertEqual("AUTO", result["model_routing"]["selection_mode"])
        self.assertEqual("deepseek-v4-pro", result["model_routing"]["model_id"])
        self.assertEqual("deepseek-v4-pro", client.calls[0]["profile"]["model_name"])
        prompt = client.calls[0]["messages"][-1]["content"]
        self.assertIn("TEAM_ANALYSIS_CONTEXT_V1", prompt)
        self.assertIn("多篇攻略建议先核对修炼短板", prompt)
        self.assertNotIn("approved_public_knowledge", prompt)
        self.assertNotIn("analysis_debug", prompt)
        self.assertNotIn("retrieval_summary", prompt)
        stats = result["context"]["team_analysis_context_stats"]
        self.assertLessEqual(stats["estimated_prompt_tokens_upper_bound"], 10000)
        self.assertLess(stats["prompt_context_chars"], stats["source_context_chars"])
        self.assertFalse(stats["full_equipment_lists_sent"])
        self.assertFalse(stats["guide_full_text_sent"])

    def test_team_p1_empty_stream_retries_compact_without_thinking(self):
        self._enable_v4_auto_models()
        client = EmptyThenContentClient(valid_team_answer(self.snapshot_ids))
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(
            self.group_id,
            "分析我的五开下一步提升什么？",
            stream_callback=lambda _delta: None,
        )
        self.assertFalse(result["blocked"])
        self.assertEqual(2, len(client.calls))
        self.assertEqual("deepseek-v4-pro", client.calls[0]["profile"]["model_name"])
        self.assertEqual("deepseek-v4-pro", client.calls[1]["profile"]["model_name"])
        self.assertEqual("disabled", client.calls[1]["profile"]["thinking_mode"])
        self.assertEqual("", client.calls[1]["profile"]["reasoning_effort"])
        self.assertEqual(1800, client.calls[1]["profile"]["max_output_tokens"])
        self.assertLessEqual(client.calls[1]["profile"]["timeout_seconds"], 30)
        stats = result["context"]["team_analysis_context_stats"]
        self.assertLessEqual(
            stats["retry_prompt_context_chars"],
            stats["prompt_context_chars"],
        )
        self.assertEqual(2, result["usage"]["api_calls"])
        self.assertEqual(
            "length",
            result["usage"]["initial_empty_content_call"]["finish_reason"],
        )
        self.assertEqual(
            8200,
            result["usage"]["initial_empty_content_call"]["usage"]["prompt_tokens"],
        )
        self.assertEqual(1, result["retry_count"])
        self.assertTrue(result["response"].strip())

    def test_team_p1_double_empty_returns_and_saves_deterministic_fallback(self):
        self._enable_v4_auto_models()
        client = AlwaysEmptyClient()
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client,
            guide_decision_engine=FakeGuideDecisionEngine(),
        )
        result = service.ask(
            self.group_id,
            "分析我的五开下一步提升什么？",
            stream_callback=lambda _delta: None,
        )
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertTrue(result["degraded"])
        self.assertEqual(2, len(client.calls))
        self.assertIn("当前已读取账号、装备、宝宝、修炼和攻略规则", result["response"])
        self.assertIn(f"snapshot_id:{self.snapshot_ids[1]}", result["response"])
        self.assertNotIn("reasoning_content", result["response"])
        history = service.memory_manager.load_messages(result["conversation_id"], limit=10)
        self.assertTrue(any(
            item.get("role") == "assistant"
            and "当前已读取账号、装备、宝宝、修炼和攻略规则" in item.get("content", "")
            for item in history
        ))

    def test_synced_module_knowledge_enters_matching_advisor_context(self):
        service, _client = self._service(valid_answer(self.snapshot_ids[1]))
        result = service.ask(self.group_id, "分析这件装备的符石和宝石")
        module_calls = self.knowledge.module_calls
        self.assertTrue(any(key == "EQUIPMENT" for key, _query in module_calls))
        self.assertTrue(any(
            row.get("document_title") == "符石系统全解"
            for row in result["context"].get("personal_library") or []
        ))
        self.assertTrue(all(
            row.get("knowledge_status") != "HISTORICAL_ARCHIVE"
            for row in result["context"].get("personal_library") or []
        ))


if __name__ == "__main__":
    unittest.main()
