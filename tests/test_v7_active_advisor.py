from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from mh_growth_assistant.analysis_database import ANALYSIS_SCHEMA_VERSION
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.growth_tasks import GrowthTaskService
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.v6_advisor import AssetAllocationCenterService
from mh_growth_assistant.v7_advisor import (
    ActiveOperationsOrchestrator,
    AssetDecisionV2Service,
    CodeMaintenanceV2Service,
    DailyOperatingBriefingService,
    DataCompletionAdvisorV2Service,
    ErrorLearningV2Service,
    InvestmentSimulatorService,
    KnowledgeGrowthV2Service,
    ModelSchedulingV2Service,
    ProactivePlanService,
    ProjectHealthService,
    TeamOperationsService,
    UserDecisionModelV2Service,
    format_v7_briefing,
)


class _BaseBriefing:
    def build(self, group_id: int, **kwargs):
        return {
            "group_id": group_id, "source_signature": "sig-v7", "cache_hit": False,
            "yesterday_changes": ["2号攻修已确认更新"],
            "current_account_status": {
                "stage": "109基础完善期", "health_grade": "良",
                "efficiency_grade": "A", "readable_average": 82.5,
            },
            "maximum_problem": "2号修炼低于其他输出位",
            "today_advice": [
                {"project": "优先核对2号修炼", "reason": "当前事实直接支持"},
                {"project": "保留运营游戏币", "reason": "稳健循环养号"},
            ],
            "risk_reminders": ["未有价格样本时不做精准估值"],
            "data_completeness_reminders": [
                {
                    "account": "1号执念", "missing": ["灵饰槽位"],
                    "impact": "影响装备差值比较", "completeness": 75,
                }
            ],
            "activity_recommendations": [],
        }


class _Context:
    def build(self, group_id: int, **kwargs):
        return {
            "source_signature": "context-v7",
            "current_growth_stage": "109基础完善期",
            "maximum_shortfall": "2号修炼低于其他输出位",
            "confirmed_user_profile": {"profile_count": 0, "profiles": []},
            "daily_advisor_summary": {
                "recommendations": [
                    {"project": "优先核对2号修炼", "reason": "当前事实支持"},
                    {"project": "保留运营游戏币", "reason": "稳健循环养号"},
                ]
            },
            "active_growth_management": {
                "account_growth_advice": [
                    {"slot_no": 1, "position": "输出"},
                    {"slot_no": 5, "position": "摆摊与变现", "auxiliary": True},
                ],
                "dynamic_growth_route": {
                    "current_team_level": 109, "target_level": 129,
                    "target_label": "129五开", "goal_source": "用户长期目标",
                    "one_month": "补当前短板", "three_months": "完成主力号基础建设",
                    "long_term": "条件满足后再评估升129",
                    "focuses": ["补修炼", "补灵饰数字"],
                    "source_documents": [{"document_id": "guide-109"}],
                },
            },
        }


class _Profiles:
    def analysis_context_summary(self, group_id: int):
        return {"profile_count": 0, "profiles": [], "confirmed_only": True}


class _Completeness:
    def build(self, group_id: int):
        return {
            "group_id": group_id, "average_readable_percent": 75,
            "reminders": [{
                "account": "1号执念", "missing": ["伤害", "灵饰槽位"],
                "impact": "影响账号比较", "suggestion": "补充截图",
            }],
        }


class _RuntimeAssets:
    def __init__(self, repository: RuntimeKnowledgeRepository) -> None:
        self.repository = repository

    def list_team_assets(self, group_id: int, limit: int = 5000):
        return self.repository.list_team_assets(group_id, limit=limit)

    def list_asset_allocation_decisions(self, group_id: int, limit: int = 500):
        return self.repository.list_asset_allocation_decisions(group_id, limit=limit)


class _StableAssets:
    def list_current(self, *, group_id: int):
        return [{"asset_id": "stable-1"}]


class _AssetFlow:
    def __init__(self, runtime):
        self.asset_repository = _StableAssets()
        self.runtime_repository = runtime


class _KnowledgeV6:
    def status(self, group_id: int):
        return {
            "formal_knowledge_count": 12, "candidate_knowledge_count": 0,
            "personal_experience_pending": 0, "personal_experience_confirmed": 0,
        }


