from __future__ import annotations

import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from mh_growth_assistant.analysis_database import ANALYSIS_SCHEMA_VERSION
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.growth_tasks import GrowthTaskService
from mh_growth_assistant.knowledge_management import KnowledgeManagementService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.model_router import AIModelRouter
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.v6_advisor import (
    AIFeedbackLearningService,
    ActivityAdvisorV6Service,
    AssetAllocationCenterService,
    BackupHealthService,
    CodeInsightService,
    CompletenessReminderService,
    DailyBossBriefingService,
    ExecutionPlanService,
    GrowthPeriodReportService,
    KnowledgeGrowthService,
    format_boss_briefing,
)


class _Context:
    def __init__(self) -> None:
        self.calls = 0

    def build(self, group_id: int, **kwargs):
        self.calls += 1
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        return {
            "source_signature": "facts-v6",
            "current_growth_stage": "109基础完善期",
            "account_facts": {"account_count": 6},
            "recent_changes": {
                "fact_updates": [
                    {"confirmed_at": yesterday, "summary": "2号攻修由5更新为8"}
                ],
                "investments": [],
            },
            "daily_advisor_summary": {
                "health_grade": "良", "health_score": 82,
                "efficiency_grade": "A", "efficiency_score": 78,
                "current_max_issue": "2号修炼仍低于队伍其他输出位",
                "recommendations": [
                    {"project": "继续核对2号修炼", "reason": "当前事实直接支持"},
                    {"project": "补全1号灵饰数字", "reason": "资料缺口影响比较"},
                    {"project": "保留运营游戏币", "reason": "零人民币循环养号"},
                ],
                "important_reminders": ["不使用未确认价格做购买结论"],
            },
        }


class _Diagnostic:
    def diagnose_group(self, group_id: int):
        return {
            "group_id": group_id,
            "account_count": 2,
            "average_readable_percent": 75.0,
            "accounts": [
                {
                    "account_id": 1, "slot_no": 1, "character_name": "执念",
                    "ai_readable_percent": 60.0,
                    "person": {"missing_fields": ["hp"]},
                    "cultivation": {"missing_fields": ["defense_cultivation"]},
                    "equipment": {
                        "character_equipment": {"known": 5},
                        "accessories": {"known": 2},
                    },
                    "pets": {"count": 1},
                },
                {
                    "account_id": 2, "slot_no": 5, "character_name": "曼歌",
                    "ai_readable_percent": 90.0,
                    "person": {"missing_fields": []},
                    "cultivation": {"missing_fields": []},
                    "equipment": {
                        "character_equipment": {"known": 6},
                        "accessories": {"known": 4},
                    },
                    "pets": {"count": 1},
                },
            ],
        }


class _Activity:
    def build(self, group_id: int, target_date=None):
        return {
            "today": [
                {
                    "activity_name": "周末活动", "reward_level": "S",
                    "account_fit": "推荐", "account_fit_reason": "当前五开可参与",
                },
                {
                    "activity_name": "高难挑战", "reward_level": "A",
                    "account_fit": "不推荐", "account_fit_reason": "当前修炼不足",
                },
            ],
            "tomorrow": [],
        }


class _AssetRepository:
    def list_current(self, *, group_id: int):
        return [{"asset_id": "stable-1"}, {"asset_id": "stable-2"}]


class _RuntimeAssets:
    def list_team_assets(self, group_id: int, limit: int = 1000):
        return [
            {
                "team_asset_id": 1, "source_key": "stable-old", "item_name": "旧武器",
                "asset_type": "EQUIPMENT", "status": "RECOMMENDED",
                "recommended_account_id": 3, "notes": "3号有明确数字提升",
            },
            {
                "team_asset_id": 2, "source_key": "stable-gem", "item_name": "宝石",
                "asset_type": "MATERIAL", "status": "IDLE", "notes": "备用材料",
            },
        ]

    def list_asset_allocation_decisions(self, group_id: int, limit: int = 500):
        return []


class _AssetFlow:
    asset_repository = _AssetRepository()
    runtime_repository = _RuntimeAssets()


