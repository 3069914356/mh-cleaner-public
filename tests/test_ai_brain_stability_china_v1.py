from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.advisor_decision import AdvisorDecisionEngine
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.china_user_decision import (
    CHINA_USER_DECISION_PROFILE_VERSION,
    ChinaUserDecisionProfile,
)
from mh_growth_assistant.knowledge_gap_search import (
    KnowledgeGapSearchService,
    PublicKnowledgeSearchAdapter,
)
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository


def _write_cleaned(path: Path, document_id: str, original_name: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\隔离资料\\{original_name}\n"
        "文件类型：DOC\n"
        "修改时间：2026-08-15T10:00:00+08:00\n"
        f"来源信息：隔离测试；原文件={original_name}\n"
        "【正文】\n"
        f"{content}\n",
        encoding="utf-8",
    )


class _Knowledge:
    def search_knowledge(self, _query, *, limit=8, **_kwargs):
        return [{
            "document_id": "DOC-109-RULE",
            "document_title": "109五开综合决策规则",
            "category": "养成攻略",
            "tags": "109 五开 修炼 装备 宝宝",
            "location": "综合规则",
            "snippet": "优先核对修炼、装备和宝宝短板，并保护运营游戏币。",
        }][:limit]

    def search_personal(self, *_args, **_kwargs):
        return []


class _Model:
    def __init__(self):
        self.calls = []

    def chat(self, profile, _api_key, messages, on_delta=None):
        self.calls.append({"profile": dict(profile), "messages": list(messages)})
        return {
            "content": "建议优先按本地规则执行，并说明风险与备用方案。",
            "response_model": str(profile.get("model_name") or ""),
            "usage": {"prompt_tokens": 3200, "completion_tokens": 500, "total_tokens": 3700},
        }


