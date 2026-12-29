from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.decision_policy import classify_question, validate_text_response
from mh_growth_assistant.knowledge_repository import (
    KnowledgeRepository,
    knowledge_query_entities,
)
from mh_growth_assistant.knowledge_gap_search import KnowledgeGapSearchService
from mh_growth_assistant.repository import GrowthRepository


def _write_cleaned(path: Path, *, document_id: str, original_name: str, content: str) -> None:
    path.write_text(
        "【来源信息】\n"
        f"document_id：{document_id}\n"
        f"原始文件路径：E:\\资料\\{original_name}\n"
        "文件类型：DOC\n"
        "修改时间：2026-08-14T10:00:00+08:00\n"
        f"来源信息：隔离测试；原文件={original_name}\n"
        "【正文】\n"
        f"{content}\n",
        encoding="utf-8",
    )


class _ModelMustNotRun:
    def chat(self, *_args, **_kwargs):
        raise AssertionError("本地知识查询/账号诊断不得调用模型")


class _InvalidModel:
    def __init__(self) -> None:
        self.calls = 0

    def chat(self, *_args, **_kwargs):
        self.calls += 1
        return {
            "content": "【结论】\n没有依据的回答。",
            "response_model": "invalid-test-model",
            "usage": {"total_tokens": 1},
        }


class _EquipmentAuditCapture:
    def __init__(self) -> None:
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, _profile, _api_key, messages, on_delta=None):
        self.calls.append(list(messages))
        return {
            "content": "【结论】\n只显示数据库字段。",
            "response_model": "invalid-equipment-test-model",
            "usage": {"total_tokens": 1},
        }