class _Environment:
    def __init__(self, root: Path):
        self.backup_root = root / "backups"
        (self.backup_root / "test" / "fixture").mkdir(parents=True)

    def status_check(self, environment: str):
        return {"ok": True, "files": [{"database_key": str(i)} for i in range(9)]}


class _BackupHealth:
    def check(self, environment: str):
        return {"database_integrity_ok": True, "database_count": 9, "backup_reminder": "正常"}


class V7ActiveAdvisorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.accounts = GrowthRepository(self.root / "accounts.sqlite3")
        self.analysis = AnalysisRepository(self.root / "analysis.sqlite3")
        self.runtime = RuntimeKnowledgeRepository(self.root / "runtime.sqlite3")
        self.group_id = self.accounts.create_group(
            {"group_name": "V7测试五开", "server_name": "威海卫"}
        )
        self.account_id = self.accounts.upsert_account(
            self.group_id, 1,
            {"character_name": "执念", "sect": "普陀山", "status": "ACTIVE"},
        )
        self.accounts.save_sections_snapshot(
            self.account_id,
            {"character": {"level": 109, "hp": 4200}, "cultivation": {"attack_cultivation": 5}},
        )
        self.tasks = GrowthTaskService(self.accounts, self.analysis)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_01_current_schema_keeps_error_case_migration(self) -> None:
        self.assertEqual(29, ANALYSIS_SCHEMA_VERSION)
        with closing(sqlite3.connect(self.analysis.database_path)) as connection:
            version = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
            table = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='ai_error_cases'"
            ).fetchone()
        self.assertEqual("29", version)
        self.assertEqual("ai_error_cases", table[0])

    def test_02_daily_briefing_has_three_to_five_actions_and_plain_text(self) -> None:
        service = DailyOperatingBriefingService(_BaseBriefing(), self.analysis)
        result = service.build(self.group_id)
        self.assertGreaterEqual(len(result["today_actions"]), 3)
        self.assertLessEqual(len(result["today_actions"]), 5)
        text = format_v7_briefing(result)
        self.assertIn("【今日建议动作】", text)
        self.assertNotIn("snapshot_id", text)

    def test_03_proactive_plan_reuses_existing_task_lifecycle(self) -> None:
        daily = DailyOperatingBriefingService(_BaseBriefing(), self.analysis).build(self.group_id)
        service = ProactivePlanService(self.tasks, self.analysis)
        first = service.sync(self.group_id, daily, _Context().build(self.group_id))
        second = service.sync(self.group_id, daily, _Context().build(self.group_id))
        self.assertGreaterEqual(len(first["sync"]["created"]), 3)
        self.assertTrue(second["sync"]["reused"] or second["sync"]["skipped"])
        self.assertTrue(first["task_store_reused"])

    def test_04_decision_model_uses_confirmed_profiles_only(self) -> None:
        result = UserDecisionModelV2Service(self.analysis, _Profiles()).build(self.group_id)
        self.assertTrue(result["confirmation_required"])
        self.assertFalse(result["facts_mutated"])
        self.assertEqual(0, result["confirmed_profile_count"])

    def test_05_team_operations_builds_four_horizons(self) -> None:
        result = TeamOperationsService(_Context()).build(self.group_id)
        self.assertEqual(109, result["current_team_level"])
        self.assertEqual(129, result["target_level"])
        self.assertTrue(result["one_month"])
        self.assertTrue(result["three_months"])
        self.assertTrue(result["long_term"])

    def test_06_asset_decision_is_advice_only(self) -> None:
        runtime = _RuntimeAssets(self.runtime)
        self.runtime.add_team_asset({
            "group_id": self.group_id, "asset_type": "EQUIPMENT",
            "item_name": "备用武器", "status": "IDLE", "source_key": "stable-weapon",
        })
        base = AssetAllocationCenterService(_AssetFlow(runtime))
        result = AssetDecisionV2Service(base, runtime).build(self.group_id)
        self.assertEqual(1, result["category_summary"]["装备"])
        self.assertIn("不自动", result["action_policy"])

    def test_07_investment_simulator_has_abc_and_no_fake_roi(self) -> None:
        result = InvestmentSimulatorService(_Context()).build(
            self.group_id, question="500万游戏币怎么投入"
        )
        self.assertEqual(500.0, result["budget_game_coin_wan"])
        self.assertEqual(["A", "B", "C"], [row["code"] for row in result["options"]])
        self.assertNotIn("roi", json.dumps(result, ensure_ascii=False).casefold())

    def test_08_knowledge_growth_keeps_candidates_reviewed(self) -> None:
        result = KnowledgeGrowthV2Service(_KnowledgeV6(), self.runtime).status(self.group_id)
        self.assertEqual(12, result["formal_knowledge_count"])
        self.assertIn("用户审核", result["review_policy"])

    def test_09_error_learning_needs_confirmation_and_can_revoke(self) -> None:
        service = ErrorLearningV2Service(self.analysis)
        candidate = service.create_candidate(
            group_id=self.group_id, question="怎么投入", original_answer="先买装备",
            user_correction="先核对修炼成本", final_result="待复盘",
        )
        self.assertTrue(candidate["requires_confirmation"])
        self.assertEqual([], service.confirmed(self.group_id))
        confirmed = service.confirm(candidate["candidate"]["error_case_id"], final_result="已改正")
        self.assertEqual("CONFIRMED", confirmed["status"])
        revoked = service.revoke(confirmed["error_case_id"])
        self.assertEqual("REVOKED", revoked["status"])

    def test_10_data_completion_lists_impact_and_minimum_input(self) -> None:
        result = DataCompletionAdvisorV2Service(_Completeness()).build(self.group_id)
        reminder = result["reminders"][0]
        self.assertIn("伤害", reminder["minimum_inputs"])
        self.assertIn("无法", reminder["impact_detail"])

    def test_11_code_maintenance_is_read_only(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        result = CodeMaintenanceV2Service(project_root).inspect("模型路由在哪里")
        self.assertFalse(result["writes_allowed"])
        self.assertTrue(result["relationships"])

    def test_12_model_scheduling_uses_real_usage_rows(self) -> None:
        self.analysis.record_model_usage({
            "group_id": self.group_id, "task_type": "TEAM_ANALYSIS",
            "complexity": "COMPLEX", "model_id": "deepseek-v4-pro",
            "actual_model_id": "deepseek-v4-pro", "selection_mode": "AUTO",
            "success": True, "latency_ms": 120, "usage": {"total_tokens": 800},
        })
        result = ModelSchedulingV2Service(self.analysis).status()
        row = result["usage_statistics"][0]
        self.assertEqual("deepseek-v4-pro", row["model_id"])
        self.assertEqual(100.0, row["success_rate"])
        self.assertEqual(120, row["average_latency_ms"])

    def test_13_project_health_checks_governance_and_nine_databases(self) -> None:
        project = self.root / "project"
        project.mkdir()
        for name in (
            "AGENTS.md", "PROJECT_GOVERNANCE.md", "PROJECT_MAP.md",
            "CHANGELOG.md", "BACKUP_GUIDE.md",
        ):
            (project / name).write_text("fixture", encoding="utf-8")
        (project / "PROJECT_STATE.json").write_text(
            json.dumps({"current_formal_version": "V6.0", "analysis_schema_version": 26}),
            encoding="utf-8",
        )
        service = ProjectHealthService(
            project, _Environment(self.root), _BackupHealth(), self.analysis
        )
        result = service.build("test")
        self.assertTrue(result["database_integrity_ok"])
        self.assertEqual(9, result["database_count"])
        self.assertTrue(all(result["governance_files"].values()))

    def test_14_orchestrator_composes_services_under_two_seconds(self) -> None:
        runtime = _RuntimeAssets(self.runtime)
        daily_service = DailyOperatingBriefingService(_BaseBriefing(), self.analysis)
        orchestrator = ActiveOperationsOrchestrator(
            daily_service=daily_service,
            plan_service=ProactivePlanService(self.tasks, self.analysis),
            decision_model_service=UserDecisionModelV2Service(self.analysis, _Profiles()),
            team_operations_service=TeamOperationsService(_Context()),
            asset_service=AssetDecisionV2Service(
                AssetAllocationCenterService(_AssetFlow(runtime)), runtime
            ),
            simulator_service=InvestmentSimulatorService(_Context()),
            knowledge_service=KnowledgeGrowthV2Service(_KnowledgeV6(), self.runtime),
            completion_service=DataCompletionAdvisorV2Service(_Completeness()),
            model_service=ModelSchedulingV2Service(self.analysis),
        )
        started = time.monotonic()
        result = orchestrator.build(self.group_id)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertFalse(result["safety"]["facts_mutated"])
        self.assertFalse(result["safety"]["automatic_trade"])


if __name__ == "__main__":
    unittest.main()
