from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.ai_memory import AIMemoryManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import (
    AssetRepositoryV1,
    DataQualityService,
    InvestmentDecisionEngine,
    LongTermRiskService,
    PurchaseDecisionService,
    QueryRouter,
    SessionSummaryBuilder,
    StructuredAccountAPI,
)
from mh_growth_assistant.database import SCHEMA_VERSION, connect_database
from mh_growth_assistant.formula_database import FormulaRepository
from mh_growth_assistant.knowledge_database import initialize_knowledge_database
from mh_growth_assistant.repository import GrowthRepository


class V100CoreArchitectureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.account_db = root / "account.sqlite3"
        self.analysis_db = root / "analysis.sqlite3"
        self.knowledge_db = initialize_knowledge_database(root / "knowledge.sqlite3")
        self.formula_db = root / "formula.sqlite3"
        self.repository = GrowthRepository(self.account_db)
        self.analysis = AnalysisRepository(self.analysis_db)
        self.group_id = self.repository.create_group(
            {"group_name": "测试109五开", "server_name": "威海卫", "strategic_goal": "SELL_GROWTH"}
        )
        self.account_id = self.repository.upsert_account(
            self.group_id,
            2,
            {
                "character_name": "龙V傲云0003", "sect": "天宫",
                "role_position": "输出", "account_type": "参战账号",
            },
        )
        self.source = {
            "source_file_name": "2号龙V傲云0003.md",
            "source_file_path": "E:/开发者/梦幻西游/威海卫/账号属性/2号龙V傲云0003.md",
            "source_file_type": ".md",
            "source_file_hash": "abc123",
            "parsed_content_types": "人物,装备,宝宝,修炼",
        }
        self.first = self.repository.save_sections_snapshot(
            self.account_id,
            {
                "identity": {
                    "character_name": "龙V傲云0003", "server_name": "威海卫",
                    "sect": "天宫", "slot_no": 2, "account_type": "参战账号",
                },
                "character": {"level": 109, "damage": 1234, "defense": 888, "speed": 520},
                "equipment": [
                    {"slot": "武器", "item_name": "测试武器", "item_level": 100, "damage_stat": 325},
                    {"slot": "项链", "item_name": "测试项链", "item_level": 100, "spirit_stat": 104},
                ],
                "pets": [
                    {
                        "pet_name": "任务攻宠", "pet_type": "攻宠", "pet_level": 109,
                        "growth": 1.25, "attack_qualification": 1450,
                        "skill_count": 5, "skill_names": "连击,必杀,偷袭,夜战,吸血",
                    }
                ],
                "pet_equipment": [
                    {"equipment_type": "项圈", "item_name": "任务宠项圈", "damage_stat": 22}
                ],
                "cultivation": {"attack_cultivation": 5, "defense_cultivation": 7},
                "resources": {"game_coin_wan": 5000, "reserve_coin_wan": 3000},
            },
            source_type="ACCOUNT_FACT",
            source_priority=100,
            import_batch_key="V100-TEST",
            source_links=[self.source],
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_schema_and_lineage(self):
        self.assertEqual(13, SCHEMA_VERSION)
        with connect_database(self.account_db) as connection:
            lineage = connection.execute("SELECT * FROM data_lineage_records").fetchall()
            current = connection.execute("SELECT * FROM account_current_states").fetchone()
            architecture_version = connection.execute(
                "SELECT value FROM schema_meta WHERE key='v1_architecture_version'"
            ).fetchone()["value"]
        self.assertEqual(1, len(lineage))
        self.assertEqual(str(self.first["snapshot_id"]), lineage[0]["entity_id"])
        self.assertEqual(self.first["snapshot_id"], current["snapshot_id"])
        self.assertEqual("1", architecture_version)

    def test_02_structured_account_api_reads_current_numbers(self):
        api = StructuredAccountAPI(self.repository)
        api.begin_request()
        character = api.get_character(self.account_id)
        equipment = api.get_equipment(self.account_id)
        pet = api.get_pet(self.account_id)
        xiulian = api.get_xiulian(self.account_id)
        self.assertEqual(1234, character["character"]["damage"])
        self.assertEqual(325, equipment["items"][0]["damage_stat"])
        self.assertEqual(1450, pet["items"][0]["attack_qualification"])
        self.assertEqual(5, xiulian["cultivation"]["attack_cultivation"])

    def test_03_query_router_limits_sources(self):
        router = QueryRouter()
        account = router.route("我的2号账号当前属性")
        knowledge = router.route("109五开副本攻略")
        price = router.route("这件装备价格贵不贵")
        investment = router.route("这件武器值得买吗，回本如何")
        self.assertEqual(("account_current",), account.required_sources)
        self.assertNotIn("level_guides", account.required_sources)
        self.assertEqual("KNOWLEDGE", knowledge.primary_type)
        self.assertEqual("PRICE", price.primary_type)
        self.assertEqual("EQUIPMENT_DECISION", investment.primary_type)

    def test_04_asset_id_is_stable_and_names_are_not_keys(self):
        assets = AssetRepositoryV1(self.account_db)
        before = assets.list_current(group_id=self.group_id, account_id=self.account_id)
        self.assertEqual(4, len(before))
        self.assertEqual(4, len({item["asset_id"] for item in before}))
        repeated = self.repository.save_sections_snapshot(
            self.account_id,
            {"character": {"level": 109, "damage": 1234, "defense": 888, "speed": 520}},
            source_type="ACCOUNT_FACT", source_priority=100,
            import_batch_key="V100-REPEAT", source_links=[self.source],
        )
        after = assets.list_current(group_id=self.group_id, account_id=self.account_id)
        self.assertEqual({item["asset_id"] for item in before}, {item["asset_id"] for item in after})
        self.assertNotEqual(self.first["snapshot_id"], repeated["snapshot_id"])

    def test_05_replacement_keeps_old_asset_history(self):
        assets = AssetRepositoryV1(self.account_db)
        old_weapon = next(item for item in assets.list_current(group_id=self.group_id) if item["slot_or_usage"] == "武器")
        self.repository.save_sections_snapshot(
            self.account_id,
            {"equipment": [
                {"slot": "武器", "item_name": "新武器", "item_level": 110, "damage_stat": 407},
                {"slot": "项链", "item_name": "测试项链", "item_level": 100, "spirit_stat": 104},
            ]},
            source_type="REALTIME", source_priority=95,
        )
        current = assets.list_current(group_id=self.group_id)
        new_weapon = next(item for item in current if item["slot_or_usage"] == "武器")
        self.assertNotEqual(old_weapon["asset_id"], new_weapon["asset_id"])
        self.assertTrue(any(item["event_type"] == "REPLACED" for item in assets.history(old_weapon["asset_id"])))

    def test_06_formula_engine_only_executes_reviewed_or_system_formula(self):
        formulas = FormulaRepository(self.formula_db, self.knowledge_db)
        ids = formulas.seed_v1_system_formulas()
        result = formulas.calculate(ids["numeric_delta"], {"current": 325, "target": 407})
        self.assertEqual(82, result["result_value"])
        pending = formulas.add_candidate(
            category="修炼成本公式", formula_name="未审核修炼候选", expression="target-current",
            variables={"target": "", "current": ""}, source_type="攻略知识库",
            source_reference="document_id:TEST",
        )
        with self.assertRaisesRegex(ValueError, "未通过自动审核"):
            formulas.calculate(pending, {"target": 8, "current": 5})

    def test_07_investment_comparison_and_cash_flow(self):
        engine = InvestmentDecisionEngine()
        result = engine.compare(
            available_game_coin_wan=5000,
            reserve_floor_game_coin_wan=1000,
            options=[
                {"option_id": "A", "cost_game_coin_wan": 500, "expected_value_gain_game_coin_wan": 800},
                {"option_id": "B", "cost_game_coin_wan": 2000, "expected_value_gain_game_coin_wan": 2500},
                {"option_id": "C", "cost_game_coin_wan": 4800, "expected_value_gain_game_coin_wan": 8000},
            ],
        )
        self.assertEqual("A", result["recommended_option"])
        self.assertEqual("BLOCKED", result["options"][2]["cash_flow"]["status"])
        analysis_id = self.analysis.save_investment_analysis(
            group_id=self.group_id, result=result, available_game_coin_wan=5000,
            reserve_floor_game_coin_wan=1000,
        )
        self.assertGreater(analysis_id, 0)

    def test_08_valuation_separates_liquid_bound_and_risk(self):
        value = InvestmentDecisionEngine.valuation(
            liquid_game_coin_wan=3000, bound_game_coin_wan=2000,
            operating_cash_game_coin_wan=1000, risk_discount_rate=0.1,
        )
        self.assertEqual(500, value["risk_discount_game_coin_wan"])
        self.assertEqual(5500, value["adjusted_total_game_coin_wan"])

    def test_09_purchase_decision_rejects_d_budget_and_cash_shortage(self):
        result = PurchaseDecisionService().analyze(
            item={"item_name": "鞋子", "server_name": "威海卫", "game_coin_price_wan": 4500},
            current_account={"account_id": self.account_id},
            compatibility={"allowed": True},
            available_game_coin_wan=5000,
            reserve_floor_game_coin_wan=1000,
            price_samples=[
                {"price_record_id": 1, "server_name": "威海卫", "game_coin_amount_wan": 3000, "credibility_grade": "A", "status": "ACTIVE"},
                {"price_record_id": 2, "server_name": "威海卫", "game_coin_amount_wan": 3200, "credibility_grade": "D", "status": "ACTIVE"},
            ],
        )
        self.assertEqual("BLOCKED", result["cash_flow"]["status"])
        self.assertEqual(1, result["price_reference"]["sample_count"])
        self.assertEqual("DO_NOT_BUY", result["decision"])

    def test_10_quality_issues_wait_for_confirmation(self):
        service = DataQualityService(self.account_db)
        findings = service.validate_snapshot(self.account_id, {"character": {"level": 999}})
        ids = service.persist(findings)
        self.assertEqual(1, len(ids))
        with connect_database(self.account_db) as connection:
            row = connection.execute("SELECT * FROM data_quality_issues").fetchone()
        self.assertEqual("PENDING", row["status"])
        self.assertEqual("999", row["observed_value"])

    def test_11_session_summary_preserves_numbers_and_corrections(self):
        messages = [
            {"message_id": index, "role": "user", "content": f"记录{index}：投入{index * 100}万"}
            for index in range(1, 12)
        ]
        messages[2]["content"] += "，我确认更正为350万，snapshot_id:47"
        summary = SessionSummaryBuilder().build(messages, window=4)
        self.assertEqual(7, summary["summarized_message_count"])
        self.assertTrue(any("snapshot_id:47" in item for item in summary["preserved_facts"]))
        self.assertTrue(summary["user_corrections"])

    def test_12_l3_memory_reuses_core_until_snapshot_changes(self):
        memory = AIMemoryManager(self.repository, self.analysis)
        first = memory.ensure_long_term_memory(self.group_id)
        second = memory.ensure_long_term_memory(self.group_id)
        self.assertFalse(first["process_cache_hit"])
        self.assertTrue(second["process_cache_hit"])
        self.repository.save_sections_snapshot(
            self.account_id, {"character": {"level": 109, "damage": 1300}},
            source_type="REALTIME", source_priority=95,
        )
        third = memory.ensure_long_term_memory(self.group_id)
        self.assertFalse(third["process_cache_hit"])

    def test_13_material_risks_are_not_daily_tasks(self):
        service = LongTermRiskService()
        alerts = service.inspect(
            group_id=self.group_id, operating_cash_game_coin_wan=1000,
            planned_outflow_game_coin_wan=900, reserve_floor_game_coin_wan=500,
            pending_quality_issues=4,
        )
        self.assertEqual(2, len(alerts))
        self.assertTrue(all("任务" not in item["title"] for item in alerts))
        ids = service.persist(self.account_db, alerts)
        self.assertEqual(2, len(ids))


if __name__ == "__main__":
    unittest.main()