class AdvisorDataChainP0Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.knowledge_dir = self.root / "knowledge"
        self.knowledge_dir.mkdir()
        _write_cleaned(
            self.knowledge_dir / "DOC-SKILL.txt",
            document_id="DOC-SKILL",
            original_name="召唤兽技能表.doc",
            content=(
                "召唤兽技能资料\n"
                "高级必杀：物理攻击时的必杀几率增加20%，必杀时伤害结果为普通伤害的2倍。\n"
                "高级偷袭：身手灵敏，不会受到反击和反震，物理伤害结果提高。\n"
                "须弥真言：提高召唤兽的法术伤害能力，具体效果以对应版本规则为准。"
            ),
        )
        _write_cleaned(
            self.knowledge_dir / "DOC-IRRELEVANT.txt",
            document_id="DOC-IRRELEVANT",
            original_name="109五开副本攻略.docx",
            content="这是与召唤兽技能定义无关的副本流程。",
        )
        self.knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")
        self.knowledge.sync_knowledge_directory(self.knowledge_dir)
        self.group_id = self.accounts.create_group(
            {"group_name": "威海卫109五开", "server_name": "威海卫"}
        )
        self.snapshot_ids: list[int] = []
        for slot in range(1, 7):
            account_id = self.accounts.upsert_account(
                self.group_id,
                slot,
                {
                    "character_name": f"测试角色{slot}",
                    "sect": "普陀山" if slot != 2 else "天宫",
                    "account_type": "辅助账号" if slot == 5 else "参战账号",
                    "role_position": "摆摊" if slot == 5 else "参战",
                    "status": "ACTIVE",
                },
            )
            saved = self.accounts.save_sections_snapshot(
                account_id,
                {
                    "character": {
                        "level": 109,
                        "hp": 4000 + slot,
                        "damage": 1200 + slot,
                        "speed": 500 + slot,
                        "skill_levels_json": '{"门派主技能": 109}',
                    },
                    "equipment": [{
                        "slot": "武器", "item_name": f"测试武器{slot}",
                        "item_level": 100, "damage_stat": 350 + slot,
                    }],
                    "pets": [{
                        "pet_name": f"测试宝宝{slot}", "pet_level": 119,
                        "attack_qualification": 1500, "skill_count": 5,
                        "skills_summary": "高级必杀、高级偷袭",
                    }],
                    "pet_equipment": [{
                        "equipment_type": "护腕", "item_name": "测试宠装",
                        "item_level": 95, "damage_stat": 20,
                    }],
                    "cultivation": {
                        "attack_cultivation": 8,
                        "defense_cultivation": 8,
                    },
                },
            )
            self.snapshot_ids.append(int(saved["snapshot_id"]))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _service(self, client=None) -> AdvisorChatService:
        return AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: client or _ModelMustNotRun(),
        )

    def test_router_separates_knowledge_diagnostic_and_team_analysis(self) -> None:
        router = QueryRouter()
        self.assertEqual(
            "KNOWLEDGE_QUERY",
            router.route("梦幻西游高级必杀技能效果是什么？").primary_type,
        )
        self.assertEqual(
            "ACCOUNT_DIAGNOSTIC",
            router.route("详细分析每个账号还缺什么资料。").primary_type,
        )
        self.assertEqual(
            "TEAM_ANALYSIS",
            router.route("分析我的五开下一步怎么提升。").primary_type,
        )
        missing = router.route("现在我还有哪些号没有补充属性？")
        self.assertEqual("ACCOUNT_DIAGNOSTIC", missing.primary_type)
        self.assertFalse(missing.needs_model)
        self.assertIn("MISSING_ACCOUNT_SUMMARY", missing.analysis_modes)
        natural_missing = router.route("现在我的五开账号还有哪些账号没有角色的属性？")
        self.assertEqual("ACCOUNT_DIAGNOSTIC", natural_missing.primary_type)
        self.assertFalse(natural_missing.needs_model)
        self.assertIn("MISSING_ACCOUNT_SUMMARY", natural_missing.analysis_modes)
        future_planning = router.route("哪些账号未来需要优先提升属性？")
        self.assertNotIn("MISSING_ACCOUNT_SUMMARY", future_planning.analysis_modes)
        shortfall = router.route("请根据最新快照查看当前五开短板，不分析辅助号战斗能力。")
        self.assertEqual("TEAM_ANALYSIS", shortfall.primary_type)
        self.assertFalse(shortfall.needs_model)
        self.assertIn("CONCISE_TEAM_SHORTFALL", shortfall.analysis_modes)
        self.assertEqual("资料查询", classify_question("召唤兽高级偷袭有什么效果？"))
        self.assertEqual("账号诊断", classify_question("我的账号资料完整度如何？"))

    def test_entity_search_hits_skill_table_and_never_fills_unrelated_guides(self) -> None:
        self.assertEqual(
            ["高级必杀", "召唤兽技能"],
            knowledge_query_entities("梦幻西游高级必杀技能效果是什么？"),
        )
        results = self.knowledge.search_knowledge_query(
            "梦幻西游高级必杀技能效果是什么？"
        )
        self.assertTrue(results)
        self.assertEqual("DOC-SKILL", results[0]["document_id"])
        self.assertIn("高级必杀", results[0]["entity_excerpt"])
        self.assertNotIn("DOC-IRRELEVANT", {item["document_id"] for item in results})
        self.assertEqual([], self.knowledge.search_knowledge_query("不存在的梦幻术语是什么？"))

    def test_knowledge_query_uses_no_snapshot_and_no_model(self) -> None:
        original = self.accounts.get_latest_snapshot
        self.accounts.get_latest_snapshot = Mock(side_effect=AssertionError("知识查询不应读取快照"))
        try:
            result = self._service().ask(
                self.group_id, "梦幻西游高级必杀技能效果是什么？"
            )
        finally:
            self.accounts.get_latest_snapshot = original
        self.assertFalse(result["blocked"])
        self.assertEqual("资料查询", result["question_type"])
        self.assertEqual("KNOWLEDGE_QUERY", result["analysis_debug"]["route"])
        self.assertEqual([], result["analysis_debug"]["snapshot_ids"])
        self.assertEqual(0, result["usage"]["api_calls"])
        self.assertIn("必杀几率增加20%", result["response"])
        self.assertIn("来源：召唤兽技能表", result["response"])
        self.assertNotIn("document_id:", result["response"])
        self.assertNotIn("snapshot_id:", result["response"])

    def test_unscored_v4_guide_cannot_outrank_scored_skill_definition(self) -> None:
        guide_engine = Mock()
        guide_engine.search_knowledge_entity.return_value = [
            {
                "document_id": "DOC-V4-WRONG",
                "document_title": "宝石商人交易经验",
                "entity_excerpt": "高级必杀可以卖2000W。",
                "snippet": "高级必杀可以卖2000W。",
            }
        ]
        service = AdvisorChatService(
            self.accounts,
            self.analysis,
            self.knowledge,
            client_factory=lambda: _ModelMustNotRun(),
            guide_decision_engine=guide_engine,
        )
        result = service.ask(self.group_id, "高级必杀是什么？")
        self.assertIn("必杀几率增加20%", result["response"])
        self.assertNotIn("可以卖2000W", result["response"])
        errors, checks = validate_text_response(
            result["response"], question_type="资料查询",
            question="梦幻西游高级必杀技能效果是什么？",
        )
        self.assertEqual([], errors)
        self.assertTrue(checks["读取真实账号数据"])

    def test_second_skill_query_is_also_local_knowledge(self) -> None:
        result = self._service().ask(
            self.group_id, "召唤兽高级偷袭有什么效果？"
        )
        self.assertFalse(result["blocked"])
        self.assertIn("高级偷袭", result["response"])
        self.assertEqual(0, result["usage"]["api_calls"])

    def test_account_diagnostic_is_complete_deterministic_and_fast(self) -> None:
        started = time.monotonic()
        result = self._service().ask(
            self.group_id, "详细分析每个账号还缺什么资料。"
        )
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.0)
        self.assertFalse(result["blocked"])
        self.assertEqual("账号诊断", result["question_type"])
        self.assertEqual("ACCOUNT_DIAGNOSTIC", result["analysis_debug"]["route"])
        self.assertEqual(0, result["usage"]["api_calls"])
        self.assertEqual(6, result["analysis_debug"]["account_count"])
        for slot, snapshot_id in enumerate(self.snapshot_ids, start=1):
            self.assertIn(f"{slot}号 测试角色{slot}", result["response"])
            self.assertNotIn(f"snapshot_id:{snapshot_id}", result["response"])
        self.assertIn("已读取6个账号的最新确认快照", result["response"])
        for section in ("已有：人物", "技能[", "装备1件", "宝宝1只", "宠物装备1件", "修炼["):
            self.assertIn(section, result["response"])

    def test_simple_missing_account_question_returns_only_the_account_summary(self) -> None:
        result = self._service().ask(
            self.group_id, "现在我还有哪些号没有补充属性？"
        )
        self.assertFalse(result["blocked"])
        self.assertEqual(0, result["usage"]["api_calls"])
        self.assertIn("还有6个账号没有补齐人物属性", result["response"])
        self.assertIn("1号测试角色1", result["response"])
        self.assertNotIn("【预算/成本】", result["response"])
        self.assertNotIn("snapshot_id", result["response"])
        self.assertLess(len(result["response"]), 900)

    def test_missing_account_attribute_paraphrases_share_one_semantic_route(self) -> None:
        questions = (
            "现在我的五开账号还有哪些账号没有角色的属性？",
            "我的哪些号缺人物属性？",
            "目前哪几个账号的人物面板还不全？",
            "还有谁没有录入角色面板属性？",
            "哪些账号还缺人物面板数据？",
            "六个号里谁的人物属性不完整？",
            "我还有几个号的角色属性没填？",
            "哪些账号的人物信息还没录入？",
            "还有谁缺角色资料？",
        )
        for question in questions:
            with self.subTest(question=question):
                route = QueryRouter().route(question)
                self.assertEqual("ACCOUNT_DIAGNOSTIC", route.primary_type)
                self.assertFalse(route.needs_model)
                self.assertIn("MISSING_ACCOUNT_SUMMARY", route.analysis_modes)
                result = self._service().ask(self.group_id, question)
                self.assertEqual(0, result["usage"]["api_calls"])
                self.assertIn("还有6个账号没有补齐人物属性", result["response"])
                self.assertNotIn("【推荐方案】", result["response"])
                self.assertNotIn("【预算/成本】", result["response"])

    def test_current_team_shortfall_is_local_concise_and_account_bound(self) -> None:
        result = self._service().ask(
            self.group_id,
            "请根据最新快照查看当前五开短板，不分析辅助号战斗能力。",
        )
        self.assertFalse(result["blocked"])
        self.assertEqual("TEAM_ANALYSIS", result["analysis_debug"]["route"])
        self.assertEqual(0, result["usage"]["api_calls"])
        self.assertIn("2号测试角色2", result["response"])
        self.assertIn("人物攻修8→10，差2级", result["response"])
        self.assertIn("5号辅助/摆摊账号已排除", result["response"])
        self.assertNotIn("【预算/成本】", result["response"])
        self.assertNotIn("【队伍定位】", result["response"])
        self.assertNotIn("方案1：", result["response"])
        self.assertLess(len(result["response"]), 1200)

    def test_existing_equipment_reallocation_uses_current_facts_not_web_search(self) -> None:
        question = (
            "分析我的装备分配情况，有没有不合理的地方？我现有所有角色带的装备，"
            "有没有不合理的地方？把不合理的地方指出来，或者你重新分配。"
        )
        route = QueryRouter().route(question)
        self.assertEqual("EQUIPMENT_DECISION", route.primary_type)
        self.assertIn("EQUIPMENT_REALLOCATION", route.analysis_modes)
        gap = KnowledgeGapSearchService(self.knowledge).assess(question)
        self.assertEqual("ADVISOR", gap["route"])
        self.assertFalse(gap["search_requires_confirmation"])

        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-equipment-audit",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 1200,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"
        model = _EquipmentAuditCapture()
        result = self._service(model).ask(self.group_id, question, output_mode="BOSS")
        self.assertFalse(result["blocked"])
        self.assertEqual("EQUIPMENT_DECISION", result["analysis_debug"]["route"])
        self.assertTrue(model.calls)
        prompt = model.calls[0][-1]["content"]
        self.assertIn("EQUIPMENT_REALLOCATION_CONTEXT_V1", prompt)
        self.assertIn("测试武器1", prompt)
        self.assertIn("测试武器6", prompt)
        self.assertIn('"公式计算"', prompt)
        self.assertIn('"weapon_total_damage": 351', prompt)
        self.assertLess(len(prompt), 10000)
        self.assertIn("5个参战号共5件当前装备", result["response"])
        self.assertNotIn("方案A：零人民币方案", result["response"])
        self.assertNotIn("【预算/成本】", result["response"])
        self.assertNotIn("检测到资料不足", result["response"])

    def test_double_validation_failure_still_persists_assistant_fallback(self) -> None:
        invalid = _InvalidModel()
        self.analysis.get_model_profile = lambda *_args, **_kwargs: {
            "current_version_id": 1,
            "model_name": "mock-model",
            "api_base_url": "https://example.invalid/v1",
            "temperature": 0.1,
            "max_output_tokens": 1000,
            "timeout_seconds": 30,
            "retry_count": 0,
            "extra_parameters": {},
        }
        self.analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-test"
        service = self._service(invalid)
        result = service.ask(self.group_id, "分析我的五开下一步怎么提升。")
        self.assertFalse(result["blocked"])
        self.assertTrue(result["provider_blocked"])
        self.assertTrue(result["degraded"])
        self.assertEqual(2, invalid.calls)
        messages = service.memory_manager.load_messages(result["conversation_id"], limit=10)
        self.assertEqual("assistant", messages[-1]["role"])
        self.assertEqual(result["response"], messages[-1]["content"])
        for marker in ("人物：", "装备：", "宝宝：", "宠物装备：", "修炼："):
            self.assertIn(marker, result["response"])


if __name__ == "__main__":
    unittest.main()
