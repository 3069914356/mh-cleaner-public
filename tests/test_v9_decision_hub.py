from __future__ import annotations

import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from mh_growth_assistant.analysis_database import ANALYSIS_SCHEMA_VERSION, initialize_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.v7_advisor import ErrorLearningV2Service, InvestmentSimulatorService, TeamOperationsService
from mh_growth_assistant.v8_advisor import (
    DecisionQualityAssessmentService,
    FiveOpenOperationsDataService,
    LongTermMemoryCenterService,
    MultiAdvisorTeamService,
    OperationsRiskService,
    PersonalOperationsArchiveService,
    PredictionEngine,
)
from mh_growth_assistant.v9_decision_hub import (
    AdvisorTeamCollaborationV9,
    DecisionResultValidationService,
    OfflineCapabilityService,
    PersonalStrategyAdvisorService,
    ProactiveProblemDiscoveryV2,
    ProjectAutoMaintenanceCenter,
    RealOperationsDataCenterV9,
    SmartDecisionSimulatorV2,
    StrategicGoalPlanningService,
    TeamStrategyCenterService,
    V9DecisionHubOrchestrator,
    format_v9_decision_hub,
)


class _Context:
    def __init__(self, *, complete: bool = False) -> None:
        self.complete = complete
        self.calls = 0

    def build(self, group_id: int, **kwargs):
        self.calls += 1
        return {
            "source_signature": "facts-v9-complete" if self.complete else "facts-v9-gaps",
            "current_growth_stage": "109基础完善期",
            "maximum_shortfall": "修炼" if not self.complete else "经营收益需要验证",
            "five_account_efficiency": {
                "score": 74,
                "grade": "B",
                "gaps": [] if self.complete else ["2号修炼", "1号灵饰数字"],
            },
            "equipment_scores": [
                {"slot_no": 1, "score": 68},
                {"slot_no": 2, "score": 76},
            ],
            "daily_advisor_summary": {
                "recommendations": [
                    {"project": "优先核对2号修炼", "reason": "当前事实支持"},
                    {"project": "补全灵饰数字", "reason": "影响横向比较"},
                    {"project": "保留运营游戏币", "reason": "控制现金流"},
                ],
                "not_recommended": ["没有成交价时不做大额采购"],
            },
            "active_growth_management": {
                "dynamic_growth_route": {
                    "current_team_level": 109,
                    "target_level": 129,
                    "target_label": "条件满足后评估129",
                    "one_month": ["补修炼"],
                    "three_months": ["复核装备与宝宝"],
                    "long_term": "仅在前置条件满足后评估129",
                    "focuses": ["补修炼", "补灵饰数字", "补宝宝资质"],
                    "source_documents": ["129生态规则"] if self.complete else [],
                }
            },
            "investment_analysis": {
                "policy": "零人民币、游戏币循环养号",
                "warehouse_assets": {"idle_count": 2},
                "cash_flow": {},
            },
            "recent_changes": {"fact_updates": [], "investments": []},
            "risk_reminders": ["价格样本不足时不做精准估值"],
            "confirmed_user_profile": {"profile_count": 0},
        }


class _Completion:
    def build(self, group_id: int):
        return {
            "reminders": [
                {"account_id": 1, "account_name": "1号", "missing": ["人物伤害", "宝宝成长"]}
            ]
        }


class _ProjectHealth:
    def build(self, environment: str):
        return {
            "database_integrity_ok": True,
            "database_count": 9,
            "backup": {"ok": True, "latest_backup": "backup-v9"},
            "governance_files": {
                "AGENTS.md": True,
                "PROJECT_GOVERNANCE.md": True,
                "PROJECT_STATE.json": True,
                "PROJECT_MAP.md": True,
                "CHANGELOG.md": True,
                "BACKUP_GUIDE.md": True,
            },
            "project_version": "V8.0",
        }