class AIBrainStabilityChinaV1Tests(unittest.TestCase):
    def test_exact_intent_routes(self):
        router = QueryRouter()
        expected = {
            "高级必杀是什么？": "KNOWLEDGE_QUERY",
            "今天我的五开适合做什么？": "ACTIVITY_RECOMMENDATION",
            "500万游戏币怎么投入？": "INVESTMENT_ANALYSIS",
            "未来三个月五开规划": "TEAM_ANALYSIS",
            "为什么天罡地煞不推荐？": "ACTIVITY_RECOMMENDATION",
            "装备适合买哪个号？": "EQUIPMENT_DECISION",
        }
        for question, route in expected.items():
            self.assertEqual(route, router.route(question).primary_type, question)

    def test_knowledge_match_score_prefers_skill_domain_and_excludes_wrong_domain(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            _write_cleaned(
                source / "skill.txt", "DOC-SKILL", "召唤兽技能表.doc",
                "召唤兽技能资料\n高级必杀：物理攻击的必杀几率提高，触发后伤害结果提高。",
            )
            _write_cleaned(
                source / "card.txt", "DOC-CARD", "高级必杀变身卡交易攻略.doc",
                "变身卡和交易攻略\n高级必杀：物理攻击的必杀几率提高，触发后伤害结果提高。",
            )
            repository = KnowledgeRepository(root / "knowledge.sqlite3")
            repository.sync_knowledge_directory(source)
            rows = repository.search_knowledge_query("高级必杀是什么？")
            self.assertTrue(rows)
            self.assertEqual("DOC-SKILL", rows[0]["document_id"])
            self.assertGreaterEqual(rows[0]["knowledge_match_score"], 55)
            self.assertEqual("SUMMON_SKILL", rows[0]["knowledge_domain"])
            self.assertNotIn("DOC-CARD", {row["document_id"] for row in rows})

    def test_zero_local_hit_offers_search_confirmation_and_filters_other_games(self):
        rss = """<?xml version='1.0'?><rss><channel>
        <item><title>梦幻西游电脑版未知技能资料</title><link>https://xyq.163.com/introduce/skill.html</link><description>梦幻西游电脑版召唤兽技能资料</description></item>
        <item><title>大话西游未知技能资料</title><link>https://example.com/other</link><description>大话西游召唤兽技能资料</description></item>
        </channel></rss>""".encode("utf-8")
        with tempfile.TemporaryDirectory() as temp:
            repository = KnowledgeRepository(Path(temp) / "knowledge.sqlite3")
            service = KnowledgeGapSearchService(
                repository,
                search_adapter=PublicKnowledgeSearchAdapter(fetcher=lambda _url: rss),
            )
            decision = service.assess("幻影爆裂召唤兽技能是什么？")
            self.assertEqual("KNOWLEDGE_GAP_SEARCH", decision["route"])
            self.assertEqual("COMPLETION", decision["mode"])
            self.assertTrue(decision["search_requires_confirmation"])
            rows = service.search("幻影爆裂召唤兽技能", scope="ALL")
            self.assertEqual(1, len(rows))
            self.assertEqual("S", rows[0]["trust_level"])
            self.assertGreater(int(rows[0]["relevance_score"]), 0)

    def test_decision_profile_renders_practical_advisor_contract(self):
        profile = ChinaUserDecisionProfile().build(
            question="500万游戏币怎么投入？",
            context={"strategic_goal": "SELL_GROWTH"},
        )
        decision = AdvisorDecisionEngine().build(
            route_type="INVESTMENT_ANALYSIS",
            question="500万游戏币怎么投入？",
            account_facts=[], guide_rules=[], investment_records=[], task_rules=[],
            confirmed_formulas=[],
            draft={
                "stage": "109基础完善期", "core_issue": "保护现金流",
                "priorities": [
                    {"project": "先核对修炼", "reason": "低成本"},
                    {"project": "再比较装备", "reason": "需要数字"},
                    {"project": "宝宝暂缓", "reason": "价格不足"},
                ],
                "not_recommended": ["暂不一次投入全部游戏币"],
                "evidence": [], "china_user_decision_profile": profile,
            },
        )
        text = AdvisorDecisionEngine.render(decision)
        for heading in (
            "【结论】", "【当前情况】", "【核心问题】", "【当前优先事项】",
            "【风险】", "【暂不建议】", "【依据】",
        ):
            self.assertIn(heading, text)
        for ordinal in ("提升建议1", "提升建议2", "提升建议3"):
            self.assertIn(ordinal, text)
        self.assertIn("机会成本", text)

    def test_complex_call_uses_summary_profile_and_reasoning_model(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            accounts = GrowthRepository(root / "accounts.sqlite3")
            analysis = AnalysisRepository(root / "analysis.sqlite3")
            group_id = accounts.create_group({"group_name": "109五开", "server_name": "威海卫"})
            for slot in range(1, 7):
                account_id = accounts.upsert_account(group_id, slot, {
                    "character_name": f"角色{slot}", "sect": "普陀山",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "role_position": "摆摊" if slot == 5 else "参战", "status": "ACTIVE",
                })
                accounts.save_sections_snapshot(account_id, {
                    "character": {"level": 109, "speed": 500 + slot},
                    "equipment": [] if slot == 5 else [{"slot": "武器", "damage_stat": 300 + slot}],
                    "pets": [] if slot == 5 else [{"pet_name": "任务宠", "skill_count": 4}],
                    "cultivation": {} if slot == 5 else {"spell_cultivation": 8},
                    "resources": {"inventory_summary": "仓库"},
                })
            analysis.get_model_profile = lambda *_args, **_kwargs: {
                "model_profile_id": 1, "current_version_id": 1,
                "profile_name": "DeepSeek V4", "provider_name": "DeepSeek",
                "model_name": "deepseek-v4-flash", "api_base_url": "https://api.deepseek.com",
                "temperature": 0.1, "max_output_tokens": 1800, "timeout_seconds": 20,
                "retry_count": 0, "reasoning_effort": "high", "thinking_mode": "enabled",
                "extra_parameters": {},
            }
            analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-isolated"
            analysis.get_model_routing_settings = lambda: {"selection_mode": "AUTO"}
            analysis.list_available_models = lambda: [
                {"model_profile_id": 1, "model_id": "deepseek-v4-flash", "model_name": "Flash", "model_type": "FAST", "capability_tags": ["chat", "fast"], "is_available": True},
                {"model_profile_id": 1, "model_id": "deepseek-v4-pro", "model_name": "PRO", "model_type": "REASONING", "capability_tags": ["chat", "reasoning"], "is_available": True},
            ]
            model = _Model()
            service = AdvisorChatService(
                accounts, analysis, _Knowledge(), client_factory=lambda: model
            )
            result = service.ask(group_id, "未来三个月五开规划")
            self.assertTrue(model.calls)
            self.assertEqual("deepseek-v4-pro", result["model_name"])
            system = model.calls[0]["messages"][0]["content"]
            prompt = "\n".join(item["content"] for item in model.calls[0]["messages"])
            self.assertIn(CHINA_USER_DECISION_PROFILE_VERSION, system)
            self.assertIn("ANALYSIS_CONTEXT_SUMMARY_V1", prompt)
            stats = result["analysis_debug"]["analysis_context_summary"]
            self.assertLessEqual(stats["estimated_prompt_tokens_upper_bound"], 10000)
            self.assertEqual("deepseek-v4-pro", result["model_routing"]["model_id"])


if __name__ == "__main__":
    unittest.main()
