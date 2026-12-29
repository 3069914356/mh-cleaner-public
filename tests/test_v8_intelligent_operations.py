from __future__ import annotations

import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from mh_growth_assistant.analysis_database import (
    ANALYSIS_SCHEMA_VERSION,
    initialize_analysis_database,
)
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.v8_advisor import (
    AutomaticReviewService,
    DecisionQualityAssessmentService,
    FiveOpenOperationsDataService,
    LongTermMemoryCenterService,
    MultiAdvisorTeamService,
    OperationsRiskService,
    PersonalOperationsArchiveService,
    PredictionEngine,
    V8AdvisorOrchestrator,
    format_memory_center,
    format_review_center,
    format_v8_operating_summary,
)


class _Context:
    def __init__(self) -> None:
        self.calls = 0

    def build(self, group_id: int, **kwargs):
        self.calls += 1
        return {
            "source_signature": "facts-v8",
            "current_growth_stage": "109基础完善期",
            "maximum_shortfall": "2号修炼低于队伍其他输出位",
            "five_account_efficiency": {
                "score": 72,
                "grade": "B",
                "gaps": ["2号修炼", "1号灵饰数字"],
            },
            "equipment_scores": [
                {"slot_no": 1, "score": 68},
                {"slot_no": 2, "score": 72},
                {"slot_no": 3, "score": 80},
            ],
            "pet_scores": [{"slot_no": 1, "score": 60}],
            "daily_advisor_summary": {
                "recommendations": [
                    {
                        "account_slot": 2,
                        "account_name": "龙V傲云0003",
                        "project": "人物攻修当前5，阶段核对线8",
                        "reason": "当前事实支持",
                    },
                    {
                        "account_slot": 1,
                        "account_name": "执念莫有情",
                        "project": "补全灵饰数字",
                        "reason": "影响横向比较",
                    },
                    {"project": "保留运营游戏币", "reason": "控制现金流风险"},
                ],
                "not_recommended": ["没有成交价时不做大额采购"],
            },
            "active_growth_management": {
                "dynamic_growth_route": {
                    "current_team_level": 109,
                    "target_level": 129,
                    "focuses": ["补修炼", "补灵饰数字", "补宝宝资质"],
                }
            },
            "investment_analysis": {
                "policy": "零人民币、游戏币循环养号",
                "warehouse_assets": {"idle_count": 2},
            },
            "recent_changes": {"fact_updates": [], "investments": []},
            "risk_reminders": ["价格样本不足时不做精准估值"],
        }


class _InvestmentSimulator:
    def build(self, group_id: int, *, question: str = ""):
        return {
            "version": "V7_INVESTMENT_SIMULATOR_2",
            "budget_game_coin_wan": 500.0,
            "options": [
                {"code": "A", "input": "修炼", "expected": "稳定提升", "risk": "低"},
                {"code": "B", "input": "装备", "expected": "依赖成交价", "risk": "中"},
                {"code": "C", "input": "宝宝", "expected": "依赖资质技能", "risk": "中"},
            ],
        }