class V9DecisionHubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "V9测试五开", "server_name": "威海卫", "strategic_goal": "SELL_GROWTH"}
        )
        account_id = self.accounts.upsert_account(
            self.group_id, 1,
            {"character_name": "执念", "sect": "普陀山", "status": "ACTIVE"},
        )
        self.accounts.save_sections_snapshot(
            account_id,
            {
                "character": {"level": 109, "hp": 4200},
                "equipment": [{"slot": "武器", "damage_stat": 380}],
                "pets": [{"pet_name": "吸血鬼", "skill_count": 5}],
                "cultivation": {"attack_cultivation": 5},
            },
        )
        self.context = _Context()
        self.profiles = UserBehaviorProfileService(self.analysis)
        self.memory = LongTermMemoryCenterService(self.analysis, self.profiles)
        self.team_route = TeamOperationsService(self.context)
        self.v8_operations = FiveOpenOperationsDataService(self.analysis)
        self.operations = RealOperationsDataCenterV9(self.v8_operations)
        self.quality = DecisionQualityAssessmentService(self.analysis)
        self.error_learning = ErrorLearningV2Service(self.analysis)
        self.validation = DecisionResultValidationService(
            self.analysis, self.quality, self.error_learning
        )
        self.goal = StrategicGoalPlanningService(
            self.analysis, self.memory, self.team_route
        )
        self.v7_simulator = InvestmentSimulatorService(self.context)
        self.strategy = TeamStrategyCenterService(
            self.analysis, self.context, self.team_route, self.operations
        )
        self.simulator = SmartDecisionSimulatorV2(
            self.analysis, self.context, self.v7_simulator
        )
        self.predictions = PredictionEngine(self.analysis, self.context)
        self.risks = OperationsRiskService(self.analysis)
        self.v8_team = MultiAdvisorTeamService(self.analysis)
        self.v9_team = AdvisorTeamCollaborationV9(self.analysis, self.v8_team)
        self.problem = ProactiveProblemDiscoveryV2(self.analysis, _Completion())
        self.archive = PersonalOperationsArchiveService(self.accounts)
        self.personal = PersonalStrategyAdvisorService(
            self.memory, self.goal, self.strategy, self.archive
        )
        self.offline = OfflineCapabilityService(self.analysis, self.operations, self.quality)
        self.project_root = self.root / "project"
        self.project_root.mkdir()
        (self.project_root / "PROJECT_STATE.json").write_text(
            '{"product":{"release_line":"V8.0"},"latest_verified_test":{"suite":"unit","failed":0}}',
            encoding="utf-8",
        )
        self.maintenance = ProjectAutoMaintenanceCenter(
            self.analysis, _ProjectHealth(), self.project_root
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_schema_29_extends_v8_without_fact_tables(self) -> None:
        self.assertEqual(29, ANALYSIS_SCHEMA_VERSION)
        with closing(sqlite3.connect(self.analysis.database_path)) as connection:
            version = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
            tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(five_open_operating_metrics)"
                ).fetchall()
            }
        self.assertEqual("29", version)
        self.assertTrue(
            {
                "strategic_goal_plans", "strategy_comparison_runs",
                "decision_simulation_runs", "decision_validation_events",
                "proactive_issue_findings", "project_health_snapshots",
            }.issubset(tables)
        )
        self.assertTrue(
            {"resource_consumption_game_coin_wan", "resource_consumption_json", "source_evidence_json"}.issubset(columns)
        )

    def test_02_schema_migrates_27_to_29_and_rejects_newer(self) -> None:
        path = self.root / "schema-27.sqlite3"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE analysis_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("INSERT INTO analysis_meta VALUES('schema_version','27')")
            connection.commit()
        initialize_analysis_database(path)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(
                "29", connection.execute(
                    "SELECT value FROM analysis_meta WHERE key='schema_version'"
                ).fetchone()[0]
            )
            self.assertEqual("ok", connection.execute("PRAGMA integrity_check").fetchone()[0])
        newer = self.root / "schema-99.sqlite3"
        with closing(sqlite3.connect(newer)) as connection:
            connection.execute("CREATE TABLE analysis_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            connection.execute("INSERT INTO analysis_meta VALUES('schema_version','99')")
            connection.commit()
        with self.assertRaisesRegex(RuntimeError, "版本不兼容"):
            initialize_analysis_database(newer)

    def test_03_real_operations_requires_complete_fields_for_profit(self) -> None:
        today = date.today()
        self.operations.record_confirmed(
            self.group_id,
            metric_date=(today - timedelta(days=1)).isoformat(),
            daily_income_game_coin_wan=200,
            input_cost_game_coin_wan=30,
            time_minutes=180,
        )
        incomplete = self.operations.build(self.group_id)
        self.assertIsNone(incomplete["latest_profit_game_coin_wan"])
        self.assertIn(
            "resource_consumption_game_coin_wan",
            incomplete["data_quality"]["missing_fields"],
        )
        saved = self.operations.record_confirmed(
            self.group_id,
            metric_date=today.isoformat(),
            daily_income_game_coin_wan=220,
            input_cost_game_coin_wan=30,
            resource_consumption_game_coin_wan=10,
            resource_consumption={"符石": 4},
            source_evidence=[{"type": "USER_RECORD"}],
            time_minutes=180,
        )
        self.assertEqual({"符石": 4}, saved["resource_consumption"])
        result = self.operations.build(self.group_id)
        self.assertEqual(180.0, result["latest_profit_game_coin_wan"])
        self.assertEqual(60.0, result["profit_per_hour_game_coin_wan"])
        self.assertEqual("COMPLETE", result["data_quality"]["status"])

    def test_04_goal_decomposition_requires_confirmed_memory(self) -> None:
        waiting = self.goal.build(self.group_id)
        self.assertEqual("WAITING_CONFIRMED_GOAL", waiting["status"])
        candidate = self.memory.create_candidate(
            self.group_id,
            category="LONG_TERM_GOAL",
            title="109稳定后再评估129",
            content={"goal": "先完善109，再按条件评估129"},
            source_ref_id="v9-goal",
        )
        still_waiting = self.goal.build(self.group_id)
        self.assertEqual("WAITING_CONFIRMED_GOAL", still_waiting["status"])
        self.memory.confirm(int(candidate["memory_id"]))
        planned = self.goal.build(self.group_id)
        self.assertEqual([1, 3, 6], [row["horizon_months"] for row in planned["stages"]])
        self.assertTrue(all(row["budget_game_coin_wan"] is None for row in planned["stages"]))
        self.assertFalse(planned["stage_is_daily_task"])

    def test_05_validation_loop_only_learns_confirmed_results(self) -> None:
        created = self.validation.create_recommendation(
            self.group_id,
            recommendation="先核对修炼",
            source="V9_TEST",
            evidence=[{"source": "account_fact"}],
        )
        outcome_id = int(created["outcome"]["decision_outcome_id"])
        self.assertEqual(0, self.validation.summary(self.group_id)["confirmed_count"])
        self.validation.record_execution(
            outcome_id, group_id=self.group_id, user_execution="已核对修炼"
        )
        result = self.validation.confirm_result(
            outcome_id,
            group_id=self.group_id,
            user_choice="已执行",
            actual_result="原建议有误，应先补资料",
            rating="ERROR",
            question="下一步提升什么",
        )
        self.assertTrue(result["error_candidate"]["requires_confirmation"])
        self.assertFalse(result["error_candidate_auto_confirmed"])
        events = self.analysis.list_decision_validation_events(outcome_id)
        self.assertEqual(
            ["RECOMMENDATION_CREATED", "EXECUTION_RECORDED", "RESULT_CONFIRMED", "EVALUATED", "ERROR_CANDIDATE_CREATED"],
            [row["event_type"] for row in events],
        )
        self.assertEqual(1, self.validation.summary(self.group_id)["confirmed_count"])

    def test_06_strategy_blocks_129_without_verified_prerequisites(self) -> None:
        result = self.strategy.build(self.group_id)
        upgrade = next(row for row in result["route_options"] if row["route_code"] == "UPGRADE_129")
        self.assertFalse(upgrade["eligible"])
        self.assertFalse(result["recommendation"]["upgrade_129_recommended"])
        self.assertIn("缺少129已审核前置规则", result["limitations"])

    def test_07_simulator_separates_facts_calculations_predictions(self) -> None:
        result = self.simulator.build(
            self.group_id,
            scenario_type="CULTIVATION",
            question="500万点修是否合适",
            candidate={"cost_game_coin_wan": 500},
        )
        self.assertEqual(["facts", "calculations", "predictions"], result["layers_separated"])
        self.assertEqual("FORMULA_OR_INPUT_MISSING", result["calculations"]["calculation_status"])
        self.assertIsNone(result["calculations"]["short_term_numeric_return"])
        self.assertFalse(result["predictions"]["guaranteed"])

    def test_08_problem_discovery_and_offline_capability_are_local(self) -> None:
        goal = self.goal.build(self.group_id, persist=False)
        operations = self.operations.build(self.group_id)
        context = self.context.build(self.group_id)
        problems = self.problem.build(
            self.group_id, context=context, operations=operations,
            goal_plan=goal, persist=True,
        )
        types = {row["issue_type"] for row in problems["active"]}
        self.assertTrue({"DATA_GAP", "STAGNATION", "WASTE", "OMISSION"}.issubset(types))
        offline = self.offline.build(self.group_id)
        self.assertTrue(offline["available_without_external_model"]["history_query"])
        self.assertFalse(offline["external_model_called"])

    def test_09_team_has_five_roles_and_single_final_output(self) -> None:
        context = self.context.build(self.group_id)
        operations = self.operations.build(self.group_id)
        goal = self.goal.build(self.group_id, persist=False)
        strategy = self.strategy.build(self.group_id, context=context, persist=False)
        problems = self.problem.build(
            self.group_id, context=context, operations=operations,
            goal_plan=goal, persist=False,
        )
        prediction = self.predictions.build(self.group_id, context=context, persist=False)
        risk = self.risks.build(
            self.group_id, context=context, operations=operations, persist=False
        )
        result = self.v9_team.build(
            self.group_id,
            question="下一步怎么经营",
            context=context,
            prediction=prediction,
            operations=operations,
            memory=self.memory.build(self.group_id),
            risks=risk,
            strategy=strategy,
            problems=problems,
        )
        self.assertEqual(5, len(result["advisor_roles"]))
        self.assertIn("risk_advisor", result["specialist_outputs"])
        self.assertTrue(result["display_output"]["single_final_output"])
        self.assertFalse(result["specialist_output_visible_to_user"])

    def test_10_project_maintenance_persists_read_only_snapshot(self) -> None:
        result = self.maintenance.build("test", persist=True)
        self.assertEqual(100.0, result["health_score"])
        self.assertEqual("优", result["health_grade"])
        self.assertTrue(result["read_only_checks"])
        self.assertFalse(result["automatic_restore"])
        self.assertEqual(1, len(self.analysis.list_project_health_snapshots(environment="test")))

    def test_11_full_hub_is_fast_readable_and_analysis_only(self) -> None:
        orchestrator = V9DecisionHubOrchestrator(
            advisor_context_service=self.context,
            memory_service=self.memory,
            prediction_service=self.predictions,
            operations_service=self.operations,
            goal_service=self.goal,
            validation_service=self.validation,
            strategy_service=self.strategy,
            simulator_service=self.simulator,
            personal_strategy_service=self.personal,
            problem_service=self.problem,
            offline_service=self.offline,
            team_service=self.v9_team,
            project_maintenance_service=self.maintenance,
            v8_risk_service=self.risks,
            environment="test",
        )
        started = time.perf_counter()
        payload = orchestrator.build(self.group_id, persist=True)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 2.0)
        self.assertEqual(10, payload["module_count"])
        self.assertFalse(payload["safety"]["account_facts_mutated"])
        self.assertFalse(payload["safety"]["asset_ids_mutated"])
        self.assertFalse(payload["safety"]["investment_records_mutated"])
        text = format_v9_decision_hub(payload)
        self.assertIn("【总顾问结论】", text)
        self.assertIn("【推荐经营路线】", text)
        self.assertIn("不会根据账号配置猜测收益", text)


if __name__ == "__main__":
    unittest.main()
