from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.activity_recommendation import (
    ActivityRecommendationEngine,
    sync_default_activity_rules,
)
from mh_growth_assistant.ai_analysis import (
    AIAnalysisEngine,
    AnalysisOutputValidator,
    format_analysis_output,
)
from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.model_client import OpenAICompatibleClient
from mh_growth_assistant.price_parser import parse_price_text
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.secret_store import protect_secret, unprotect_secret


class FakeKnowledgeRepository:
    def search_knowledge(self, query: str, *, category=None, limit=50):
        return [
            {
                "document_id": "DOC-GUIDE",
                "file_name": f"{query}攻略.txt",
                "file_path": "C:/knowledge/guide.txt",
                "original_file_path": "C:/source/guide.docx",
                "file_type": "TXT",
                "category": "五开攻略",
                "tags": query,
                "source_type": "游戏攻略",
                "source_info": "本地攻略",
                "content_summary": f"{query}的攻略摘要",
                "snippet": f"{query}的攻略原文片段，不提供未经核对的收益数字。",
                "source_position": "正文第1行第1字",
                "reference_only": True,
            }
        ][:limit]

    def search_personal(self, query="", **kwargs):
        return [
            {
                "personal_document_id": 1,
                "document_id": "PERSONAL-TEST",
                "file_name": "历史方案.txt",
                "source_type": "AI历史方案",
                "content_type": "历史AI分析方案",
                "source": "其他AI",
                "source_position": "正文第1行第1字",
                "snippet": "历史方案只能作为参考。",
                "reference_only": True,
            }
        ]


def create_complete_group(repository: GrowthRepository) -> tuple[int, list[int], list[int]]:
    group_id = repository.create_group(
        {
            "group_name": "109五开测试组",
            "server_name": "威海卫",
            "game_mode": "低成本养号",
            "daily_minutes": 180,
            "sale_horizon_months": 12,
            "cash_budget_yuan": 3000,
        }
    )
    account_ids = []
    snapshot_ids = []
    sects = ("无底洞", "女儿村", "地府", "龙宫", "化生寺")
    for slot, sect in enumerate(sects, start=1):
        account_id = repository.upsert_account(
            group_id,
            slot,
            {
                "character_name": f"测试角色{slot}",
                "sect": sect,
                "role_position": "输出" if slot < 5 else "恢复",
                "status": "ACTIVE",
                "current_estimated_value_yuan": 2000 + slot * 100,
            },
        )
        account_ids.append(account_id)
        equipment = [
            {"slot": name, "item_name": f"测试{name}", "item_level": 100}
            for name in ("武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子")
        ]
        result = repository.save_sections_snapshot(
            account_id,
            {
                "character": {
                    "level": 109,
                    "hp": 4500 + slot * 100,
                    "damage": 1500 + slot * 10,
                    "spell_damage": 1200 + slot * 10,
                    "defense": 1100 + slot * 10,
                    "speed": 600 + slot * 10,
                },
                "equipment": equipment,
                "pets": [
                    {
                        "pet_name": f"任务宝宝{slot}",
                        "pet_type": "任务宠",
                        "pet_level": 119,
                        "skills_summary": "任务技能",
                        "purpose": "日常和副本",
                    }
                ],
                "cultivation": {
                    "attack_cultivation": 15,
                    "spell_cultivation": 17,
                    "defense_cultivation": 15,
                    "resistance_cultivation": 15,
                },
                "resources": {
                    "available_cash_yuan": 500,
                    "game_coin_wan": 3000,
                    "daily_minutes": 180,
                    "inventory_summary": "自产资源",
                },
            },
        )
        snapshot_ids.append(result["snapshot_id"])
    return group_id, account_ids, snapshot_ids


class PriceSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repository = AnalysisRepository(Path(self.temp.name) / "analysis.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def _payload(
        self,
        amount=480,
        observed_date="2026-08-08",
        currency="GAME_COIN_WAN",
    ):
        return {
            "item_type": "装备",
            "standard_name": "女衣",
            "attribute_spec": "109无底洞四孔",
            "server_name": "威海卫",
            "price_amount": amount,
            "currency": currency,
            "quantity": 1,
            "price_unit": "件",
            "observed_date": observed_date,
            "source": "用户文字录入",
            "credibility_grade": "A",
            "user_note": "真实询价",
            "raw_text": "测试价格描述",
        }

    def test_text_parser_structures_required_example(self):
        result = parse_price_text(
            "109无底洞四孔女衣，威海卫，480元，2026年8月8日",
            today=date(2026, 8, 8),
        )
        self.assertEqual("装备", result.item_type)
        self.assertEqual("女衣", result.standard_name)
        self.assertEqual("109无底洞四孔", result.attribute_spec)
        self.assertEqual("威海卫", result.server_name)
        self.assertEqual(480, result.price_amount)
        self.assertEqual("2026-08-08", result.observed_date)
        self.assertEqual((), result.warnings)

    def test_reference_uses_observation_then_median_range_and_iqr(self):
        ids = [self.repository.add_price_record(self._payload(value)) for value in (480, 490, 500, 510, 9999)]
        single_repo = AnalysisRepository(Path(self.temp.name) / "single.sqlite3")
        single_id = single_repo.add_price_record(self._payload(480))
        single = single_repo.calculate_reference(single_id, save_snapshot=False)
        self.assertEqual("OBSERVATION_ONLY", single["state"])
        self.assertIsNone(single["median_price"])

        result = self.repository.calculate_reference(ids[0], save_snapshot=False)
        self.assertEqual("REFERENCE_AVAILABLE", result["state"])
        self.assertEqual(495, result["median_price"])
        self.assertEqual(480, result["range_low"])
        self.assertEqual(510, result["range_high"])
        self.assertEqual([ids[-1]], result["excluded_record_ids"])
        self.assertEqual("中", result["confidence"])

    def test_void_and_correction_preserve_history(self):
        old_id = self.repository.add_price_record(self._payload(480))
        new_id = self.repository.add_price_record(
            self._payload(500), corrects_record_id=old_id, correction_reason="原价格录入错误"
        )
        old = self.repository.get_price_record(old_id)
        new = self.repository.get_price_record(new_id)
        self.assertEqual("VOID", old["status"])
        self.assertEqual(new_id, old["superseded_by_record_id"])
        self.assertEqual(old_id, new["corrects_record_id"])
        self.assertEqual(2, len(self.repository.list_price_records()))
        with connect_analysis_database(self.repository.database_path) as connection:
            with self.assertRaisesRegex(Exception, "价格历史不可删除"):
                connection.execute(
                    "DELETE FROM price_records WHERE price_record_id = ?", (old_id,)
                )

    def test_history_filters_by_time_server_and_type(self):
        self.repository.add_price_record(self._payload(480, "2026-08-01"))
        other = self._payload(1200, "2026-07-01")
        other.update(
            {
                "item_type": "宝宝", "standard_name": "须弥宝宝",
                "attribute_spec": "任务法宠", "server_name": "测试区",
                "price_unit": "只",
            }
        )
        self.repository.add_price_record(other)
        rows = self.repository.list_price_records(
            date_from="2026-08-01", date_to="2026-08-31",
            server_name="威海", item_type="装备",
        )
        self.assertEqual(1, len(rows))
        self.assertEqual("女衣", rows[0]["standard_name"])

    def test_game_coin_is_primary_and_cny_input_is_converted(self):
        game_id = self.repository.add_price_record(self._payload(3000))
        game_row = self.repository.get_price_record(game_id)
        self.assertEqual("GAME_COIN_WAN", game_row["primary_currency"])
        self.assertEqual("CNY", game_row["secondary_currency"])
        self.assertEqual(3000, game_row["game_coin_amount_wan"])
        self.assertAlmostEqual(210, game_row["cny_equivalent"], places=6)
        self.assertEqual("GAME_COIN_WAN", game_row["input_currency"])

        cny_id = self.repository.add_price_record(
            self._payload(210, currency="CNY")
        )
        cny_row = self.repository.get_price_record(cny_id)
        self.assertAlmostEqual(3000, cny_row["game_coin_amount_wan"], places=6)
        self.assertAlmostEqual(210, cny_row["cny_equivalent"], places=6)
        self.assertEqual("CNY", cny_row["input_currency"])

    def test_exchange_rate_history_is_immutable_and_old_records_keep_version(self):
        old_id = self.repository.add_price_record(self._payload(3000))
        old_row = self.repository.get_price_record(old_id)
        new_rate_id = self.repository.add_exchange_rate(
            100, 8, "用户2026年8月调整", effective_at="2026-08-09T10:00:00+08:00"
        )
        new_id = self.repository.add_price_record(self._payload(3000))
        new_row = self.repository.get_price_record(new_id)
        self.assertNotEqual(old_row["exchange_rate_id"], new_rate_id)
        self.assertEqual(new_rate_id, new_row["exchange_rate_id"])
        self.assertAlmostEqual(210, old_row["cny_equivalent"], places=6)
        self.assertAlmostEqual(240, new_row["cny_equivalent"], places=6)
        self.assertGreaterEqual(len(self.repository.list_exchange_rates()), 2)
        with connect_analysis_database(self.repository.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE currency_exchange_rates SET cny_amount = 9 WHERE exchange_rate_id = ?",
                    (new_rate_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "DELETE FROM currency_exchange_rates WHERE exchange_rate_id = ?",
                    (new_rate_id,),
                )


class ActivityRecommendationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id, self.account_ids, self.snapshot_ids = create_complete_group(self.accounts)

    def tearDown(self):
        self.temp.cleanup()

    def test_rules_cover_combat_economic_growth_and_three_status_model(self):
        report = sync_default_activity_rules(self.analysis, FakeKnowledgeRepository())
        self.assertEqual(54, report["rules"])
        self.assertEqual(54, report["resolved"])
        engine = ActivityRecommendationEngine(self.accounts, self.analysis)
        result = engine.recommend(self.group_id, "低成本获取资源")
        self.assertEqual(54, len(result["results"]))
        self.assertEqual(self.snapshot_ids, result["snapshot_ids"])
        self.assertTrue(all(item["source_document_id"] for item in result["results"]))
        self.assertTrue(
            set(item["status"] for item in result["results"]).issubset(
                {"RECOMMENDED", "CONDITIONAL", "NOT_RECOMMENDED"}
            )
        )
        self.assertEqual(
            {"COMBAT", "ECONOMIC", "GROWTH"},
            {item["recommendation_domain"] for item in result["results"]},
        )

    def test_auxiliary_account_is_excluded_and_latest_snapshot_recalculates(self):
        slot5 = self.accounts.get_account(self.account_ids[4])
        self.accounts.upsert_account(
            self.group_id,
            5,
            {
                **slot5,
                "account_type": "辅助账号",
                "role_position": "摆摊和库存变现，不参战",
            },
        )
        slot6_id = self.accounts.upsert_account(
            self.group_id,
            6,
            {
                "character_name": "测试角色6",
                "sect": "普陀山",
                "role_position": "治疗",
                "account_type": "参战账号",
                "status": "ACTIVE",
                "current_estimated_value_yuan": 2600,
            },
        )
        self.accounts.save_sections_snapshot(
            slot6_id,
            {
                "character": {"level": 109, "defense": 1100, "speed": 600},
                "equipment": [
                    {"slot": name, "item_name": f"六号{name}", "item_level": 100}
                    for name in ("武器", "头盔/发钗", "项链", "衣服", "腰带", "鞋子")
                ],
                "pets": [{"pet_name": "六号任务宝宝", "pet_level": 119}],
                "cultivation": {
                    "attack_cultivation": 15,
                    "spell_cultivation": 15,
                    "defense_cultivation": 15,
                    "resistance_cultivation": 15,
                },
                "resources": {"game_coin_wan": 1000, "inventory_summary": "任务产出"},
            },
        )
        sync_default_activity_rules(self.analysis, FakeKnowledgeRepository())
        engine = ActivityRecommendationEngine(self.accounts, self.analysis)
        before = engine.recommend(self.group_id, "低成本获取资源和养号")
        self.assertEqual(5, before["combat_account_count"])
        self.assertEqual(1, before["auxiliary_account_count"])
        economic = [
            item for item in before["results"]
            if item["recommendation_domain"] == "ECONOMIC"
        ]
        self.assertTrue(any("测试角色5" in " ".join(item["strengths"]) for item in economic))
        cultivation_before = next(
            item for item in before["results"]
            if item["activity_name"] == "修炼短板补齐"
        )
        self.accounts.save_sections_snapshot(
            self.account_ids[1],
            {
                "cultivation": {
                    "attack_cultivation": 5,
                    "spell_cultivation": 5,
                    "defense_cultivation": 15,
                    "resistance_cultivation": 15,
                }
            },
        )
        after = engine.recommend(self.group_id, "低成本获取资源和养号")
        cultivation_after = next(
            item for item in after["results"]
            if item["activity_name"] == "修炼短板补齐"
        )
        self.assertNotEqual(before["snapshot_signature"], after["snapshot_signature"])
        self.assertGreater(cultivation_after["score"], cultivation_before["score"])
        self.assertTrue(any("修炼存在梯度" in item for item in cultivation_after["shortfalls"]))


class _MockChatHandler(BaseHTTPRequestHandler):
    request_payload = None
    authorization = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        type(self).request_payload = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).authorization = self.headers.get("Authorization")
        payload = {
            "model": "mock-model-v1",
            "choices": [{"message": {"content": "连接成功"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
        }
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


class ModelConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "analysis.sqlite3"
        self.repository = AnalysisRepository(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_dpapi_round_trip_and_database_never_contains_plain_key(self):
        key = "sk-test-super-secret-1234"
        self.assertEqual(key, unprotect_secret(protect_secret(key)))
        first = self.repository.save_model_profile(
            {
                "profile_name": "主模型",
                "provider_name": "OpenAI兼容",
                "api_base_url": "https://api.example.com/v1",
                "model_name": "test-model",
                "temperature": 0.2,
                "max_output_tokens": 4000,
                "timeout_seconds": 60,
                "retry_count": 1,
                "is_default": True,
            },
            api_key=key,
        )
        second = self.repository.save_model_profile(
            {
                "profile_name": "主模型",
                "provider_name": "OpenAI兼容",
                "api_base_url": "https://api.example.com/v1",
                "model_name": "test-model-v2",
                "model_release": "2026-08",
                "temperature": 0.1,
                "max_output_tokens": 5000,
                "timeout_seconds": 90,
                "retry_count": 2,
                "is_default": True,
            },
            model_profile_id=first["model_profile_id"],
        )
        self.assertEqual(2, second["version_no"])
        self.assertEqual(key, self.repository.get_model_api_key(second["model_version_id"]))
        self.assertNotIn(key.encode("utf-8"), self.path.read_bytes())

    def test_openai_compatible_connection(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _MockChatHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            profile = {
                "api_base_url": f"http://127.0.0.1:{server.server_port}/v1",
                "model_name": "mock-model",
                "temperature": 0.2,
                "max_output_tokens": 100,
                "timeout_seconds": 5,
                "retry_count": 0,
                "extra_parameters": {},
            }
            result = OpenAICompatibleClient().test_connection(profile, "sk-private")
            self.assertTrue(result["ok"])
            self.assertEqual("Bearer sk-private", _MockChatHandler.authorization)
            self.assertEqual("mock-model", _MockChatHandler.request_payload["model"])
            self.assertEqual(128, _MockChatHandler.request_payload["max_tokens"])
        finally:
            server.shutdown()
            server.server_close()


class _AnalysisMockClient:
    def __init__(
        self,
        goal: str,
        snapshot_ids: list[int],
        numeric_error: bool = False,
        guide_error: bool = False,
    ):
        self.goal = goal
        self.snapshot_ids = snapshot_ids
        self.numeric_error = numeric_error
        self.guide_error = guide_error

    def chat(self, profile, api_key, messages):
        source_ids = [f"snapshot_id:{self.snapshot_ids[0]}"]
        if not self.guide_error:
            source_ids.append("document_id:DOC-GUIDE")
        plans = []
        for code, title in (
            ("A", "零人民币方案"),
            ("B", "低成本游戏币投入方案"),
            ("C", "高投入方案"),
        ):
            plans.append(
                {
                    "plan_code": code,
                    "title": title,
                    "summary": "以当前五开短板为依据安排成长顺序。",
                    "confidence": "中",
                    "risk_summary": "资料仍需持续更新，执行前由用户确认。",
                    "steps": [
                        {
                            "current_problem": "五开存在相对短板",
                            "action": "先补齐最弱角色的已确认短板",
                            "reason": "账号快照和攻略均显示应先处理队伍短板",
                            "funding_source": "当前游戏币或储备金",
                            "cash_cost": "999元" if self.numeric_error else (
                                "现金投入方案（非优先）" if code == "C" else "不新增现金投入"
                            ),
                            "game_coin_cost": "使用自产资源",
                            "time_cost": "按攻略安排",
                            "cycle": "按当前产出分阶段",
                            "expected_improvement": "提高五开整体稳定性",
                            "low_cost_alternative": "优先使用自产资源",
                            "payback_logic": "通过效率和账号出售价值形成定性回报",
                            "operating_capital_risk": "分阶段投入，避免占用日常运营资金",
                            "failure_risk": "资料变化可能使方案失效",
                            "account_value_impact": "定性改善账号完整度",
                            "risk": "价格样本不足时不要购买",
                            "confidence": "中",
                            "source_ids": source_ids,
                        }
                    ],
                }
            )
        payload = {
            "user_goal": self.goal,
            "account_coverage_snapshot_ids": self.snapshot_ids,
            "historical_ai_treatment": "仅供参考，未作为事实",
            "conclusion": "先处理已确认的队伍短板。",
            "basis": "当前账号快照与攻略证据。",
            "known_facts": [f"当前账号快照snapshot_id:{self.snapshot_ids[0]}已确认。"],
            "analysis": "比较五个参战角色后按短板排序。",
            "inferences": ["优先处理短板可能改善五开整体稳定性，此项为分析推测。"],
            "risk": "价格样本不足时不得购买。",
            "recommendation": "优先执行低成本方案并复核结果。",
            "analysis_summary": "五开资料完整，仍需优先处理相对短板。",
            "data_limitations": ["没有足够价格样本时不提供数字成本。"],
            "plans": plans,
            "self_check": {
                "读取真实账号数据": True,
                "具有来源依据": True,
                "事实与预测分离": True,
                "考虑游戏币成本": True,
                "提供低成本替代": True,
                "符合养号出售目标": True,
                "保护当前运营资金": True,
            },
        }
        return {"content": json.dumps(payload, ensure_ascii=False), "response_model": "mock", "finish_reason": "stop", "usage": {}}


class AIAnalysisSystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.accounts = GrowthRepository(root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(root / "analysis.sqlite3")
        self.group_id, self.account_ids, self.snapshot_ids = create_complete_group(self.accounts)
        self.goal = "最低成本补齐五开短板"
        model = self.analysis.save_model_profile(
            {
                "profile_name": "测试模型", "provider_name": "OpenAI兼容",
                "api_base_url": "https://api.example.com/v1", "model_name": "mock",
                "temperature": 0.2, "max_output_tokens": 4000,
                "timeout_seconds": 30, "retry_count": 0, "is_default": True,
            },
            api_key="sk-test-analysis",
        )
        self.model_profile_id = model["model_profile_id"]

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_analysis_passes_gates_and_saves_immutable_three_plans(self):
        value_record_id = self.accounts.add_account_value(
            {
                "account_id": self.account_ids[0],
                "total_value_yuan": 5200,
                "valuation_source": "用户人工估值",
                "valuation_time": "2026-08-09",
            }
        )
        engine = AIAnalysisEngine(
            self.accounts,
            FakeKnowledgeRepository(),
            self.analysis,
            client_factory=lambda: _AnalysisMockClient(self.goal, self.snapshot_ids),
        )
        result = engine.run(self.group_id, self.goal, self.model_profile_id)
        self.assertEqual("COMPLETED", result["status"])
        self.assertEqual(3, len(result["output"]["plans"]))
        self.assertEqual(
            ["零人民币方案", "低成本游戏币投入方案", "高投入方案"],
            [item["title"] for item in result["output"]["plans"]],
        )
        self.assertTrue(result["output"]["known_facts"])
        self.assertTrue(all(result["output"]["self_check"].values()))
        formatted = format_analysis_output(result["output"], result["evidence_registry"])
        self.assertIn("【已知事实】", formatted)
        self.assertIn("资金来源：当前游戏币或储备金", formatted)
        self.assertIn("运营资金风险：", formatted)
        self.assertIn("【攻略依据】", formatted)
        self.assertIn("document_id：DOC-GUIDE", formatted)
        self.assertIn("原文位置：", formatted)
        detail = self.analysis.get_analysis_run(result["analysis_run_id"])
        self.assertEqual("COMPLETED", detail["status"])
        self.assertEqual(self.snapshot_ids, detail["account_snapshot_ids"])
        self.assertEqual([value_record_id], detail["account_value_record_ids"])
        self.assertTrue(
            any(item["evidence_type"] == "VALUE" for item in detail["evidence"])
        )
        with connect_analysis_database(self.analysis.database_path) as connection:
            self.assertEqual(3, connection.execute("SELECT COUNT(*) FROM analysis_plans").fetchone()[0])
            self.assertEqual(3, connection.execute("SELECT COUNT(*) FROM analysis_steps").fetchone()[0])
        self.analysis.set_analysis_adoption(result["analysis_run_id"], "ADOPTED_B")
        adopted = self.analysis.get_analysis_run(result["analysis_run_id"])
        self.assertEqual("ADOPTED_B", adopted["user_adoption"])
        self.assertEqual(detail["final_output"], adopted["final_output"])
        with connect_analysis_database(self.analysis.database_path) as connection:
            with self.assertRaisesRegex(Exception, "分析内容不可覆盖"):
                connection.execute(
                    "UPDATE analysis_runs SET final_output_json = '{}' WHERE analysis_run_id = ?",
                    (result["analysis_run_id"],),
                )

    def test_hallucinated_number_fails_validation_and_has_no_formal_output(self):
        engine = AIAnalysisEngine(
            self.accounts,
            FakeKnowledgeRepository(),
            self.analysis,
            client_factory=lambda: _AnalysisMockClient(self.goal, self.snapshot_ids, numeric_error=True),
        )
        result = engine.run(self.group_id, self.goal, self.model_profile_id)
        self.assertEqual("VALIDATION_FAILED", result["status"])
        self.assertTrue(any("999" in error for error in result["validation"]["errors"]))
        detail = self.analysis.get_analysis_run(result["analysis_run_id"])
        self.assertIsNone(detail["final_output"])
        with connect_analysis_database(self.analysis.database_path) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM analysis_plans").fetchone()[0])

    def test_suggestion_without_guide_document_is_rejected(self):
        engine = AIAnalysisEngine(
            self.accounts,
            FakeKnowledgeRepository(),
            self.analysis,
            client_factory=lambda: _AnalysisMockClient(
                self.goal, self.snapshot_ids, guide_error=True
            ),
        )
        result = engine.run(self.group_id, self.goal, self.model_profile_id)
        self.assertEqual("VALIDATION_FAILED", result["status"])
        self.assertTrue(
            any("攻略document_id" in error for error in result["validation"]["errors"])
        )

    def test_incomplete_five_open_is_blocked_before_model_call(self):
        incomplete_accounts = GrowthRepository(Path(self.temp.name) / "incomplete.sqlite3")
        group_id = incomplete_accounts.create_group({"group_name": "未完成五开"})
        account_id = incomplete_accounts.upsert_account(
            group_id, 1, {"character_name": "单角色", "sect": "无底洞", "status": "ACTIVE"}
        )
        incomplete_accounts.save_sections_snapshot(
            account_id, {"character": {"level": 109}}
        )

        def forbidden_client():
            raise AssertionError("资料不完整时不应调用模型")

        engine = AIAnalysisEngine(
            incomplete_accounts,
            FakeKnowledgeRepository(),
            self.analysis,
            client_factory=forbidden_client,
        )
        result = engine.run(group_id, self.goal, self.model_profile_id)
        self.assertEqual("BLOCKED", result["status"])
        self.assertTrue(any("正好包含5个参战账号" in item for item in result["validation"]["errors"]))


if __name__ == "__main__":
    unittest.main()