class _Environment:
    def __init__(self, root: Path) -> None:
        self.backup_root = root / "backups"
        (self.backup_root / "test" / "20260817-120000").mkdir(parents=True)

    def status_check(self, environment: str):
        return {"ok": True, "files": [{"database_key": str(i)} for i in range(9)]}


class V6SmartAdvisorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(self.root / "runtime.sqlite3")
        self.knowledge = KnowledgeRepository(self.root / "knowledge.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "V6测试五开", "server_name": "威海卫"}
        )
        self.account_id = self.accounts.upsert_account(
            self.group_id, 1,
            {
                "character_name": "执念", "sect": "普陀山",
                "role_position": "参战", "account_type": "参战账号",
                "status": "ACTIVE",
            },
        )
        self.accounts.save_sections_snapshot(
            self.account_id,
            {
                "character": {"level": 108, "hp": 4000},
                "equipment": [{"slot": "武器", "damage_stat": 320}],
                "pets": [{"pet_name": "任务宠", "skill_count": 4}],
                "cultivation": {"attack_cultivation": 5},
            },
        )
        self.accounts.save_sections_snapshot(
            self.account_id,
            {"character": {"level": 109, "hp": 4200}},
        )
        self.context = _Context()
        self.growth_tasks = GrowthTaskService(self.accounts, self.analysis)
        self.execution = ExecutionPlanService(self.growth_tasks, self.analysis)
        self.briefings = DailyBossBriefingService(
            self.analysis, self.context, _Diagnostic(), self.growth_tasks,
            activity_reminder_service=_Activity(),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_schema_and_daily_boss_briefing_history(self) -> None:
        self.assertEqual(29, ANALYSIS_SCHEMA_VERSION)
        first = self.briefings.build(self.group_id)
        second = self.briefings.build(self.group_id)
        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertIn("2号攻修", "".join(first["yesterday_changes"]))
        self.assertIn("【昨日变化】", format_boss_briefing(first))
        self.assertEqual(1, len(self.briefings.history(self.group_id)))

    def test_02_execution_plan_reuses_growth_task_lifecycle(self) -> None:
        briefing = self.briefings.build(self.group_id)
        synced = self.execution.sync_from_briefing(briefing)
        self.assertGreaterEqual(len(synced["created"]), 3)
        task = self.execution.list_active(self.group_id)[0]
        paused = self.execution.transition(task["growth_task_id"], "DEFER", note="下周处理")
        self.assertEqual("PAUSED", paused["status"])
        completed = self.execution.transition(task["growth_task_id"], "COMPLETE", note="已完成")
        self.assertEqual("COMPLETED", completed["status"])

    def test_03_asset_center_is_read_only_and_keeps_stable_ids(self) -> None:
        result = AssetAllocationCenterService(_AssetFlow()).build(self.group_id)
        self.assertEqual(2, result["current_use_count"])
        self.assertEqual("stable-old", result["discoveries"][0]["asset_id"])
        self.assertEqual("跨账号调配", result["discoveries"][0]["recommended_action"])
        self.assertIn("不自动", result["safety"])

    def test_04_completeness_proactively_lists_impact(self) -> None:
        result = CompletenessReminderService(_Diagnostic()).build(self.group_id)
        self.assertEqual(1, len(result["reminders"]))
        self.assertIn("hp", result["reminders"][0]["missing"])
        self.assertIn("可靠度", result["reminders"][0]["impact"])

    def test_05_weekly_and_monthly_reports_are_persisted(self) -> None:
        service = GrowthPeriodReportService(self.accounts, self.analysis, self.context)
        weekly = service.build(self.group_id, period_type="WEEK")
        monthly = service.build(self.group_id, period_type="MONTH")
        self.assertEqual("WEEK", weekly["period_type"])
        self.assertEqual("MONTH", monthly["period_type"])
        self.assertEqual(2, len(self.analysis.list_growth_period_reports(self.group_id)))

    def test_06_feedback_requires_confirmation_before_experience_is_active(self) -> None:
        service = AIFeedbackLearningService(self.analysis)
        result = service.record(
            group_id=self.group_id, feedback_type="INACCURATE",
            question="下一步做什么", answer="先买装备",
            correction_text="先点修炼", error_category="建议不适合",
        )
        candidate = result["experience_candidate"]
        self.assertEqual("PENDING", candidate["status"])
        self.assertEqual(
            [], self.analysis.list_personal_experiences(
                self.group_id, statuses=("CONFIRMED",)
            )
        )
        confirmed = service.confirm(candidate["experience_id"])
        self.assertEqual("CONFIRMED", confirmed["status"])

    def test_07_knowledge_growth_uses_existing_candidate_pipeline(self) -> None:
        manager = KnowledgeManagementService(self.runtime, self.knowledge)
        service = KnowledgeGrowthService(
            self.analysis, self.runtime, manager, self.knowledge
        )
        candidate = service.submit_candidate(
            title="109五开测试经验", content="这是测试环境中的实测经验，只进入候选区。",
            source_path="fixture://v6", trust_level="C",
        )
        self.assertIn(candidate.status, {"CANDIDATE_CREATED", "DUPLICATE"})
        status = service.status(self.group_id)
        self.assertEqual(0, status["formal_knowledge_count"])
        self.assertGreaterEqual(status["candidate_knowledge_count"], 1)

    def test_08_activity_recommendation_answers_what_to_do(self) -> None:
        result = ActivityAdvisorV6Service(_Activity()).build(self.group_id)
        self.assertEqual("今天应该做什么", result["decision_title"])
        self.assertEqual("周末活动", result["recommended"][0]["activity_name"])
        self.assertEqual("高难挑战", result["not_recommended"][0]["activity_name"])

    def test_09_code_insight_is_read_only_and_locates_model_router(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        result = CodeInsightService(project_root).locate("模型路由在哪里？")
        self.assertTrue(result["read_only"])
        self.assertTrue(any(row["symbol"] == "AIModelRouter" for row in result["results"]))

    def test_10_model_router_selects_different_failover_and_records_event(self) -> None:
        router = AIModelRouter()
        models = [
            {
                "model_profile_id": 1, "model_id": "deepseek-v4-pro",
                "model_name": "PRO", "model_type": "REASONING",
                "capability_tags": ["reasoning"], "is_available": True,
            },
            {
                "model_profile_id": 1, "model_id": "deepseek-v4-flash",
                "model_name": "Flash", "model_type": "FAST",
                "capability_tags": ["fast"], "is_available": True,
            },
        ]
        fallback = router.select_fallback(
            question="分析五开投资方案",
            route={"primary_type": "TEAM_ANALYSIS", "planner_required": True},
            available_models=models,
            default_profile={"model_profile_id": 1},
            failed_model_id="deepseek-v4-pro",
        )
        self.assertEqual("deepseek-v4-flash", fallback.model_id)
        self.analysis.record_model_failover(
            {
                "group_id": self.group_id, "task_type": "TEAM_ANALYSIS",
                "requested_model_id": "deepseek-v4-pro",
                "failed_model_id": "deepseek-v4-pro",
                "fallback_model_id": fallback.model_id,
                "failure_reason": "fixture timeout", "fallback_success": True,
                "actual_model_id": fallback.model_id, "latency_ms": 50,
            }
        )
        self.assertEqual(1, len(self.analysis.list_model_failovers()))

    def test_11_backup_health_reuses_existing_system(self) -> None:
        project = self.root / "project"
        (project / "backup" / "project_versions" / "v6-baseline").mkdir(parents=True)
        result = BackupHealthService(_Environment(self.root), project).check("test")
        self.assertTrue(result["database_integrity_ok"])
        self.assertEqual(9, result["database_count"])
        self.assertFalse(result["second_backup_system_created"])

    def test_12_all_local_v6_views_finish_under_two_seconds(self) -> None:
        started = time.monotonic()
        briefing = self.briefings.build(self.group_id)
        self.execution.sync_from_briefing(briefing)
        AssetAllocationCenterService(_AssetFlow()).build(self.group_id)
        CompletenessReminderService(_Diagnostic()).build(self.group_id)
        ActivityAdvisorV6Service(_Activity()).build(self.group_id)
        self.assertLess(time.monotonic() - started, 2.0)


if __name__ == "__main__":
    unittest.main()