class V8IntelligentOperationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.group_id = self.accounts.create_group(
            {
                "group_name": "V8测试五开",
                "server_name": "威海卫",
                "strategic_goal": "SELL_GROWTH",
            }
        )
        account_id = self.accounts.upsert_account(
            self.group_id,
            1,
            {"character_name": "执念", "sect": "普陀山", "status": "ACTIVE"},
        )
        self.accounts.save_sections_snapshot(
            account_id,
            {
                "character": {"level": 109, "hp": 4200},
                "cultivation": {"attack_cultivation": 5},
            },
        )
        self.profiles = UserBehaviorProfileService(self.analysis)
        self.memory = LongTermMemoryCenterService(self.analysis, self.profiles)
        self.context = _Context()
        self.predictions = PredictionEngine(self.analysis, self.context)
        self.operations = FiveOpenOperationsDataService(self.analysis)
        self.reviews = AutomaticReviewService(self.analysis, self.operations)
        self.team = MultiAdvisorTeamService(self.analysis)
        self.quality = DecisionQualityAssessmentService(self.analysis)
        self.risks = OperationsRiskService(self.analysis)
        self.archive = PersonalOperationsArchiveService(self.accounts)
        self.orchestrator = V8AdvisorOrchestrator(
            advisor_context_service=self.context,
            memory_service=self.memory,
            prediction_service=self.predictions,
            operations_service=self.operations,
            review_service=self.reviews,
            advisor_team_service=self.team,
            decision_quality_service=self.quality,
            risk_service=self.risks,
            archive_service=self.archive,
            investment_simulator_service=_InvestmentSimulator(),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_schema_29_keeps_v8_tables(self) -> None:
        self.assertEqual(29, ANALYSIS_SCHEMA_VERSION)
        with closing(sqlite3.connect(self.analysis.database_path)) as connection:
            version = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        self.assertEqual("29", version)
        self.assertTrue(
            {
                "long_term_memory_registry",
                "operating_predictions",
                "five_open_operating_metrics",
                "advisor_review_records",
                "advisor_collaboration_runs",
                "advisor_decision_outcomes",
                "operations_risk_alerts",
            }.issubset(tables)
        )

    def test_02_schema_migrates_24_and_26_and_rejects_newer(self) -> None:
        for old_version in (24, 26):
            path = self.root / f"old-{old_version}.sqlite3"
            with closing(sqlite3.connect(path)) as connection:
                connection.execute(
                    "CREATE TABLE analysis_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
                )
                connection.execute(
                    "INSERT INTO analysis_meta(key,value) VALUES('schema_version',?)",
                    (str(old_version),),
                )
                connection.commit()
            initialize_analysis_database(path)
            with closing(sqlite3.connect(path)) as connection:
                version = connection.execute(
                    "SELECT value FROM analysis_meta WHERE key='schema_version'"
                ).fetchone()[0]
                check = connection.execute("PRAGMA integrity_check").fetchone()[0]
            self.assertEqual("29", version)
            self.assertEqual("ok", check)

        newer = self.root / "newer.sqlite3"
        with closing(sqlite3.connect(newer)) as connection:
            connection.execute(
                "CREATE TABLE analysis_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO analysis_meta(key,value) VALUES('schema_version','99')"
            )
            connection.commit()
        with self.assertRaisesRegex(RuntimeError, "版本不兼容"):
            initialize_analysis_database(newer)
        with closing(sqlite3.connect(newer)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        self.assertEqual({"analysis_meta"}, tables)

    def test_03_memory_requires_confirmation_and_supports_revoke_delete(self) -> None:
        candidate = self.memory.create_candidate(
            self.group_id,
            category="LONG_TERM_GOAL",
            title="长期目标",
            content={"target": "条件满足后再评估129"},
            source_ref_id="chat-1",
        )
        before = self.memory.build(self.group_id)
        self.assertEqual(1, before["candidates"]["count"])
        self.assertEqual([], before["confirmed_context"]["goals"])
        confirmed = self.memory.confirm(candidate["memory_id"])
        self.assertEqual("CONFIRMED", confirmed["status"])
        after = self.memory.build(self.group_id)
        self.assertEqual(1, len(after["confirmed_context"]["goals"]))
        revoked = self.memory.revoke(candidate["memory_id"])
        self.assertEqual("ABANDONED", revoked["status"])

        second = self.memory.create_candidate(
            self.group_id,
            category="FIXED_PREFERENCE",
            title="稳健偏好",
            content={"preference": "优先性价比并保留运营资金"},
            source_ref_id="chat-2",
        )
        deleted = self.memory.delete(second["memory_id"])
        self.assertTrue(deleted["deleted_at"])
        events = self.analysis.list_long_term_memory_events(second["memory_id"])
        self.assertEqual(["CANDIDATE_CREATED", "DELETED"], [row["event_type"] for row in events])
        self.assertIn("候选不会影响正式分析", format_memory_center(self.memory.build(self.group_id)))

    def test_04_prediction_separates_facts_calculations_and_predictions(self) -> None:
        result = self.predictions.build(self.group_id)
        self.assertEqual([1, 3, 6], [row["horizon_months"] for row in result["horizons"]])
        for row in result["horizons"]:
            self.assertTrue(row["facts"])
            self.assertTrue(row["calculations"])
            self.assertTrue(row["predictions"])
            self.assertIn("预计", row["predictions"]["efficiency"])
            self.assertTrue(row["risks"])
        self.assertEqual(9, len(self.analysis.list_operating_predictions(self.group_id)))
        self.assertFalse(result["guaranteed_result"])

    def test_05_confirmed_operations_build_day_week_month_without_fake_zero(self) -> None:
        target = date.today()
        self.operations.record_confirmed(
            self.group_id,
            metric_date=(target - timedelta(days=1)).isoformat(),
            daily_income_game_coin_wan=120,
            input_cost_game_coin_wan=20,
            time_minutes=180,
            efficiency_score=70,
            source="UNTRUSTED_OVERRIDE",
        )
        self.operations.record_confirmed(
            self.group_id,
            metric_date=target.isoformat(),
            daily_income_game_coin_wan=150,
            input_cost_game_coin_wan=30,
            activity_income_game_coin_wan=50,
            time_minutes=160,
            efficiency_score=74,
        )
        rows = self.analysis.list_five_open_operating_metrics(self.group_id)
        self.assertTrue(all(row["source"] == "USER_CONFIRMED" for row in rows))
        result = self.operations.build(self.group_id, target_date=target)
        self.assertEqual(150.0, result["daily_report"]["income_game_coin_wan"])
        self.assertEqual(270.0, result["weekly_report"]["income_game_coin_wan"])
        self.assertEqual(4.0, result["weekly_report"]["efficiency_change"])
        self.assertTrue(result["monthly_report"]["missing_days_are_not_zero"])

    def test_06_review_and_decision_quality_need_confirmed_result(self) -> None:
        pending = self.quality.create_pending(
            self.group_id,
            recommendation="优先核对2号修炼",
            source="V8_CHIEF_ADVISOR",
        )
        self.assertEqual(0, self.quality.summary(self.group_id)["confirmed_count"])
        confirmed = self.quality.confirm_result(
            pending["decision_outcome_id"],
            user_choice="已执行",
            final_result="账号事实已由用户另行确认更新",
            rating="CORRECT",
        )
        self.assertEqual("CORRECT", confirmed["quality_rating"])
        review = self.reviews.build(self.group_id, period_type="DAY")
        self.assertEqual(1, review["result"]["confirmed_outcomes"])
        self.assertIn("【复盘周期】", format_review_center(review))

    def test_07_risks_and_multi_advisor_cross_check_have_single_final(self) -> None:
        context = self.context.build(self.group_id)
        operations = self.operations.build(self.group_id)
        risk = self.risks.build(
            self.group_id, context=context, operations=operations, persist=True
        )
        self.assertGreaterEqual(risk["count"], 2)
        prediction = self.predictions.build(self.group_id, context=context, persist=False)
        team = self.team.build(
            self.group_id,
            question="我的五开下一步怎么经营",
            context=context,
            prediction=prediction,
            operations=operations,
            memory=self.memory.build(self.group_id),
            risks=risk,
        )
        self.assertEqual(5, team["advisor_count"])
        self.assertTrue(team["cross_check"]["single_final_output"])
        self.assertFalse(team["duplicate_specialist_output_visible"])
        self.assertEqual("总顾问", team["display_output"]["role"])
        plans = team["display_output"]["recommended_plans"]
        self.assertEqual(
            "2号 龙V傲云0003：人物攻修当前5，阶段核对线8",
            plans[0]["project"],
        )
        self.assertEqual("1号 执念莫有情：补全灵饰数字", plans[1]["project"])

    def test_08_full_orchestrator_is_fast_readable_and_analysis_only(self) -> None:
        started = time.perf_counter()
        payload = self.orchestrator.build(self.group_id)
        elapsed = time.perf_counter() - started
        text = format_v8_operating_summary(payload)
        self.assertLess(elapsed, 1.0)
        self.assertIn("【总顾问结论】", text)
        self.assertIn("【风险预警】", text)
        self.assertEqual(1, text.count("人物攻修当前5，阶段核对线8"))
        self.assertFalse(payload["safety"]["account_facts_mutated"])
        self.assertFalse(payload["safety"]["automatic_permanent_memory"])
        self.assertTrue(payload["personal_operations_archive"]["read_only_aggregation"])
        self.assertEqual(3, len(payload["investment_simulation"]["options"]))
        self.assertEqual(1, self.context.calls)


if __name__ == "__main__":
    unittest.main()
