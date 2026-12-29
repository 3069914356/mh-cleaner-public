from __future__ import annotations

import gc
import json
import inspect
import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable, Mapping, Sequence

from . import __version__
from .knowledge_database import CATEGORY_NAMES, PERSONAL_CONTENT_TYPES, SOURCE_TYPES
from .knowledge_repository import KnowledgeRepository
from .market_ui import MarketUI
from .personal_market import (
    PersonalMarketService,
    classify_market_message,
    format_market_decision,
)
from .analysis_repository import AnalysisRepository
from .analysis_database import connect_analysis_database
from .advisor_chat import AdvisorChatService
from .ai_solution_generator import (
    OUTPUT_MODE_BOSS,
    OUTPUT_MODE_DETAILED,
    OUTPUT_MODE_EXPERT,
    OUTPUT_MODE_LABELS,
    normalize_output_mode,
)
from .ai_advisor_context import AIAdvisorContextService, format_daily_advisor_summary
from .architecture_v1 import StructuredAccountAPI
from .behavior_profiles import UserBehaviorProfileService
from .china_user_decision import ChinaUserDecisionProfile
from .chat_attachments import ChatAttachmentService, IMAGE_EXTENSIONS
from .activity_recommendation import ActivityRecommendationEngine, sync_default_activity_rules
from .daily_activity import ActivityFactStore, DailyActivityService
from .activity_schedule import ActivityRuleStore
from .activity_update import (
    ActivityReminderService,
    DailyActivityUpdateService,
    format_activity_reminders,
)
from .daily_activity_ui import DailyActivityUI
from .batch_import import BatchImportService, CONTENT_AI_HISTORY
from .currency import cny_to_game_coin, format_dual_price
from .daily_decision import (
    DailyDecisionService,
    format_account_growth_advice,
    format_growth_check_report,
    format_team_growth_advice,
    is_combat_account,
)
from .growth_tasks import PRIORITY_LABELS, STATUS_LABELS, GrowthTaskService, task_to_home_item
from .content_analysis import CONTENT_ANALYSIS_DATABASE
from .combat_assets import CombatAssetRepository
from .data_environment import (
    CLEAR_TEST_CONFIRMATION,
    ENVIRONMENT_LABELS,
    PRODUCTION,
    TEST,
    DataEnvironmentManager,
    EnvironmentSafetyError,
)
from .panorama import (
    AccountPanoramaService,
    format_account_panorama,
    format_equipment_numeric,
    format_pet_equipment_numeric,
    format_pet_numeric,
)
from .realtime_update_ui import RealtimeUpdateUI
from .realtime_update import classify_chat_fact_update, format_realtime_preview
from .repository import GrowthRepository, ValidationError
from .third_stage_ui import ThirdStageUI
from .runtime_database import RUNTIME_DATABASE, RuntimeKnowledgeRepository
from .game_rule_database import GAME_RULE_DATABASE, GameRuleRepository
from .equipment_knowledge import EquipmentKnowledgeService
from .equipment_effects import EquipmentEffectCalculator, format_contributions
from .game_knowledge_catalog import GameKnowledgeCatalogService
from .live_sync import LiveKnowledgeSyncService
from .asset_flow import TeamAssetFlowService
from .account_diagnostics import AccountDataDiagnosticService, diagnose_account, format_diagnostic_account
from .web_learning import WebKnowledgeLearningService
from .url_resources_ui import WebsiteResourceUI
from .v11_services import InvestmentDashboardService
from .knowledge_management import KnowledgeManagementService
from .trusted_folder_knowledge import TrustedFolderKnowledgeService
from .knowledge_modules import MODULE_DEFINITIONS, module_label
from .improvement_schemes import ImprovementSchemeService, scheme_progress
from .knowledge_capture import build_shared_capture_payload, classify_knowledge_capture
from .web_capture import WebCaptureService, format_capture_preview
from .public_formula_search import PublicFormulaSearchAdapter
from .knowledge_gap_search import KnowledgeGapSearchService
from .growth_route import (
    DynamicGrowthRoutePlanner,
    format_account_growth_route,
    format_home_growth_route,
)
from .guide_center import GuideCenterService
from .guide_center_ui import GuideCenterUI
from .guide_decision import GuideDecisionEngine
from .v6_advisor import (
    ActivityAdvisorV6Service,
    AIFeedbackLearningService,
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
from .v7_advisor import (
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
from .v8_advisor import (
    AutomaticReviewService,
    DecisionQualityAssessmentService,
    FiveOpenOperationsDataService,
    LongTermMemoryCenterService,
    MultiAdvisorTeamService,
    OperationsRiskService,
    PersonalOperationsArchiveService,
    PredictionEngine,
    V8AdvisorOrchestrator,
    format_v8_operating_summary,
)
from .v8_ui import V8AdvisorUI
from .v9_decision_hub import (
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
)
from .v9_ui import V9DecisionHubUI
from .v91_evidence import EvidenceManagementService
from .v91_maintenance import (
    DiagnosticPackageService,
    EnvironmentCheckService,
    ModelConfigurationTemplateService,
)
from .v91_operations import OperatingDataManagementService
from .ui_plain_language import (
    WEEKDAY_LABELS,
    field_list_text,
    is_urgent_text,
    schedule_text,
    user_friendly_text,
)
from .ui_table_text import split_wrapped_row, wrap_table_values
from .structured_text_table import StructuredTextTable, structured_text_rows


ACCOUNT_FACT_SOURCE = Path(__file__).resolve().parents[3] / "威海卫" / "账号属性"


ACCOUNT_STATUS_LABELS = {
    "ACTIVE": "正常使用",
    "PAUSED": "暂停养成",
    "FOR_SALE": "准备出售",
    "SOLD": "已出售",
}
ACCOUNT_STATUS_CODES = {label: code for code, label in ACCOUNT_STATUS_LABELS.items()}

STRATEGIC_GOAL_LABELS = {
    "LONG_TERM_USE": "长期自用",
    "PROFIT_OPERATION": "赚钱运营",
    "SELL_GROWTH": "养号出售",
}
STRATEGIC_GOAL_CODES = {label: code for code, label in STRATEGIC_GOAL_LABELS.items()}

INVESTMENT_CATEGORY_LABELS = {
    "CHARACTER": "人物",
    "EQUIPMENT": "装备",
    "PET": "宝宝",
    "CULTIVATION": "修炼",
    "RESOURCE": "资源",
    "OTHER": "其他",
}
INVESTMENT_CATEGORY_CODES = {
    label: code for code, label in INVESTMENT_CATEGORY_LABELS.items()
}

INVESTMENT_STATUS_LABELS = {
    "PLANNED": "计划中",
    "IN_PROGRESS": "进行中",
    "COMPLETED": "已完成",
    "CANCELLED": "已取消",
}
INVESTMENT_STATUS_CODES = {
    label: code for code, label in INVESTMENT_STATUS_LABELS.items()
}

EQUIPMENT_SLOTS = (
    "武器",
    "头盔/发钗",
    "项链",
    "衣服",
    "腰带",
    "鞋子",
    "戒指",
    "耳饰",
    "手镯",
    "佩饰",
    "其他",
)

AI_CHAT_SEND_MODE_ENTER = "ENTER"
AI_CHAT_SEND_MODE_CTRL_ENTER = "CTRL_ENTER"
AI_CHAT_SEND_MODE_LABELS = {
    AI_CHAT_SEND_MODE_ENTER: "回车发送（Shift+Enter换行）",
    AI_CHAT_SEND_MODE_CTRL_ENTER: "Ctrl+Enter发送（Enter换行）",
}
AI_CHAT_SEND_MODE_CODES = {
    label: code for code, label in AI_CHAT_SEND_MODE_LABELS.items()
}


def _enable_windows_dpi_awareness() -> bool:
    """Enable DPI-aware Tk sizing without making DPI support a startup dependency."""

    if os.name != "nt":
        return False
    try:
        import ctypes

        try:
            # Per-monitor awareness on modern Windows.  A repeated call can
            # legitimately fail after another Tk root has initialized it.
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
        return True
    except (AttributeError, OSError):
        return False


def _scaled_ui_metric(base_value: int, dpi_scale: float) -> int:
    """Return a predictable whole-pixel metric for Windows DPI scaling."""

    scale = max(1.0, float(dpi_scale or 1.0))
    return max(int(base_value), int(float(base_value) * scale + 0.5))


def resolve_ai_chat_key_action(
    send_mode: str,
    *,
    shift_pressed: bool,
    control_pressed: bool,
    input_text: str,
    has_attachments: bool = False,
) -> str:
    """Return SEND, NEWLINE or IGNORE for one chat input key event."""

    if shift_pressed:
        return "NEWLINE"
    has_message = bool(str(input_text or "").strip() or has_attachments)
    if control_pressed:
        return "SEND" if has_message else "IGNORE"
    if str(send_mode or AI_CHAT_SEND_MODE_ENTER).upper() == AI_CHAT_SEND_MODE_CTRL_ENTER:
        return "NEWLINE"
    return "SEND" if has_message else "IGNORE"


def _display_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".")
    return "" if value is None else str(value)


def _account_type_display(account: dict[str, Any]) -> str:
    raw = str(account.get("account_type") or "参战账号")
    if is_combat_account(account):
        return raw
    role = str(account.get("role_position") or "")
    if "摆摊" in role:
        return "辅助/摆摊账号（不参战）"
    if "仓库" in role:
        return "仓库账号（不参战）"
    return f"{raw if raw != '参战账号' else '辅助账号'}（不参战）"


class AccountGrowthApp(tk.Tk):
    """Local account archive, knowledge search and personal-library window."""

    def __init__(
        self,
        database_path: Path,
        knowledge_database_path: Path | None = None,
        knowledge_text_dir: Path | None = None,
        analysis_database_path: Path | None = None,
        batch_import_database_path: Path | None = None,
        content_analysis_database_path: Path | None = None,
        runtime_database_path: Path | None = None,
        game_rule_database_path: Path | None = None,
        watch_root: Path | None = None,
        v4_guide_root: Path | None = None,
        data_environment: str = PRODUCTION,
        environment_manager: DataEnvironmentManager | None = None,
    ):
        self._dpi_awareness_enabled = _enable_windows_dpi_awareness()
        super().__init__()
        try:
            self._ui_dpi_scale = max(1.0, float(self.winfo_fpixels("1i")) / 96.0)
        except (tk.TclError, ValueError):
            self._ui_dpi_scale = 1.0
        self._background_results: queue.Queue[
            tuple[Callable[[Any], None] | None, Callable[[Exception], None] | None, Any, Exception | None]
        ] = queue.Queue()
        self._background_threads: set[threading.Thread] = set()
        self._destroying = False
        self._page_refresh_times: dict[str, float] = {}
        self._page_cache_seconds = 45.0
        self._home_payload_cache: dict[int, tuple[float, dict[str, Any]]] = {}
        self._home_refresh_inflight: set[int] = set()
        self._panorama_cache: dict[tuple[int, int | None], tuple[float, dict[str, Any]]] = {}
        self._panorama_inflight: set[tuple[int, int | None]] = set()
        self._panorama_account_summary_cache: dict[int, dict[str, Any]] = {}
        self._ai_chat_busy = False
        self._ai_chat_request_no = 0
        self._last_ai_analysis_debug: dict[str, Any] = {}
        self._last_ai_response_text = ""
        self._last_ai_question_text = ""
        self._last_ai_conversation_id = ""
        self._last_ai_solution_details = ""
        self._last_ai_response_at = ""
        self._ai_chat_window_opened_at = 0.0
        self._ai_chat_window_managed = False
        self._pending_ai_quick_question = ""
        self._ai_conversation_id: str | None = None
        self._ai_chat_session_id = uuid.uuid4().hex
        self._pending_chat_fact_update: dict[str, Any] | None = None
        self._pending_chat_market_observation: dict[str, Any] | None = None
        self._pending_chat_knowledge_capture: dict[str, Any] | None = None
        self._pending_knowledge_gap_search: dict[str, Any] | None = None
        self._pending_behavior_profile: dict[str, Any] | None = None
        self._ai_chat_attachments: list[dict[str, Any]] = []
        self._ai_attachment_busy = False
        self._ai_attachment_recognizing: set[str] = set()
        self._ai_attachment_photo_refs: dict[str, Any] = {}
        self._live_sync_inflight = False
        self._trusted_folder_sync_inflight = False
        self.data_environment = (
            data_environment if data_environment in ENVIRONMENT_LABELS else PRODUCTION
        )
        self.environment_manager = environment_manager
        self.repository = GrowthRepository(database_path)
        self.combat_asset_repository = CombatAssetRepository(self.repository.database_path)
        self.combat_asset_repository.bootstrap_profiles()
        self.database_path = Path(database_path).resolve()
        self.ui_preferences_path = self.database_path.parent / "ui_preferences.json"
        self._ui_preferences = self._load_ui_preferences()
        self._ai_chat_send_mode = self._normalize_ai_chat_send_mode(
            self._ui_preferences.get("ai_chat_send_mode")
        )
        self._ai_output_mode = normalize_output_mode(
            self._ui_preferences.get("ai_output_mode") or OUTPUT_MODE_BOSS
        )
        if knowledge_database_path is None:
            knowledge_database_path = self.database_path.parent / "梦幻账号成长投资助手_资料库.sqlite3"
        if content_analysis_database_path is None:
            content_analysis_database_path = self.database_path.parent / CONTENT_ANALYSIS_DATABASE
        self.content_analysis_database_path = Path(content_analysis_database_path).resolve()
        self.knowledge_repository = KnowledgeRepository(
            knowledge_database_path,
            content_analysis_database_path=self.content_analysis_database_path,
        )
        self.knowledge_database_path = Path(knowledge_database_path).resolve()
        if analysis_database_path is None:
            analysis_database_path = self.database_path.parent / "梦幻账号成长投资助手_分析库.sqlite3"
        self.analysis_repository = AnalysisRepository(analysis_database_path)
        self.behavior_profile_service = UserBehaviorProfileService(
            self.analysis_repository
        )
        self.personal_market_service = PersonalMarketService(self.analysis_repository)
        self.analysis_database_path = Path(analysis_database_path).resolve()
        if batch_import_database_path is None:
            batch_import_database_path = (
                self.database_path.parent / "梦幻账号成长投资助手_导入库.sqlite3"
            )
        self.batch_import_service = BatchImportService(
            batch_import_database_path,
            self.repository,
            self.knowledge_repository,
            content_analysis_database_path=self.content_analysis_database_path,
            analysis_repository=self.analysis_repository,
        )
        self.batch_import_database_path = Path(batch_import_database_path).resolve()
        runtime_database_path = runtime_database_path or self.database_path.parent / RUNTIME_DATABASE
        game_rule_database_path = game_rule_database_path or self.database_path.parent / GAME_RULE_DATABASE
        self.runtime_database_path = Path(runtime_database_path).resolve()
        self.game_rule_database_path = Path(game_rule_database_path).resolve()
        self.watch_root = Path(watch_root or self.database_path.parents[2] / "威海卫").resolve()
        if v4_guide_root is None:
            configured_v4_root = os.environ.get("MH_GUIDE_V4_ROOT", "").strip()
            if configured_v4_root:
                v4_guide_root = Path(configured_v4_root)
            else:
                try:
                    v4_guide_root = self.watch_root.parents[1] / "最终AI攻略知识库"
                except IndexError:
                    v4_guide_root = None
        self.v4_guide_root = Path(v4_guide_root).resolve() if v4_guide_root else None
        self.runtime_repository = RuntimeKnowledgeRepository(self.runtime_database_path)
        self.web_capture_service = WebCaptureService(self.runtime_repository)
        self.public_formula_search = PublicFormulaSearchAdapter()
        self.game_rule_repository = GameRuleRepository(self.game_rule_database_path)
        self.game_knowledge_catalog_service = GameKnowledgeCatalogService(
            self.game_rule_database_path
        )
        self.equipment_knowledge_service = EquipmentKnowledgeService(
            self.game_rule_database_path,
            game_knowledge_catalog_service=self.game_knowledge_catalog_service,
        )
        self.live_sync_service = LiveKnowledgeSyncService(
            self.watch_root,
            self.repository,
            self.analysis_repository,
            self.runtime_repository,
        )
        self._live_sync_recovery_results = (
            self.live_sync_service.recover_pending_atomic_syncs()
        )
        self.asset_flow_service = TeamAssetFlowService(
            self.repository, self.runtime_repository, self.game_rule_repository,
            analysis_repository=self.analysis_repository,
            equipment_knowledge_service=self.equipment_knowledge_service,
        )
        self.web_learning_service = WebKnowledgeLearningService(
            self.runtime_repository, self.game_rule_repository
        )
        self.knowledge_management_service = KnowledgeManagementService(
            self.runtime_repository, self.knowledge_repository
        )
        self.knowledge_gap_search_service = KnowledgeGapSearchService(
            self.knowledge_repository,
            game_knowledge_catalog_service=self.game_knowledge_catalog_service,
            equipment_knowledge_service=self.equipment_knowledge_service,
        )
        self.trusted_folder_knowledge_service = TrustedFolderKnowledgeService(
            self.watch_root,
            self.repository,
            self.knowledge_repository,
            report_dir=self.knowledge_database_path.parent / "import_reports",
        )
        self.investment_dashboard_service = InvestmentDashboardService(
            self.repository, self.analysis_repository, self.runtime_repository
        )
        self.panorama_service = AccountPanoramaService(
            self.repository, self.analysis_repository, self.knowledge_repository,
            self.runtime_repository,
        )
        self.improvement_scheme_service = ImprovementSchemeService(
            self.analysis_repository, self.repository
        )
        self.daily_decision_service = DailyDecisionService(
            self.repository, self.analysis_repository, self.knowledge_repository
        )
        self.guide_center_service = GuideCenterService(
            self.repository, self.knowledge_repository, self.runtime_repository,
            self.game_rule_repository, self.analysis_repository,
        )
        self.guide_decision_engine = GuideDecisionEngine(
            self.guide_center_service,
            self.repository,
            self.runtime_repository,
            v4_root=self.v4_guide_root,
        )
        self.guide_center_service.attach_decision_engine(self.guide_decision_engine)
        self.growth_route_planner = DynamicGrowthRoutePlanner(
            self.repository, self.daily_decision_service.level_strategy_repository,
            self.guide_center_service,
        )
        self.china_user_decision_profile = ChinaUserDecisionProfile()
        self.long_term_memory_v8_service = LongTermMemoryCenterService(
            self.analysis_repository, self.behavior_profile_service
        )
        self.ai_advisor_context_service = AIAdvisorContextService(
            self.repository,
            StructuredAccountAPI(self.repository),
            self.daily_decision_service,
            self.behavior_profile_service,
            growth_route_planner=self.growth_route_planner,
            investment_dashboard_service=self.investment_dashboard_service,
            china_user_decision_profile=self.china_user_decision_profile,
            long_term_memory_service=self.long_term_memory_v8_service,
        )
        self.long_term_memory_v8_service.set_change_callback(
            self.ai_advisor_context_service.invalidate
        )
        self._home_growth_route_payload: dict[str, Any] = {}
        self.account_diagnostic_service = AccountDataDiagnosticService(self.repository)
        self.advisor_chat_service = AdvisorChatService(
            self.repository, self.analysis_repository, self.knowledge_repository,
            live_sync_service=self.live_sync_service,
            game_rule_repository=self.game_rule_repository,
            runtime_repository=self.runtime_repository,
            guide_decision_engine=self.guide_decision_engine,
            equipment_knowledge_service=self.equipment_knowledge_service,
            behavior_profile_service=self.behavior_profile_service,
            china_user_decision_profile=self.china_user_decision_profile,
            advisor_context_service=self.ai_advisor_context_service,
            game_knowledge_catalog_service=self.game_knowledge_catalog_service,
        )
        # Formula knowledge is reviewed automatically.  Valid structured
        # formulas become executable; legacy prose candidates are retained as
        # rejected audit evidence instead of remaining in a manual queue.
        self.formula_auto_review_report = (
            self.advisor_chat_service.formula_repository.auto_review_existing()
        )
        self.formula_seed_report = (
            self.advisor_chat_service.formula_repository.seed_verified_equipment_formulas()
        )
        self.equipment_effect_calculator = EquipmentEffectCalculator(
            self.advisor_chat_service.formula_repository
        )
        self.long_term_memory_v8_service.set_change_callback(
            lambda group_id: (
                self.ai_advisor_context_service.invalidate(int(group_id)),
                self.advisor_chat_service.invalidate_analysis_caches(int(group_id)),
            )
        )
        self.chat_attachment_service: ChatAttachmentService = (
            self.advisor_chat_service.attachment_service
        )
        self.chat_image_storage_root = self.analysis_database_path.parent / "chat_images"
        self.asset_flow_service.formula_repository = self.advisor_chat_service.formula_repository
        self.growth_task_service: GrowthTaskService = (
            self.advisor_chat_service.growth_task_service
        )
        self.knowledge_text_dir = (
            Path(knowledge_text_dir).resolve() if knowledge_text_dir is not None else None
        )
        self.current_group_id: int | None = None
        self.current_account_id: int | None = None
        self.editing_group_id: int | None = None
        self.group_display_to_id: dict[str, int] = {}
        self.account_display_to_id: dict[str, int] = {}
        self.investment_account_display_to_id: dict[str, int | None] = {}
        self.equipment_items: list[dict[str, Any]] = []
        self.pet_items: list[dict[str, Any]] = []
        self.pet_edit_index: int | None = None
        self.knowledge_result_by_item: dict[str, dict[str, Any]] = {}
        self.personal_result_by_item: dict[str, dict[str, Any]] = {}
        self.batch_selected_files: list[Path] = []
        self.current_batch_id: int | None = None
        self.batch_preview_by_item: dict[str, dict[str, Any]] = {}
        self.batch_account_display_to_id: dict[str, int] = {}
        self.batch_account_preview_by_item: dict[str, dict[str, Any]] = {}
        self.batch_account_preview_window: tk.Toplevel | None = None
        self.batch_final_confirmation_window: tk.Toplevel | None = None

        environment_title = ENVIRONMENT_LABELS[self.data_environment]
        self.title(f"梦幻账号成长投资助手 V{__version__} · {environment_title}")
        self.geometry("1280x900")
        self.minsize(1120, 760)
        self._configure_style()
        self._build_layout()
        sync_default_activity_rules(self.analysis_repository, self.knowledge_repository)
        self.activity_fact_store = ActivityFactStore(self.analysis_repository)
        self.activity_fact_sync_report = self.activity_fact_store.sync_seed_facts()
        self.activity_rule_store = ActivityRuleStore(self.analysis_repository)
        self.activity_rule_sync_report = self.activity_rule_store.sync_default_rules()
        activity_recommendation_engine = ActivityRecommendationEngine(
            self.repository, self.analysis_repository
        )
        self.daily_activity_service = DailyActivityService(
            self.activity_fact_store,
            activity_recommendation_engine,
            self.guide_decision_engine,
        )
        self.daily_activity_update_service = DailyActivityUpdateService(
            self.activity_fact_store,
            self.activity_rule_store,
        )
        self.activity_reminder_service = ActivityReminderService(
            self.activity_fact_store,
            self.activity_rule_store,
            activity_recommendation_engine,
            self.behavior_profile_service,
        )
        self.daily_boss_briefing_service = DailyBossBriefingService(
            self.analysis_repository,
            self.ai_advisor_context_service,
            self.account_diagnostic_service,
            self.growth_task_service,
            activity_reminder_service=self.activity_reminder_service,
        )
        self.execution_plan_service = ExecutionPlanService(
            self.growth_task_service, self.analysis_repository
        )
        self.asset_allocation_center_service = AssetAllocationCenterService(
            self.asset_flow_service
        )
        self.completeness_reminder_service = CompletenessReminderService(
            self.account_diagnostic_service
        )
        self.growth_period_report_service = GrowthPeriodReportService(
            self.repository, self.analysis_repository, self.ai_advisor_context_service
        )
        self.ai_feedback_learning_service = AIFeedbackLearningService(
            self.analysis_repository
        )
        self.knowledge_growth_service = KnowledgeGrowthService(
            self.analysis_repository,
            self.runtime_repository,
            self.knowledge_management_service,
            self.knowledge_repository,
        )
        self.activity_advisor_v6_service = ActivityAdvisorV6Service(
            self.activity_reminder_service
        )
        self.code_insight_service = CodeInsightService(Path(__file__).resolve().parents[2])
        self.backup_health_service = (
            BackupHealthService(
                self.environment_manager, Path(__file__).resolve().parents[2]
            )
            if self.environment_manager is not None else None
        )
        project_root = Path(__file__).resolve().parents[2]
        self.daily_operating_v7_service = DailyOperatingBriefingService(
            self.daily_boss_briefing_service, self.analysis_repository
        )
        self.proactive_plan_v7_service = ProactivePlanService(
            self.growth_task_service, self.analysis_repository
        )
        self.user_decision_v2_service = UserDecisionModelV2Service(
            self.analysis_repository, self.behavior_profile_service
        )
        self.team_operations_v7_service = TeamOperationsService(
            self.ai_advisor_context_service
        )
        self.asset_decision_v2_service = AssetDecisionV2Service(
            self.asset_allocation_center_service, self.runtime_repository
        )
        self.investment_simulator_v7_service = InvestmentSimulatorService(
            self.ai_advisor_context_service
        )
        self.knowledge_growth_v2_service = KnowledgeGrowthV2Service(
            self.knowledge_growth_service, self.runtime_repository
        )
        self.error_learning_v2_service = ErrorLearningV2Service(
            self.analysis_repository
        )
        self.data_completion_v2_service = DataCompletionAdvisorV2Service(
            self.completeness_reminder_service
        )
        self.code_maintenance_v2_service = CodeMaintenanceV2Service(project_root)
        self.model_scheduling_v2_service = ModelSchedulingV2Service(
            self.analysis_repository
        )
        self.project_health_v7_service = (
            ProjectHealthService(
                project_root,
                self.environment_manager,
                self.backup_health_service,
                self.analysis_repository,
            )
            if self.environment_manager is not None and self.backup_health_service is not None
            else None
        )
        self.active_operations_v7_service = ActiveOperationsOrchestrator(
            daily_service=self.daily_operating_v7_service,
            plan_service=self.proactive_plan_v7_service,
            decision_model_service=self.user_decision_v2_service,
            team_operations_service=self.team_operations_v7_service,
            asset_service=self.asset_decision_v2_service,
            simulator_service=self.investment_simulator_v7_service,
            knowledge_service=self.knowledge_growth_v2_service,
            completion_service=self.data_completion_v2_service,
            model_service=self.model_scheduling_v2_service,
            project_health_service=self.project_health_v7_service,
        )
        self.prediction_v8_service = PredictionEngine(
            self.analysis_repository, self.ai_advisor_context_service
        )
        self.operations_data_v8_service = FiveOpenOperationsDataService(
            self.analysis_repository
        )
        self.decision_quality_v8_service = DecisionQualityAssessmentService(
            self.analysis_repository
        )
        self.risk_warning_v8_service = OperationsRiskService(self.analysis_repository)
        self.review_v8_service = AutomaticReviewService(
            self.analysis_repository, self.operations_data_v8_service, self.repository
        )
        self.advisor_team_v8_service = MultiAdvisorTeamService(self.analysis_repository)
        self.operations_archive_v8_service = PersonalOperationsArchiveService(self.repository)
        self.intelligent_operations_v8_service = V8AdvisorOrchestrator(
            advisor_context_service=self.ai_advisor_context_service,
            memory_service=self.long_term_memory_v8_service,
            prediction_service=self.prediction_v8_service,
            operations_service=self.operations_data_v8_service,
            review_service=self.review_v8_service,
            advisor_team_service=self.advisor_team_v8_service,
            decision_quality_service=self.decision_quality_v8_service,
            risk_service=self.risk_warning_v8_service,
            archive_service=self.operations_archive_v8_service,
            investment_simulator_service=self.investment_simulator_v7_service,
        )
        self.real_operations_v9_service = RealOperationsDataCenterV9(
            self.operations_data_v8_service
        )
        self.strategic_goal_v9_service = StrategicGoalPlanningService(
            self.analysis_repository,
            self.long_term_memory_v8_service,
            self.team_operations_v7_service,
        )
        self.decision_validation_v9_service = DecisionResultValidationService(
            self.analysis_repository,
            self.decision_quality_v8_service,
            self.error_learning_v2_service,
        )
        self.team_strategy_v9_service = TeamStrategyCenterService(
            self.analysis_repository,
            self.ai_advisor_context_service,
            self.team_operations_v7_service,
            self.real_operations_v9_service,
        )
        self.decision_simulator_v9_service = SmartDecisionSimulatorV2(
            self.analysis_repository,
            self.ai_advisor_context_service,
            self.investment_simulator_v7_service,
        )
        self.personal_strategy_v9_service = PersonalStrategyAdvisorService(
            self.long_term_memory_v8_service,
            self.strategic_goal_v9_service,
            self.team_strategy_v9_service,
            self.operations_archive_v8_service,
        )
        self.proactive_problem_v9_service = ProactiveProblemDiscoveryV2(
            self.analysis_repository,
            self.data_completion_v2_service,
        )
        self.offline_capability_v9_service = OfflineCapabilityService(
            self.analysis_repository,
            self.real_operations_v9_service,
            self.decision_quality_v8_service,
        )
        self.advisor_team_v9_service = AdvisorTeamCollaborationV9(
            self.analysis_repository,
            self.advisor_team_v8_service,
        )
        self.project_maintenance_v9_service = ProjectAutoMaintenanceCenter(
            self.analysis_repository,
            self.project_health_v7_service,
            project_root,
        )
        self.decision_hub_v9_service = V9DecisionHubOrchestrator(
            advisor_context_service=self.ai_advisor_context_service,
            memory_service=self.long_term_memory_v8_service,
            prediction_service=self.prediction_v8_service,
            operations_service=self.real_operations_v9_service,
            goal_service=self.strategic_goal_v9_service,
            validation_service=self.decision_validation_v9_service,
            strategy_service=self.team_strategy_v9_service,
            simulator_service=self.decision_simulator_v9_service,
            personal_strategy_service=self.personal_strategy_v9_service,
            problem_service=self.proactive_problem_v9_service,
            offline_service=self.offline_capability_v9_service,
            team_service=self.advisor_team_v9_service,
            project_maintenance_service=self.project_maintenance_v9_service,
            v8_risk_service=self.risk_warning_v8_service,
            environment=self.data_environment,
        )
        environment_paths = (
            self.environment_manager.paths_for(self.data_environment)
            if self.environment_manager is not None else None
        )
        v91_database_paths = (
            environment_paths.all_databases() if environment_paths is not None else (
                self.database_path, self.knowledge_database_path,
                self.analysis_database_path, self.batch_import_database_path,
                self.content_analysis_database_path, self.runtime_database_path,
                self.game_rule_database_path,
                self.database_path.parent / "梦幻账号成长投资助手_等级生态库.sqlite3",
                self.database_path.parent / "梦幻账号成长投资助手_公式库.sqlite3",
            )
        )
        self.operations_management_v91_service = OperatingDataManagementService(
            self.analysis_repository
        )
        self.evidence_management_v91_service = EvidenceManagementService(
            self.analysis_repository
        )
        self.environment_check_v91_service = EnvironmentCheckService(
            project_root, v91_database_paths
        )
        self.model_configuration_template_v91_service = ModelConfigurationTemplateService(
            self.analysis_repository
        )
        self.diagnostic_package_v91_service = DiagnosticPackageService(
            project_root,
            self.environment_check_v91_service,
            self.analysis_repository,
            (
                project_root / "data" / "backups" / "production",
                project_root / "backup" / "project_versions",
            ),
        )
        self._daily_activity_update_inflight = False
        self._activity_reminder_inflight = False
        self.third_stage_ui = ThirdStageUI(self, self.analysis_repository)
        self.market_ui = MarketUI(self, self.analysis_repository)
        self.realtime_update_ui = RealtimeUpdateUI(self)
        self._chat_fact_recovery_results = (
            self.realtime_update_ui.service.recover_pending_user_chat_updates()
        )
        self._build_v085_knowledge_tab()
        self._build_knowledge_management_tab()
        self._build_panorama_tab()
        self._build_home_tab()
        self._build_overview_tab()
        self._build_primary_hubs()
        self.url_resources_ui = WebsiteResourceUI(
            self,
            runtime_repository=self.runtime_repository,
            learning_service=self.web_learning_service,
            submit_background=self._submit_background,
        )
        self.guide_center_ui = GuideCenterUI(
            self,
            service=self.guide_center_service,
            submit_background=self._submit_background,
            current_group=lambda: self.current_group_id,
            continue_ai=self._continue_guide_in_ai,
        )
        self.daily_activity_ui = DailyActivityUI(
            self,
            self.daily_activity_service,
            submit_background=self._submit_background,
            update_service=self.daily_activity_update_service,
        )
        self.v8_advisor_ui = V8AdvisorUI(
            self,
            orchestrator=self.intelligent_operations_v8_service,
            memory_service=self.long_term_memory_v8_service,
            operations_service=self.real_operations_v9_service,
            operations_management_service=self.operations_management_v91_service,
            review_service=self.review_v8_service,
            current_group=lambda: self.current_group_id,
            submit_background=self._submit_background,
        )
        self.v9_decision_hub_ui = V9DecisionHubUI(
            self,
            orchestrator=self.decision_hub_v9_service,
            goal_service=self.strategic_goal_v9_service,
            simulator_service=self.decision_simulator_v9_service,
            validation_service=self.decision_validation_v9_service,
            maintenance_service=self.project_maintenance_v9_service,
            diagnostic_service=self.diagnostic_package_v91_service,
            environment_check_service=self.environment_check_v91_service,
            evidence_service=self.evidence_management_v91_service,
            current_group=lambda: self.current_group_id,
            submit_background=self._submit_background,
            environment=self.data_environment,
        )
        self._initialize_navigation()
        self._refresh_groups()
        self.after(50, self._drain_background_results)
        # Normal launch always supplies the data-environment manager.  Direct
        # widget construction in isolated UI tests intentionally skips network IO.
        self.activity_auto_update_enabled = bool(
            self.environment_manager is not None
            or os.environ.get("MH_FORCE_ACTIVITY_AUTO_UPDATE", "").strip() == "1"
        )
        if self.activity_auto_update_enabled:
            self.after(800, self._start_daily_activity_update)
        self.after(30000, self._poll_live_sync)
        if self.data_environment == PRODUCTION:
            self.after(1800, lambda: self._start_trusted_folder_sync(auto=True))

    def destroy(self) -> None:
        """Cancel pending Tk callbacks so tests and normal shutdown stay quiet."""
        self._destroying = True
        try:
            for after_id in self.tk.call("after", "info"):
                try:
                    # Cancel the Tcl timer without asking the root widget to
                    # delete its Python command.  Some timers belong to child
                    # widgets (for example the responsive report table).  A
                    # root-level ``after_cancel`` deletes the Tcl command but
                    # leaves it in the child's cleanup list, which then makes
                    # normal shutdown fail with ``can't delete Tcl command``.
                    self.tk.call("after", "cancel", after_id)
                except Exception:
                    pass
            # A panorama refresh can still be closing its SQLite handles when
            # Windows is under full-regression load.  Give local background
            # work enough time to finish so shutdown never leaves a locked
            # database behind.  Threads remain daemonized for genuinely stuck
            # external calls, so normal process exit is still guaranteed.
            deadline = time.monotonic() + 10.0
            while self._background_threads and time.monotonic() < deadline:
                for thread in tuple(self._background_threads):
                    thread.join(timeout=0.05)
                    if not thread.is_alive():
                        self._background_threads.discard(thread)
            # Drop completed callbacks/results before Windows removes an
            # isolated data directory.  A callback can retain a repository
            # frame (and therefore an already-finished SQLite connection)
            # until the next cyclic collection even though its worker has
            # joined.  Explicit collection makes shutdown deterministic under
            # full-suite load and avoids transient WinError 32 file locks.
            while True:
                try:
                    self._background_results.get_nowait()
                except queue.Empty:
                    break
            gc.collect()
            try:
                # Deliver any already-queued ttk virtual events while the
                # widget hierarchy still exists.  This prevents a late
                # ThemeChanged callback from targeting a destroyed test root.
                self.update_idletasks()
                self.update()
            except tk.TclError:
                pass
        finally:
            super().destroy()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        self.ui_style = style
        if "vista" in style.theme_names() and style.theme_use() != "vista":
            style.theme_use("vista")
            # Flush ttk's virtual ThemeChanged event (not only idle geometry)
            # while the root is alive; otherwise fast smoke tests can deliver
            # it after destroy() and print a misleading Tcl error.
            self.update()
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
        style.configure("Section.TLabelframe.Label", font=("Microsoft YaHei UI", 11, "bold"))
        style.configure("TButton", padding=(8, 5))
        style.configure(
            "Treeview", rowheight=_scaled_ui_metric(27, self._ui_dpi_scale)
        )
        style.configure(
            "Multiline.Treeview", rowheight=_scaled_ui_metric(48, self._ui_dpi_scale)
        )
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))
        # A scrollable widget should react to the wheel under the pointer; the
        # user must not click a scrollbar first.  Bind the widget classes once
        # so every table, text area and question list behaves consistently.
        for widget_class in ("Treeview", "Text", "Listbox"):
            self.bind_class(
                widget_class,
                "<MouseWheel>",
                self._on_scrollable_widget_mousewheel,
            )
        # V9 adds three first-class decision pages.  Keep every navigation
        # entry visible at the supported 760px window height and common DPI
        # scaling without truncating button text.
        style.configure("Nav.TButton", anchor="w", padding=(12, 5))
        style.configure(
            "NavSelected.TButton",
            anchor="w",
            padding=(12, 5),
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.layout("Hidden.TNotebook.Tab", [])

    @staticmethod
    def _vertical_widget_can_scroll(widget: Any, delta: int) -> bool:
        """Return whether a widget can move in the requested wheel direction."""

        if not delta or widget is None or not hasattr(widget, "yview"):
            return False
        try:
            first, last = (float(value) for value in widget.yview())
        except (TypeError, ValueError, tk.TclError):
            return hasattr(widget, "yview_scroll")
        epsilon = 1e-6
        return first > epsilon if delta > 0 else last < (1.0 - epsilon)

    @staticmethod
    def _on_scrollable_widget_mousewheel(event: tk.Event[Any]) -> str | None:
        delta = int(getattr(event, "delta", 0) or 0)
        widget = getattr(event, "widget", None)
        if not delta or widget is None or not hasattr(widget, "yview_scroll"):
            return None
        # A nested table must consume the wheel only while it can actually
        # move.  At its top or bottom the event continues to the active page's
        # outer canvas, so the pointer never has to leave the table.
        if not AccountGrowthApp._vertical_widget_can_scroll(widget, delta):
            return None
        try:
            widget.yview_scroll(-3 if delta > 0 else 3, "units")
        except tk.TclError:
            return None
        return "break"

    def _bind_canvas_vertical_mousewheel(self, canvas: tk.Canvas) -> None:
        def belongs_to_canvas(widget: Any) -> bool:
            current = widget
            while current is not None:
                if current is canvas:
                    return True
                current = getattr(current, "master", None)
            return False

        def scroll(event: tk.Event[Any]) -> str | None:
            delta = int(getattr(event, "delta", 0) or 0)
            widget = getattr(event, "widget", None)
            if not delta or widget is None or not belongs_to_canvas(widget):
                return None
            if not canvas.winfo_exists() or not canvas.winfo_ismapped():
                return None
            if not self._vertical_widget_can_scroll(canvas, delta):
                return None
            canvas.yview_scroll(-3 if delta > 0 else 3, "units")
            return "break"

        canvas.bind("<MouseWheel>", scroll, add="+")
        # Canvas widget bindings are not inherited by child frames.  This
        # descendant-only bridge receives the event after an inner table has
        # reached its boundary.
        self.bind_all("<MouseWheel>", scroll, add="+")

    def _insert_wrapped_tree_row(
        self,
        tree: ttk.Treeview,
        values: Sequence[Any],
        widths: Sequence[int],
        *,
        iid: str | None = None,
        tags: Sequence[str] = (),
    ) -> str:
        """Insert complete text as compact continuation rows.

        Tk uses one row height for the whole Treeview.  Splitting an unusually
        long logical row prevents it from either being clipped or forcing huge
        empty gaps into every short row.
        """

        style_name = str(getattr(tree, "_mh_multiline_style", "") or "")
        if not style_name:
            style_name = f"Wrapped{id(tree)}.Treeview"
            setattr(tree, "_mh_multiline_style", style_name)
            self.ui_style.configure(
                style_name,
                rowheight=_scaled_ui_metric(29, self._ui_dpi_scale),
            )
            tree.configure(style=style_name)
            tree.tag_configure("urgent", foreground="#c62828")
        friendly_values = tuple(user_friendly_text(value) for value in values)
        chunks = split_wrapped_row(
            friendly_values,
            widths,
            # Windows ttk.Treeview clips embedded newlines even when its row
            # height is increased.  Use one visible line per continuation row
            # so every character can be reached with the right scrollbar.
            max_lines=1,
        )
        row_tags = list(tags)
        if is_urgent_text(" ".join(friendly_values)) and "urgent" not in row_tags:
            row_tags.append("urgent")
        first_id = ""
        for index, wrapped in enumerate(chunks):
            options: dict[str, Any] = {"values": wrapped}
            if iid is not None and index == 0:
                options["iid"] = iid
            if row_tags:
                options["tags"] = tuple(row_tags)
            inserted = str(tree.insert("", "end", **options))
            if not first_id:
                first_id = inserted
        return first_id

    @staticmethod
    def _normalize_ai_chat_send_mode(value: Any) -> str:
        mode = str(value or AI_CHAT_SEND_MODE_ENTER).strip().upper()
        return (
            mode
            if mode in {AI_CHAT_SEND_MODE_ENTER, AI_CHAT_SEND_MODE_CTRL_ENTER}
            else AI_CHAT_SEND_MODE_ENTER
        )

    def _load_ui_preferences(self) -> dict[str, Any]:
        try:
            if not self.ui_preferences_path.exists():
                return {}
            payload = json.loads(self.ui_preferences_path.read_text(encoding="utf-8"))
            return dict(payload) if isinstance(payload, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _save_ui_preferences(self) -> None:
        self.ui_preferences_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.ui_preferences_path.with_name(
            f".{self.ui_preferences_path.name}.{uuid.uuid4().hex}.tmp"
        )
        temporary.write_text(
            json.dumps(self._ui_preferences, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self.ui_preferences_path)

    def _save_ai_chat_send_mode(self) -> None:
        display = (
            self.ai_chat_send_mode_var.get()
            if hasattr(self, "ai_chat_send_mode_var")
            else AI_CHAT_SEND_MODE_LABELS[AI_CHAT_SEND_MODE_ENTER]
        )
        self._ai_chat_send_mode = self._normalize_ai_chat_send_mode(
            AI_CHAT_SEND_MODE_CODES.get(display, display)
        )
        self._ui_preferences["ai_chat_send_mode"] = self._ai_chat_send_mode
        self._save_ui_preferences()
        self._bind_ai_chat_send_shortcuts()
        if hasattr(self, "settings_chat_status_var"):
            self.settings_chat_status_var.set(
                "已保存：" + AI_CHAT_SEND_MODE_LABELS[self._ai_chat_send_mode]
            )
        if hasattr(self, "ai_chat_status_var"):
            self.ai_chat_status_var.set(
                "输入发送方式已切换为：" + AI_CHAT_SEND_MODE_LABELS[self._ai_chat_send_mode]
            )

    def _save_ai_output_mode(self, _event: Any = None) -> None:
        display = (
            self.ai_output_mode_var.get()
            if hasattr(self, "ai_output_mode_var")
            else OUTPUT_MODE_LABELS[OUTPUT_MODE_BOSS]
        )
        label_to_code = {
            label: code
            for code, label in OUTPUT_MODE_LABELS.items()
            if code in {OUTPUT_MODE_BOSS, OUTPUT_MODE_DETAILED, OUTPUT_MODE_EXPERT}
        }
        self._ai_output_mode = normalize_output_mode(label_to_code.get(display, display))
        self._ui_preferences["ai_output_mode"] = self._ai_output_mode
        self._save_ui_preferences()
        if hasattr(self, "ai_chat_status_var"):
            self.ai_chat_status_var.set(
                "回答模式已切换为：" + OUTPUT_MODE_LABELS[self._ai_output_mode]
            )

    def _show_ai_solution_details(self) -> None:
        details = str(self._last_ai_solution_details or "").strip()
        if not details:
            self.ai_copy_status_var.set("当前回答没有可展开的详细资料")
            return
        window = tk.Toplevel(self)
        window.title("AI顾问 · 详细资料")
        window.geometry("920x680")
        window.minsize(760, 520)
        host = ttk.Frame(window, padding=10)
        host.pack(fill="both", expand=True)
        ttk.Label(
            host,
            text="详细资料只用于核对；账号事实、价格和知识内容不会因查看而改变。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(0, 6))
        table = StructuredTextTable(host, height=20)
        table.pack(fill="both", expand=True)
        table.set_text(details)

    def _handle_ai_chat_key(self, event: tk.Event[Any]) -> str | None:
        text = self.ai_chat_input.get("1.0", "end-1c")
        state = int(getattr(event, "state", 0) or 0)
        action = resolve_ai_chat_key_action(
            self._ai_chat_send_mode,
            shift_pressed=bool(state & 0x0001),
            control_pressed=bool(state & 0x0004),
            input_text=text,
            has_attachments=bool(getattr(self, "_ai_chat_attachments", None)),
        )
        if action == "SEND":
            self._send_ai_chat()
            return "break"
        if action == "IGNORE":
            if hasattr(self, "ai_chat_status_var"):
                self.ai_chat_status_var.set("请输入有效文字后再发送；空白内容不会发送。")
            return "break"
        return None

    def _bind_ai_chat_send_shortcuts(self) -> None:
        if not hasattr(self, "ai_chat_input"):
            return
        self.ai_chat_input.bind("<Return>", self._handle_ai_chat_key)
        self.ai_chat_input.bind("<Shift-Return>", self._handle_ai_chat_key)
        self.ai_chat_input.bind("<Control-Return>", self._handle_ai_chat_key)

    def _build_layout(self) -> None:
        header = ttk.Frame(self, padding=(16, 12, 16, 8))
        header.pack(fill="x")
        self.app_title_label = ttk.Label(
            header,
            text=f"梦幻账号成长投资助手  V{__version__}",
            style="Title.TLabel",
        )
        self.app_title_label.grid(row=0, column=0, sticky="w")
        self.header_description_label = ttk.Label(
            header,
            text="个人AI助手：先看账号状态，再处理市场、资料与成长建议；所有正式写入均需你确认",
            foreground="#5b6570",
            wraplength=760,
            justify="left",
        )
        self.header_description_label.grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(3, 6)
        )

        environment_label = ENVIRONMENT_LABELS[self.data_environment]
        badge_colors = (
            ("#eaf4ee", "#1f6d42")
            if self.data_environment == PRODUCTION
            else ("#fff3cd", "#9a6700")
        )
        self.environment_badge = tk.Label(
            header,
            text=f"● {environment_label}",
            bg=badge_colors[0],
            fg=badge_colors[1],
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=10,
            pady=5,
        )
        self.environment_badge.grid(row=0, column=1, sticky="e", pady=(0, 4))

        selector = ttk.LabelFrame(header, text="当前录入对象（全局唯一选择入口）", padding=8)
        self.global_selector_frame = selector
        selector.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Label(selector, text="五开组合").grid(row=0, column=0, padx=(0, 6))
        self.group_combo = ttk.Combobox(selector, width=36, state="readonly")
        self.group_combo.grid(row=0, column=1, sticky="ew", padx=(0, 12))
        self.group_combo.bind("<<ComboboxSelected>>", self._on_group_combo)
        ttk.Label(selector, text="账号").grid(row=0, column=2, padx=(0, 6))
        self.account_combo = ttk.Combobox(selector, width=36, state="readonly")
        self.account_combo.grid(row=0, column=3, sticky="ew", padx=(0, 10))
        self.account_combo.bind("<<ComboboxSelected>>", self._on_account_combo)
        self.version_var = tk.StringVar(value="当前状态：尚无资料")
        ttk.Label(selector, textvariable=self.version_var, foreground="#2e74b5").grid(
            row=0, column=4
        )
        selector.columnconfigure(1, weight=1)
        selector.columnconfigure(3, weight=1)
        header.columnconfigure(0, weight=1)
        header.bind(
            "<Configure>",
            lambda event: self.header_description_label.configure(
                wraplength=max(480, int(event.width) - 40)
            ),
            add="+",
        )

        self.main_body = ttk.Frame(self, padding=(16, 0, 16, 8))
        self.main_body.pack(fill="both", expand=True)
        self.navigation_panel = ttk.Frame(self.main_body, width=160)
        self.navigation_panel.pack(side="left", fill="y", padx=(0, 10))
        self.navigation_panel.pack_propagate(False)
        ttk.Label(
            self.navigation_panel, text="功能导航", font=("Microsoft YaHei UI", 12, "bold")
        ).pack(fill="x", pady=(4, 8))
        self.navigation_main_frame = ttk.Frame(self.navigation_panel)
        self.navigation_main_frame.pack(fill="x")
        ttk.Label(
            self.navigation_panel,
            text="选择一个入口，相关功能会在右侧显示。",
            foreground="#5b6570",
            wraplength=145,
            justify="left",
        ).pack(fill="x", pady=(12, 0))

        self.notebook = ttk.Notebook(self.main_body, style="Hidden.TNotebook")
        self.notebook.pack(side="left", fill="both", expand=True)

        self.group_tab = ttk.Frame(self.notebook, padding=12)
        self.account_tab = ttk.Frame(self.notebook, padding=12)
        self.character_tab = ttk.Frame(self.notebook, padding=12)
        self.equipment_tab = ttk.Frame(self.notebook, padding=12)
        self.pet_tab = ttk.Frame(self.notebook, padding=12)
        self.cultivation_tab = ttk.Frame(self.notebook, padding=12)
        self.investment_tab = ttk.Frame(self.notebook, padding=12)
        self.knowledge_tab = ttk.Frame(self.notebook, padding=12)
        self.personal_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.group_tab, text="1. 五开组合")
        self.notebook.add(self.account_tab, text="2. 账号档案")
        self.notebook.add(self.character_tab, text="3. 角色属性")
        self.notebook.add(self.equipment_tab, text="4. 装备摘要")
        self.notebook.add(self.pet_tab, text="5. 宝宝摘要")
        self.notebook.add(self.cultivation_tab, text="6. 修炼与资源")
        self.notebook.add(self.investment_tab, text="7. 投资记录")
        self.notebook.add(self.knowledge_tab, text="8. 攻略检索")
        self.notebook.add(self.personal_tab, text="9. 个人资料库")

        self._build_group_tab()
        self._build_account_tab()
        self._build_character_tab()
        self._build_equipment_tab()
        self._build_pet_tab()
        self._build_cultivation_tab()
        self._build_investment_tab()
        self._build_knowledge_tab()
        self._build_personal_tab()

        self.status_var = tk.StringVar(
            value=(
                f"当前环境：{ENVIRONMENT_LABELS[self.data_environment]}｜"
                "所有正式写入都需要用户确认"
            )
        )
        status = ttk.Label(
            self,
            textvariable=self.status_var,
            anchor="w",
            padding=(16, 5),
            foreground="#5b6570",
        )
        status.pack(fill="x")

    def _initialize_navigation(self) -> None:
        self.navigation_targets = {
            "首页": (self.home_tab, self._refresh_home),
            "AI助手": (self.overview_tab, self._refresh_overview),
            "决策中枢": (
                self.v9_decision_hub_ui.decision_frame,
                self.v9_decision_hub_ui.refresh_decision,
            ),
            "长期战略": (
                self.v9_decision_hub_ui.goal_frame,
                self.v9_decision_hub_ui.refresh_goal,
            ),
            "AI经营": (self.v8_advisor_ui.operations_frame, self.v8_advisor_ui.refresh_operations),
            "长期记忆": (self.v8_advisor_ui.memory_frame, self.v8_advisor_ui.refresh_memory),
            "复盘": (self.v8_advisor_ui.review_frame, self.v8_advisor_ui.refresh_review),
            "账号": (self.panorama_tab, self._refresh_panorama_versions),
            "每日活动": (self.daily_activity_ui.frame, self.daily_activity_ui.refresh),
            "攻略": (self.guide_center_ui.frame, self.guide_center_ui.refresh),
            "知识库": (self.personal_tab, self._refresh_module_knowledge),
            "网址": (self.url_resources_ui.frame, self.url_resources_ui.refresh),
            "项目健康": (
                self.v9_decision_hub_ui.maintenance_frame,
                self.v9_decision_hub_ui.refresh_maintenance,
            ),
            "设置": (self.settings_hub_tab, self._refresh_settings_data),
        }
        # 旧模块仍保留在后台，只取消“市场/资料”的一级入口。
        self.navigation_aliases = {}
        self.navigation_hidden_targets = {
            "市场": (self.market_hub_tab, None),
            "资料": (self.data_hub_tab, None),
        }
        self.navigation_groups = self.navigation_targets
        self.navigation_main_buttons: dict[str, ttk.Button] = {}
        for child in self.navigation_main_frame.winfo_children():
            child.destroy()
        for group_name in self.navigation_targets:
            button = ttk.Button(
                self.navigation_main_frame,
                text=group_name,
                style="Nav.TButton",
                command=lambda name=group_name: self._select_navigation_group(name),
            )
            button.pack(fill="x", pady=1)
            self.navigation_main_buttons[group_name] = button
        self._select_navigation_group("首页")

    def _select_navigation_group(self, group_name: str) -> None:
        group_name = self.navigation_aliases.get(group_name, group_name)
        target = self.navigation_targets.get(group_name) or self.navigation_hidden_targets.get(
            group_name
        )
        if target is None:
            raise KeyError(group_name)
        frame, callback = target
        for name, button in self.navigation_main_buttons.items():
            button.configure(style="NavSelected.TButton" if name == group_name else "Nav.TButton")
        self._navigate_to_page(frame, callback)
        self.status_var.set(f"已进入：{group_name}")

    def _navigate_to_page(self, frame: ttk.Frame, callback=None) -> None:
        """Show the requested page immediately and refresh it only when stale.

        Selecting a navigation entry must never wait for database work.  The
        visible page changes first; refresh callbacks are coalesced for a short
        period so repeatedly switching between pages does not rebuild the same
        account/knowledge data.
        """
        self.notebook.select(frame)
        if callback is None:
            return
        cache_key = str(frame)
        now = time.monotonic()
        refreshed_at = self._page_refresh_times.get(cache_key, 0.0)
        if now - refreshed_at < self._page_cache_seconds:
            return
        self._page_refresh_times[cache_key] = now
        self.after_idle(callback)

    def _build_overview_tab(self) -> None:
        """Build the lightweight AI landing page.

        ``home_tab`` is the five-account cockpit.  This page intentionally owns
        only AI status, recent summaries and the button that reveals the single
        independent chat controller.  It must never embed or recreate the chat
        transcript/input widgets.
        """
        self.overview_tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(self.overview_tab, text="AI助手")

        overview_background = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        self.overview_canvas = tk.Canvas(
            self.overview_tab,
            highlightthickness=0,
            borderwidth=0,
            background=overview_background,
        )
        self.overview_scrollbar = ttk.Scrollbar(
            self.overview_tab, orient="vertical", command=self.overview_canvas.yview
        )
        self.overview_canvas.configure(yscrollcommand=self.overview_scrollbar.set)
        self.overview_canvas.pack(side="left", fill="both", expand=True)
        self.overview_scrollbar.pack(side="right", fill="y")
        self.overview_content = ttk.Frame(self.overview_canvas, padding=(0, 0, 8, 8))
        self.overview_content_window = self.overview_canvas.create_window(
            (0, 0), window=self.overview_content, anchor="nw"
        )
        self.overview_content.bind(
            "<Configure>",
            lambda _event: self.overview_canvas.configure(
                scrollregion=self.overview_canvas.bbox("all")
            ),
        )
        self.overview_canvas.bind(
            "<Configure>",
            lambda event: self.overview_canvas.itemconfigure(
                self.overview_content_window, width=event.width
            ),
        )
        self.bind_all("<MouseWheel>", self._on_overview_mousewheel, add="+")

        heading = ttk.Frame(self.overview_content)
        heading.pack(fill="x")
        title_box = ttk.Frame(heading)
        title_box.pack(side="left", fill="x", expand=True)
        ttk.Label(
            title_box,
            text="AI助手",
            font=("Microsoft YaHei UI", 18, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            title_box,
            text="这里显示AI状态与最近记录；完整对话在独立聊天窗口中进行。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(3, 0))
        self.overview_open_chat_button = ttk.Button(
            heading,
            text="打开AI聊天窗口",
            command=self._open_ai_chat_window,
        )
        self.overview_open_chat_button.pack(side="right", padx=(8, 0))

        ai_entry = ttk.LabelFrame(self.overview_content, text="最近对话摘要", padding=12)
        ai_entry.pack(fill="x", pady=(14, 10))
        self.overview_ai_summary_var = tk.StringVar(value="最近AI结论：尚未完成分析")
        self.overview_ai_time_var = tk.StringVar(value="最近分析时间：暂无")
        self.overview_ai_summary_tree = self._create_variable_mapping_table(
            ai_entry,
            (
                ("最近AI结论", self.overview_ai_summary_var),
                ("最近分析时间", self.overview_ai_time_var),
            ),
            height=8,
            item_heading="记录项目",
            content_heading="最近内容",
            item_width=150,
            content_width=820,
            content_chars=68,
        )

        state_frame = ttk.LabelFrame(
            self.overview_content, text="AI状态", padding=14
        )
        state_frame.pack(fill="x", pady=(0, 10))
        self.overview_ai_status_var = tk.StringVar(value="AI状态：空闲")
        self.overview_data_update_var = self.home_data_update_var
        self.overview_ai_read_state_var = self.home_ai_read_state_var
        self.overview_account_data_state_var = self.home_account_data_state_var
        self.overview_ai_state_tree = self._create_variable_mapping_table(
            state_frame,
            (
                ("对话状态", self.overview_ai_status_var),
                ("最近数据更新时间", self.overview_data_update_var),
                ("AI当前读取状态", self.overview_ai_read_state_var),
                ("当前账号数据状态", self.overview_account_data_state_var),
            ),
            height=8,
            item_heading="状态项目",
            content_heading="当前状态",
            item_width=160,
            content_width=810,
            content_chars=66,
        )

        analysis_actions = ttk.LabelFrame(
            self.overview_content, text="AI分析入口", padding=12
        )
        analysis_actions.pack(fill="x", pady=(0, 10))
        self.overview_analysis_buttons: dict[str, tk.Button] = {}
        quick_analyses = (
            ("五开分析", "请分析我的五开整体情况，指出当前阶段、最大短板和前三项提升建议。"),
            ("投资分析", "请结合当前账号、资产和价格记录分析下一步游戏币投入方向。"),
            ("装备决策", "我想分析一件装备适合买给哪个号，请告诉我需要提供哪些属性。"),
            ("宝宝分析", "我想分析一只宝宝是否适合当前五开，请告诉我需要提供哪些属性。"),
        )
        for index, (label, question) in enumerate(quick_analyses):
            button = tk.Button(
                analysis_actions,
                text=label,
                height=2,
                relief="solid",
                borderwidth=1,
                font=("Microsoft YaHei UI", 10, "bold"),
                background="#ffffff",
                activebackground="#dbeafe",
                foreground="#12385b",
                command=lambda value=question: self._open_overview_analysis(value),
            )
            row, column = divmod(index, 2)
            button.grid(
                row=row,
                column=column,
                sticky="nsew",
                padx=(0, 8 if column == 0 else 0),
                pady=(0, 8 if row == 0 else 0),
            )
            analysis_actions.columnconfigure(column, weight=1, uniform="overview_action")
            analysis_actions.rowconfigure(row, weight=1)
            self.overview_analysis_buttons[label] = button

        history = ttk.LabelFrame(self.overview_content, text="最近分析记录", padding=12)
        history.pack(fill="both", expand=True, pady=(0, 10))
        columns = ("time", "goal", "status", "model")
        self.overview_analysis_tree = ttk.Treeview(
            history, columns=columns, show="headings", height=8
        )
        headings = {
            "time": ("时间", 155),
            "goal": ("分析目标", 520),
            "status": ("状态", 90),
            "model": ("模型", 160),
        }
        for column, (title, width) in headings.items():
            self.overview_analysis_tree.heading(column, text=title)
            self.overview_analysis_tree.column(column, width=width, anchor="w")
        overview_history_y = ttk.Scrollbar(
            history, orient="vertical", command=self.overview_analysis_tree.yview
        )
        overview_controls = self._install_table_controls(
            history,
            self.overview_analysis_tree,
            layout_key="ai_recent_analysis",
            weights=(0.17, 0.48, 0.12, 0.23),
            minimums=(125, 260, 85, 125),
        )
        overview_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.overview_analysis_tree.configure(yscrollcommand=overview_history_y.set)
        self.overview_analysis_tree.grid(row=1, column=0, sticky="nsew")
        overview_history_y.grid(row=1, column=1, sticky="ns")
        self.overview_history_status_var = tk.StringVar(value="最近记录将在后台读取。")
        ttk.Label(
            history, textvariable=self.overview_history_status_var, foreground="#5b6570"
        ).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(7, 0))
        history.columnconfigure(0, weight=1)
        history.rowconfigure(1, weight=1)

        actions = ttk.LabelFrame(self.overview_content, text="管理入口", padding=14)
        actions.pack(fill="x")
        for label, callback in (
            ("打开AI聊天窗口", self._open_ai_chat_window),
            ("正式分析记录", lambda: self._navigate_to_page(self.third_stage_ui.history_tab)),
            ("模型设置", lambda: self._navigate_to_page(self.third_stage_ui.model_tab)),
        ):
            ttk.Button(actions, text=label, command=callback).pack(
                side="left", padx=(0, 8)
            )

    def _on_overview_mousewheel(self, event: tk.Event[Any]) -> str | None:
        if not hasattr(self, "overview_tab") or not self.overview_tab.winfo_ismapped():
            return None
        delta = int(getattr(event, "delta", 0) or 0)
        if not delta:
            return None
        self.overview_canvas.yview_scroll(-3 if delta > 0 else 3, "units")
        return "break"

    def _open_overview_analysis(self, question: str) -> None:
        self._pending_ai_quick_question = str(question or "").strip()
        self._open_ai_chat_window()

    def _refresh_overview(self) -> None:
        """Refresh only the lightweight AI landing state.

        Page selection never opens/rebuilds the chat window and never calls a
        model or knowledge search.  The small analysis-history query is sent to
        the existing background worker.
        """
        response = str(self._last_ai_response_text or "").strip()
        self.overview_ai_summary_var.set(
            "最近AI结论：" + (response[:160].replace("\n", " ") + ("……" if len(response) > 160 else ""))
            if response else "最近AI结论：尚未完成分析"
        )
        self.overview_ai_time_var.set(
            "最近分析时间：" + (self._last_ai_response_at or "暂无")
        )
        self.overview_ai_status_var.set(
            "AI状态：正在分析（独立聊天窗口可继续查看进度）"
            if self._ai_chat_busy else "AI状态：空闲，等待打开独立聊天窗口"
        )
        group_id = self.current_group_id
        if group_id is None:
            self.overview_history_status_var.set("尚未选择五开，暂无可显示的分析记录。")
            for item in self.overview_analysis_tree.get_children():
                self.overview_analysis_tree.delete(item)
            return

        def completed(rows: list[dict[str, Any]]) -> None:
            for item in self.overview_analysis_tree.get_children():
                self.overview_analysis_tree.delete(item)
            for row in rows:
                self._insert_wrapped_tree_row(
                    self.overview_analysis_tree,
                    (
                        row.get("created_at") or "",
                        row.get("user_goal") or row.get("analysis_goal") or "未记录目标",
                        row.get("status") or "",
                        row.get("model_name") or row.get("profile_name") or "未记录",
                    ),
                    (16, 42, 12, 20),
                )
            self.overview_history_status_var.set(
                f"已显示最近{len(rows)}条正式分析；完整聊天内容只在独立窗口显示。"
                if rows else "当前没有正式分析记录。"
            )

        self._submit_background(
            lambda: self.analysis_repository.list_analysis_runs(int(group_id), limit=8),
            completed,
            lambda error: self.overview_history_status_var.set(f"最近记录读取失败：{error}"),
        )

    def _open_growth_advice_question(self, question: str) -> None:
        self._set_ai_quick_question(question)
        self._open_ai_chat_window()

    def _build_primary_hubs(self) -> None:
        """Build right-side landing pages outside the AI decision home."""
        self.market_hub_tab = ttk.Frame(self.notebook, padding=16)
        self.data_hub_tab = ttk.Frame(self.notebook, padding=16)
        self.settings_hub_tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(self.market_hub_tab, text="市场入口")
        self.notebook.add(self.data_hub_tab, text="资料入口")
        self.notebook.add(self.settings_hub_tab, text="设置入口")
        self._build_market_hub()
        self._build_data_hub()
        self._build_settings_hub()

    @staticmethod
    def _hub_heading(parent: ttk.Frame, title: str, description: str) -> None:
        ttk.Label(parent, text=title, font=("Microsoft YaHei UI", 17, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            parent,
            text=description,
            foreground="#5b6570",
            wraplength=920,
            justify="left",
        ).pack(fill="x", anchor="w", pady=(4, 14))

    def _build_market_hub(self) -> None:
        self._hub_heading(
            self.market_hub_tab,
            "市场",
            "看到装备或宝宝时，先用一句话录入，再查看历史价格和购买分析。价格始终以游戏币为主。",
        )
        quick = ttk.LabelFrame(
            self.market_hub_tab, text="直接输入物品信息", padding=12
        )
        quick.pack(fill="x")
        self.market_hub_input = tk.Text(
            quick, height=4, wrap="word", font=("Microsoft YaHei UI", 11)
        )
        self.market_hub_input.pack(fill="x")
        self.market_hub_input.insert(
            "1.0", "例如：109女儿村鞋子，敏捷40，速度60，价格3000万游戏币"
        )
        ttk.Button(
            quick,
            text="识别并进入市场观察",
            command=lambda: self._run_action(self._market_hub_parse),
        ).pack(anchor="e", pady=(8, 0))

        actions = ttk.LabelFrame(
            self.market_hub_tab, text="常用市场功能", padding=12
        )
        actions.pack(fill="both", expand=True, pady=(12, 0))
        cards = (
            (
                "价格记录",
                "查询历史价格、兑换比例和中位数参考区间。",
                self.third_stage_ui.price_tab,
            ),
            (
                "市场观察",
                "保存逛摊、藏宝阁或交易时看到的真实样本。",
                self.market_ui.observation_tab,
            ),
            (
                "装备宝宝购买分析",
                "结合当前账号、历史样本和攻略判断是否适合购买。",
                self.market_ui.analysis_tab,
            ),
        )
        for index, (title, description, target) in enumerate(cards):
            card = ttk.LabelFrame(actions, text=title, padding=14)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 10 if index < 2 else 0))
            ttk.Label(card, text=description, wraplength=240, justify="left").pack(
                fill="x", anchor="w"
            )
            ttk.Button(
                card,
                text=f"进入{title}",
                command=lambda frame=target: self._navigate_to_page(frame),
            ).pack(anchor="w", pady=(12, 0))
            actions.columnconfigure(index, weight=1, uniform="market_hub")

    def _market_hub_parse(self) -> None:
        raw = self.market_hub_input.get("1.0", "end-1c").strip()
        if not raw:
            raise ValidationError("请先输入看到的装备或宝宝信息")
        self.market_ui.market_raw_text.delete("1.0", "end")
        self.market_ui.market_raw_text.insert("1.0", raw)
        self.market_ui._parse_observation()
        self._navigate_to_page(self.market_ui.observation_tab)

    def _build_v085_knowledge_tab(self) -> None:
        self.v085_knowledge_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.v085_knowledge_tab, text="19. 实时知识与网页学习")
        ttk.Label(
            self.v085_knowledge_tab, text="实时知识同步与安全学习", style="Title.TLabel"
        ).pack(anchor="w")
        ttk.Label(
            self.v085_knowledge_tab,
            text="网页只生成待审核知识；确认前不进入AI正式上下文，也不会修改账号事实。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(2, 8))

        sync = ttk.LabelFrame(self.v085_knowledge_tab, text="威海卫实时资料", padding=8)
        sync.pack(fill="x")
        self.v085_sync_status_var = tk.StringVar(value=f"监控：{self.watch_root}")
        ttk.Label(sync, textvariable=self.v085_sync_status_var).pack(side="left", fill="x", expand=True)
        ttk.Button(sync, text="立即检查并同步", command=lambda: self._run_action(self._v085_sync_now)).pack(side="right")

        web = ttk.LabelFrame(self.v085_knowledge_tab, text="网页知识读取", padding=8)
        web.pack(fill="x", pady=(8, 0))
        self.v085_url_var = tk.StringVar()
        ttk.Entry(web, textvariable=self.v085_url_var).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.v085_target_var = tk.StringVar(value="攻略库")
        ttk.Combobox(
            web,
            textvariable=self.v085_target_var,
            values=("攻略库", "游戏规则库", "公共知识库", "公式候选库"),
            state="readonly",
            width=13,
        ).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(web, text="读取并生成候选", command=lambda: self._run_action(self._v085_read_url)).grid(row=0, column=2)
        ttk.Button(
            web,
            text="公开搜索公式候选",
            command=self._start_public_formula_search,
        ).grid(row=0, column=3, padx=(8, 0))
        web.columnconfigure(0, weight=1)

        panes = ttk.Panedwindow(self.v085_knowledge_tab, orient="horizontal")
        panes.pack(fill="both", expand=True, pady=(8, 0))
        candidate_frame = ttk.LabelFrame(panes, text="知识审核", padding=6)
        asset_frame = ttk.LabelFrame(panes, text="团队资产池", padding=6)
        panes.add(candidate_frame, weight=1)
        panes.add(asset_frame, weight=1)
        self.v085_candidate_tree = ttk.Treeview(candidate_frame, columns=("id", "target", "status", "title", "source"), show="headings", height=12)
        for key, title, width in (("id", "ID", 55), ("target", "目标库", 85), ("status", "状态", 75), ("title", "标题", 190), ("source", "来源网址", 210)):
            self.v085_candidate_tree.heading(key, text=title)
            self.v085_candidate_tree.column(key, width=width, anchor="w")
        self.v085_candidate_tree.pack(fill="both", expand=True)
        cbuttons = ttk.Frame(candidate_frame)
        cbuttons.pack(fill="x", pady=(6, 0))
        ttk.Button(cbuttons, text="刷新", command=self._refresh_v085_data).pack(side="left")
        ttk.Button(cbuttons, text="确认进入知识库", command=lambda: self._run_action(lambda: self._v085_review(True))).pack(side="left", padx=6)
        ttk.Button(cbuttons, text="废弃", command=lambda: self._run_action(lambda: self._v085_review(False))).pack(side="left")

        self.v085_asset_tree = ttk.Treeview(asset_frame, columns=("id", "type", "name", "status"), show="headings", height=12)
        for key, title, width in (("id", "ID", 55), ("type", "类型", 80), ("name", "物品", 230), ("status", "状态", 80)):
            self.v085_asset_tree.heading(key, text=title)
            self.v085_asset_tree.column(key, width=width, anchor="w")
        self.v085_asset_tree.pack(fill="both", expand=True)
        abuttons = ttk.Frame(asset_frame)
        abuttons.pack(fill="x", pady=(6, 0))
        ttk.Button(abuttons, text="分析选中资产去向", command=lambda: self._run_action(self._v085_recommend_asset)).pack(side="left")
        ttk.Button(abuttons, text="标记待出售", command=lambda: self._run_action(lambda: self._v085_asset_transition("SELL"))).pack(side="left", padx=6)
        ttk.Button(abuttons, text="确认已出售", command=lambda: self._run_action(lambda: self._v085_asset_transition("SOLD"))).pack(side="left")
        self._refresh_v085_data()

    def _build_knowledge_management_tab(self) -> None:
        """Build the AI-facing knowledge intake and audit center."""
        self.knowledge_management_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.knowledge_management_tab, text="AI知识管理中心")
        ttk.Label(
            self.knowledge_management_tab,
            text="AI知识管理中心",
            font=("Microsoft YaHei UI", 16, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            self.knowledge_management_tab,
            text=(
                "新增资料会自动分类、打标签、去重、检查冲突并生成AI检索摘要。"
                "账号事实只分流到账号导入流程，AI绝不会在这里修改账号事实。"
            ),
            foreground="#5b6570",
            wraplength=960,
            justify="left",
        ).pack(fill="x", anchor="w", pady=(3, 9))

        controls = ttk.LabelFrame(
            self.knowledge_management_tab, text="新增资料自动分析", padding=9
        )
        controls.pack(fill="x")
        ttk.Label(controls, text="可信等级").pack(side="left")
        self.knowledge_management_trust_var = tk.StringVar(value="C")
        ttk.Combobox(
            controls,
            textvariable=self.knowledge_management_trust_var,
            values=("S", "A", "B", "C"),
            width=5,
            state="readonly",
        ).pack(side="left", padx=(6, 12))
        ttk.Button(
            controls,
            text="选择资料并自动分析",
            command=self._start_knowledge_material_analysis,
        ).pack(side="left")
        ttk.Button(
            controls, text="刷新", command=self._refresh_knowledge_management
        ).pack(side="left", padx=(8, 0))
        self.game_knowledge_sync_button = ttk.Button(
            controls,
            text="同步官方游戏资料",
            command=self._start_game_knowledge_catalog_sync,
        )
        self.game_knowledge_sync_button.pack(side="left", padx=(8, 0))
        self.knowledge_management_status_var = tk.StringVar(value="等待选择资料")
        ttk.Label(
            controls,
            textvariable=self.knowledge_management_status_var,
            foreground="#1f4e79",
        ).pack(side="right")

        coverage_frame = ttk.LabelFrame(
            self.knowledge_management_tab, text="游戏知识覆盖状态", padding=6
        )
        coverage_frame.pack(fill="x", pady=(9, 0))
        self.game_knowledge_coverage_tree = ttk.Treeview(
            coverage_frame,
            columns=("domain", "status", "count", "missing"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("domain", "知识领域", 180), ("status", "覆盖状态", 90),
            ("count", "已确认条目", 90), ("missing", "仍需补充/版本提醒", 590),
        ):
            self.game_knowledge_coverage_tree.heading(key, text=title)
            self.game_knowledge_coverage_tree.column(key, width=width, anchor="w")
        self.game_knowledge_coverage_tree.pack(fill="x", expand=True)
        ttk.Label(
            coverage_frame,
            text="BASELINE表示已达到可用基础，不等于覆盖游戏全部历史版本；实时活动仍按当天官方来源核验。",
            foreground="#9a6700",
        ).pack(anchor="w", pady=(4, 0))

        panes = ttk.Panedwindow(self.knowledge_management_tab, orient="vertical")
        panes.pack(fill="both", expand=True, pady=(9, 0))
        analysis_frame = ttk.LabelFrame(panes, text="自动分析与分流记录", padding=6)
        conflict_frame = ttk.LabelFrame(panes, text="待确认知识冲突", padding=6)
        panes.add(analysis_frame, weight=3)
        panes.add(conflict_frame, weight=2)

        self.knowledge_management_tree = ttk.Treeview(
            analysis_frame,
            columns=("id", "source", "type", "destination", "category", "tags", "trust", "status"),
            show="headings",
            height=11,
        )
        for key, title, width in (
            ("id", "ID", 55), ("source", "来源", 190), ("type", "识别类型", 100),
            ("destination", "分流", 95), ("category", "分类", 90),
            ("tags", "标签", 230), ("trust", "可信", 55), ("status", "状态", 110),
        ):
            self.knowledge_management_tree.heading(key, text=title)
            self.knowledge_management_tree.column(key, width=width, anchor="w")
        self.knowledge_management_tree.pack(fill="both", expand=True)

        self.knowledge_conflict_tree = ttk.Treeview(
            conflict_frame,
            columns=("id", "left", "right", "type", "details"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("id", "ID", 55), ("left", "资料A", 210), ("right", "资料B", 210),
            ("type", "冲突类型", 110), ("details", "差异", 360),
        ):
            self.knowledge_conflict_tree.heading(key, text=title)
            self.knowledge_conflict_tree.column(key, width=width, anchor="w")
        self.knowledge_conflict_tree.pack(fill="both", expand=True)
        ttk.Label(
            conflict_frame,
            text="冲突只提示人工核对，不自动覆盖；已确认知识才进入AI正式检索上下文。",
            foreground="#9a6700",
        ).pack(anchor="w", pady=(5, 0))
        self._refresh_knowledge_management()

    def _start_knowledge_material_analysis(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="选择需要自动分析的资料",
            filetypes=(
                ("支持的资料", "*.txt *.md *.doc *.docx *.pdf *.xls *.xlsx"),
                ("所有文件", "*.*"),
            ),
        )
        if not paths:
            return
        trust = self.knowledge_management_trust_var.get()
        selected = [Path(item) for item in paths]
        self.knowledge_management_status_var.set(f"正在分析{len(selected)}个文件……")

        def worker() -> list[Any]:
            return [
                self.knowledge_management_service.analyze_file(path, trust_level=trust)
                for path in selected
            ]

        def completed(results: list[Any]) -> None:
            duplicate = sum(1 for row in results if row.duplicate)
            conflicts = sum(int(row.conflict_count) for row in results)
            facts = sum(1 for row in results if row.destination == "ACCOUNT_FACT")
            references = sum(1 for row in results if row.destination == "REFERENCE")
            self.knowledge_management_status_var.set(
                f"完成{len(results)}个｜事实分流{facts}｜参考库{references}｜重复{duplicate}｜冲突{conflicts}"
            )
            self._refresh_knowledge_management()

        def failed(exc: Exception) -> None:
            self.knowledge_management_status_var.set(f"分析失败：{exc}")
            messagebox.showerror("AI知识管理中心", str(exc), parent=self)

        self._submit_background(worker, completed, failed)

    def _refresh_knowledge_management(self) -> None:
        if not hasattr(self, "knowledge_management_tree"):
            return
        self.knowledge_management_tree.delete(*self.knowledge_management_tree.get_children())
        for row in self.runtime_repository.list_knowledge_ingestions(limit=500):
            self.knowledge_management_tree.insert(
                "", "end", iid=f"knowledge-analysis-{row['knowledge_analysis_id']}",
                values=(
                    row["knowledge_analysis_id"], row.get("source_name"),
                    row.get("detected_type"), row.get("destination"), row.get("category"),
                    row.get("tags"), row.get("source_trust_level"), row.get("status"),
                ),
            )
        self.knowledge_conflict_tree.delete(*self.knowledge_conflict_tree.get_children())
        for row in self.runtime_repository.list_knowledge_conflicts(limit=500):
            details = json.dumps(row.get("details") or {}, ensure_ascii=False)
            self.knowledge_conflict_tree.insert(
                "", "end", iid=f"knowledge-conflict-{row['knowledge_conflict_id']}",
                values=(
                    row["knowledge_conflict_id"], row.get("candidate_title"),
                    row.get("conflicting_title"), row.get("conflict_type"), details,
                ),
            )
        coverage_tree = getattr(self, "game_knowledge_coverage_tree", None)
        if coverage_tree is not None and coverage_tree.winfo_exists():
            coverage_tree.delete(*coverage_tree.get_children())
            for row in self.game_knowledge_catalog_service.coverage_report():
                coverage_tree.insert(
                    "", "end", iid=f"game-coverage-{row['domain_key']}",
                    values=(
                        row.get("display_name"), row.get("coverage_status"),
                        row.get("confirmed_count"),
                        "；".join(row.get("missing") or []) or "随版本持续校验",
                    ),
                )

    def _start_game_knowledge_catalog_sync(self) -> None:
        if not messagebox.askyesno(
            "同步官方游戏资料",
            "将按受控官方网址清单同步装备、召唤兽、技能、道具、任务和副本资料。\n"
            "正式环境会先备份9个数据库；不会修改账号事实、资产或投资记录。\n\n是否继续？",
            parent=self,
        ):
            return
        button = getattr(self, "game_knowledge_sync_button", None)
        if button is not None:
            button.configure(state="disabled")
        self.knowledge_management_status_var.set("正在备份并同步官方游戏资料……")

        def worker() -> dict[str, Any]:
            backup = None
            if self.environment_manager is not None:
                backup = self.environment_manager.backup_environment(
                    self.data_environment,
                    reason="同步官方游戏知识目录前自动备份",
                )
            result = self.game_knowledge_catalog_service.import_official_catalog()
            return {"backup": backup, "result": result}

        def completed(payload: dict[str, Any]) -> None:
            result = dict(payload.get("result") or {})
            sources = list(result.get("sources") or [])
            failures = list(result.get("failures") or [])
            entities = sum(int(row.get("entities") or 0) for row in sources)
            self.knowledge_management_status_var.set(
                f"官方资料同步完成：来源{len(sources)}，实体{entities}，失败{len(failures)}"
            )
            if button is not None:
                button.configure(state="normal")
            if self.current_group_id is not None:
                self.advisor_chat_service.invalidate_analysis_caches(int(self.current_group_id))
            self._refresh_knowledge_management()
            if failures:
                messagebox.showwarning(
                    "同步完成但有失败页面",
                    "部分官网页面暂时无法访问，已保留失败原因；可稍后重试。",
                    parent=self,
                )

        def failed(exc: Exception) -> None:
            if button is not None:
                button.configure(state="normal")
            self.knowledge_management_status_var.set(f"官方资料同步失败：{exc}")
            messagebox.showerror("同步官方游戏资料", str(exc), parent=self)

        self._submit_background(worker, completed, failed)

    def _v085_sync_now(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("请先选择五开组合")
        report = self.live_sync_service.sync(int(self.current_group_id), trigger_type="USER_MANUAL")
        self.v085_sync_status_var.set(
            f"同步{report.status}：扫描{report.scanned_files}，变化{report.changed_files}，新快照{report.snapshots_created}，冲突{report.conflicts_found}"
        )
        if report.status != "COMPLETED":
            raise ValidationError("同步失败：" + "；".join(report.errors))
        self._refresh_groups()
        self._refresh_v085_data()

    def _set_full_refresh_buttons(self, *, state: str, text: str) -> None:
        for attribute in ("home_full_refresh_button",):
            button = getattr(self, attribute, None)
            if button is not None and button.winfo_exists():
                button.configure(state=state, text=text)

    def _start_full_analysis_refresh(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("请先选择五开组合")
        if self._live_sync_inflight:
            self.status_var.set("已有资料同步正在进行，请稍候。")
            return
        group_id = int(self.current_group_id)
        self._live_sync_inflight = True
        self._set_full_refresh_buttons(state="disabled", text="正在生成差异预览…")
        self.home_ai_read_state_var.set("AI读取状态：正在检查全部来源")

        def completed(preview: dict[str, Any]) -> None:
            self._live_sync_inflight = False
            self._set_full_refresh_buttons(state="normal", text="全量分析更新")
            self._show_full_refresh_preview(group_id, preview)

        def failed(exc: Exception) -> None:
            self._live_sync_inflight = False
            self._set_full_refresh_buttons(state="normal", text="全量分析更新")
            self.home_ai_read_state_var.set("AI读取状态：全量预览失败")
            messagebox.showerror("全量分析更新", f"生成差异预览失败：\n{exc}", parent=self)

        self._submit_background(
            lambda: self.live_sync_service.preview_full_refresh(group_id), completed, failed
        )

    def _show_full_refresh_preview(self, group_id: int, preview: dict[str, Any]) -> None:
        window = tk.Toplevel(self)
        window.title("全量分析更新 · 差异确认")
        window.geometry("940x680")
        window.transient(self)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="正式写入前差异预览",
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text=preview.get("safety") or "只读预览",
            foreground="#1f6d42",
        ).pack(anchor="w", pady=(2, 8))
        summary = (
            f"绑定路径：{preview.get('root_path')}\n"
            f"扫描文件：{preview.get('scanned_files', 0)}｜"
            f"新增：{preview.get('added_count', 0)}｜"
            f"修改：{preview.get('modified_count', 0)}｜"
            f"删除/来源缺失：{preview.get('removed_count', 0)}｜"
            f"冲突：{len(preview.get('conflicts') or [])}\n"
            f"价格新增：{preview.get('new_price_count', 0)}｜"
            f"资产解析：{preview.get('parsed_asset_count', 0)}｜"
            f"新资产：{preview.get('new_asset_count', 0)}"
        )
        ttk.Label(frame, text=summary, justify="left").pack(anchor="w", pady=(0, 8))
        text_widget = StructuredTextTable(frame, height=18)
        text_widget.pack(fill="both", expand=True)
        lines: list[str] = []
        for item in preview.get("account_changes") or []:
            lines.extend(
                (
                    f"账号：{item.get('character_name') or item.get('account_id')}｜{item.get('source')}",
                    "  新增：" + ("、".join(item.get("added") or []) or "无"),
                    "  修改：" + ("、".join(item.get("modified") or []) or "无"),
                    "  删除：" + ("、".join(item.get("removed") or []) or "无"),
                    "",
                )
            )
        if preview.get("major_changes"):
            lines.extend(("【重大变化，必须确认】", "、".join(preview["major_changes"]), ""))
        if preview.get("removed_source_paths"):
            lines.extend(("【来源文件缺失（不会删除正式数据）】", *preview["removed_source_paths"], ""))
        if preview.get("conflicts"):
            lines.append("【待确认冲突】")
            lines.extend(
                f"{item.get('source')}｜{item.get('location')}｜{item.get('reason')}"
                for item in preview["conflicts"]
            )
            lines.append("")
        if preview.get("parse_errors"):
            lines.extend(("【解析错误】", *preview["parse_errors"], ""))
        if not lines:
            lines.append("全部资料与当前状态一致。确认后仍会建立新的同步批次、刷新三级缓存和首页分析。")
        text_widget.set_text("\n".join(lines))
        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(9, 0))
        ttk.Button(actions, text="取消", command=window.destroy).pack(side="right")
        confirm = ttk.Button(
            actions,
            text="确认全量更新",
            command=lambda: (window.destroy(), self._execute_full_analysis_refresh(group_id)),
        )
        confirm.pack(side="right", padx=(0, 8))
        if preview.get("parse_errors"):
            confirm.configure(state="disabled")
            ttk.Label(
                actions,
                text="存在解析错误，已禁止写入；请先检查错误文件。",
                foreground="#b42318",
            ).pack(side="left")

    def _execute_full_analysis_refresh(self, group_id: int) -> None:
        if self._live_sync_inflight:
            return
        self._live_sync_inflight = True
        self._set_full_refresh_buttons(state="disabled", text="全量更新中…")
        self.home_ai_read_state_var.set("AI读取状态：正在重新解析并刷新缓存")

        def worker() -> dict[str, Any]:
            report = self.live_sync_service.sync(
                int(group_id), trigger_type="FULL_ANALYSIS_REFRESH", force_reparse=True
            )
            if report.status != "COMPLETED":
                raise RuntimeError("；".join(report.errors) or "全量同步未完成")
            cache_result = self.advisor_chat_service.invalidate_analysis_caches(int(group_id))
            diagnostic = self.account_diagnostic_service.diagnose_group(int(group_id))
            return {"report": report, "cache": cache_result, "diagnostic": diagnostic}

        def completed(result: dict[str, Any]) -> None:
            self._live_sync_inflight = False
            self._set_full_refresh_buttons(state="normal", text="全量分析更新")
            report = result["report"]
            self._invalidate_analysis_caches(int(group_id))
            self._refresh_groups()
            self._refresh_v085_data()
            self._refresh_home(force=True)
            self.home_data_update_var.set(f"最近数据更新时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            self.home_ai_read_state_var.set(
                f"AI读取状态：缓存已刷新，当前快照{len(report.snapshot_ids)}项变化"
            )
            self.status_var.set(
                f"全量分析更新完成：批次#{report.sync_run_id}，新快照{report.snapshots_created}，"
                f"价格{report.price_records_created}，冲突{report.conflicts_found}"
            )
            messagebox.showinfo(
                "全量分析更新完成",
                f"同步批次：#{report.sync_run_id}\n"
                f"扫描文件：{report.scanned_files}\n"
                f"新快照：{report.snapshots_created}\n"
                f"价格新增：{report.price_records_created}\n"
                f"资产更新：{report.team_assets_updated}\n"
                f"三级缓存：已清理并重建\n\n"
                "旧快照、asset_id、来源血缘和历史记录均已保留。",
                parent=self,
            )

        def failed(exc: Exception) -> None:
            self._live_sync_inflight = False
            self._set_full_refresh_buttons(state="normal", text="全量分析更新")
            self.home_ai_read_state_var.set("AI读取状态：全量更新失败，未刷新分析")
            messagebox.showerror("全量分析更新失败", str(exc), parent=self)

        self._submit_background(worker, completed, failed)

    def _poll_live_sync(self) -> None:
        if self._live_sync_inflight or self._ai_chat_busy:
            if self.winfo_exists():
                self.after(30000, self._poll_live_sync)
            return
        group_id = self.current_group_id
        if group_id is None:
            if self.winfo_exists():
                self.after(30000, self._poll_live_sync)
            return
        self._live_sync_inflight = True

        def completed(report) -> None:
            self._live_sync_inflight = False
            if report is None:
                if self.winfo_exists():
                    self.after(30000, self._poll_live_sync)
                return
            if report.changed_files or report.errors:
                self.v085_sync_status_var.set(
                    f"后台同步{report.status}：变化{report.changed_files}，"
                    f"新快照{report.snapshots_created}，冲突{report.conflicts_found}"
                )
                self._invalidate_analysis_caches(int(group_id))
                self._refresh_v085_data()
                if self.current_group_id == int(group_id):
                    self._refresh_home(force=True)
            if self.winfo_exists():
                self.after(30000, self._poll_live_sync)

        def failed(exc: Exception) -> None:
            self._live_sync_inflight = False
            if hasattr(self, "v085_sync_status_var"):
                self.v085_sync_status_var.set(f"后台同步异常：{exc}")
            if self.winfo_exists():
                self.after(30000, self._poll_live_sync)

        def worker():
            # A background heartbeat must not create a sync-run row when the
            # bound files have not changed.  This keeps the runtime history
            # meaningful and avoids repeatedly opening every parser/database.
            changes = self.live_sync_service.detect_changes()
            if not changes.get("needs_sync"):
                return None
            return self.live_sync_service.sync(
                int(group_id), trigger_type="BACKGROUND_POLL"
            )

        self._submit_background(
            worker,
            completed,
            failed,
        )

    def _v085_read_url(self) -> None:
        selected = self.v085_target_var.get()
        if selected == "公式候选库":
            page = dict(self.web_learning_service.fetcher(self.v085_url_var.get()))
            result = self.advisor_chat_service.formula_repository.add_user_webpage_candidates(
                url=str(page.get("final_url") or self.v085_url_var.get()),
                title=str(page.get("title") or "网页公式资料"),
                content_text=str(page.get("content_text") or ""),
            )
            self.status_var.set(
                f"网页已读取，{result['candidate_count']}条公式已自动审核；"
                "只有来源、表达式和变量都通过的内容可参与计算"
            )
        else:
            target = {"攻略库": "GUIDE", "游戏规则库": "GAME_RULE", "公共知识库": "PUBLIC"}[selected]
            result = self.web_learning_service.read_url(self.v085_url_var.get(), target_library=target)
            self.status_var.set(f"网页已读取，生成待审核知识 #{result['knowledge_candidate_id']}")
        self._refresh_v085_data()

    def _start_public_formula_search(self) -> None:
        question = self.v085_url_var.get().strip()
        if not question or question.lower().startswith(("http://", "https://")):
            raise ValidationError("请在输入框填写需要查找的公式主题，例如：武器总伤计算")
        self.status_var.set("正在公开搜索公式资料；结果将执行来源、表达式和试算自动审核……")

        def worker() -> dict[str, Any]:
            return self.advisor_chat_service.formula_repository.discover_candidates(
                question,
                public_search=self.public_formula_search.search,
            )

        def completed(result: dict[str, Any]) -> None:
            count = len(result.get("candidate_ids") or [])
            self.status_var.set(
                f"公式资料检查完成：{count}条已自动审核；"
                "CONFIRMED可计算，REJECTED/CONFLICTED仅保留追溯"
            )
            self._refresh_v085_data()

        def failed(exc: Exception) -> None:
            self.status_var.set(f"公开搜索失败：{exc}；没有生成或确认任何公式")
            messagebox.showerror("公开搜索公式候选", str(exc), parent=self)

        self._submit_background(worker, completed, failed)

    def _selected_v085_id(self, tree: ttk.Treeview) -> int:
        selected = tree.selection()
        if not selected:
            raise ValidationError("请先选择一条记录")
        return int(tree.item(selected[0], "values")[0])

    def _v085_review(self, approve: bool) -> None:
        candidate_id = self._selected_v085_id(self.v085_candidate_tree)
        result = self.web_learning_service.review(candidate_id, approve=approve, note="用户在知识审核页面确认")
        self.status_var.set(f"知识候选 #{candidate_id} 已更新为 {result['status']}")
        self._refresh_v085_data()

    def _v085_recommend_asset(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("请先选择五开组合")
        asset_id = self._selected_v085_id(self.v085_asset_tree)
        result = self.asset_flow_service.recommend_asset(asset_id, int(self.current_group_id))
        account = result.get("recommended_account")
        target = (f"{account['slot_no']}号 {account['character_name']}" if account else "暂无可确认分配账号")
        messagebox.showinfo("团队资产建议", f"推荐：{target}\n\n{result['reason']}\n\n其他方案：{result['other_option']}", parent=self)
        self._refresh_v085_data()

    def _v085_asset_transition(self, status: str) -> None:
        asset_id = self._selected_v085_id(self.v085_asset_tree)
        label = "待出售" if status == "SELL" else "已出售"
        if not messagebox.askyesno("确认资产状态", f"确定把资产 #{asset_id} 标记为“{label}”吗？", parent=self):
            return
        self.runtime_repository.transition_asset(
            asset_id, status=status, source="用户在团队资产页面确认"
        )
        self.status_var.set(f"团队资产 #{asset_id} 已标记为{label}")
        self._refresh_v085_data()

    def _refresh_v085_data(self) -> None:
        if not hasattr(self, "v085_candidate_tree"):
            return
        for item in self.v085_candidate_tree.get_children():
            self.v085_candidate_tree.delete(item)
        for row in self.runtime_repository.list_knowledge_candidates(limit=200):
            source_url = (row.get("sources") or [{}])[0].get("source_url", "")
            self.v085_candidate_tree.insert("", "end", values=(row["knowledge_candidate_id"], row["target_library"], row["status"], row["title"], source_url))
        for item in self.v085_asset_tree.get_children():
            self.v085_asset_tree.delete(item)
        if self.current_group_id is not None:
            for row in self.runtime_repository.list_team_assets(group_id=int(self.current_group_id), limit=300):
                self.v085_asset_tree.insert("", "end", values=(row["team_asset_id"], row["asset_type"], row["item_name"], row["status"]))

    def _build_data_hub(self) -> None:
        self._hub_heading(
            self.data_hub_tab,
            "资料",
            "账号资料、攻略和历史AI方案都从这里进入。首次使用请从“导入账号资料”开始。",
        )
        first_import = ttk.LabelFrame(
            self.data_hub_tab, text="首次账号导入", padding=14
        )
        first_import.pack(fill="x")
        ttk.Label(
            first_import,
            text="导入资料  →  自动识别账号  →  逐个确认  →  创建账号档案",
            font=("Microsoft YaHei UI", 12, "bold"),
            foreground="#2e74b5",
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            first_import,
            text="导入账号资料",
            command=self._open_first_account_import,
        ).pack(side="right")

        actions = ttk.LabelFrame(self.data_hub_tab, text="资料功能", padding=12)
        actions.pack(fill="both", expand=True, pady=(12, 0))
        cards = (
            (
                "攻略检索",
                "按标题、正文、标签和分类查找攻略，并保留document_id来源。",
                self.knowledge_tab,
                None,
            ),
            (
                "账号资料导入",
                "批量导入多个文档，查看五账号拆分结果并确认快照。",
                self.personal_tab,
                lambda: self.personal_inner_notebook.select(1),
            ),
            (
                "个人资料与历史AI方案",
                "查看账号资料、用户笔记和仅供参考的历史AI方案。",
                self.personal_tab,
                lambda: self.personal_inner_notebook.select(2),
            ),
        )
        cards = (*cards, (
            "实时知识与网页学习",
            "检查威海卫资料变化、管理团队资产，并审核网页生成的知识候选。",
            self.v085_knowledge_tab,
            self._refresh_v085_data,
        ))
        for index, (title, description, target, callback) in enumerate(cards):
            card = ttk.LabelFrame(actions, text=title, padding=14)
            row, column = divmod(index, 2)
            card.grid(row=row, column=column, sticky="nsew", padx=(0, 10 if column == 0 else 0), pady=(0, 10 if row == 0 else 0))
            ttk.Label(card, text=description, wraplength=240, justify="left").pack(
                fill="x", anchor="w"
            )
            ttk.Button(
                card,
                text="打开",
                command=lambda frame=target, after=callback: self._navigate_to_page(frame, after),
            ).pack(anchor="w", pady=(12, 0))
            actions.columnconfigure(column, weight=1, uniform="data_hub")
            actions.rowconfigure(row, weight=1)

    def _open_first_account_import(self) -> None:
        self.batch_import_mode_var.set("首次账号导入")
        self.personal_inner_notebook.select(1)
        self._navigate_to_page(self.personal_tab)

    def _build_ai_hub(self) -> None:
        self._hub_heading(
            self.ai_hub_tab,
            "AI助手",
            "像聊天一样说明你的目标。助手会先读取账号、个人资料、攻略和价格，再生成可追溯的三套方案。",
        )
        chat = ttk.LabelFrame(self.ai_hub_tab, text="你现在想解决什么？", padding=12)
        chat.pack(fill="x")
        self.ai_hub_input = tk.Text(
            chat, height=5, wrap="word", font=("Microsoft YaHei UI", 11)
        )
        self.ai_hub_input.pack(fill="x")
        self.ai_hub_input.insert("1.0", "最低成本补齐五开短板并提升账号保值能力")
        ttk.Button(
            chat,
            text="带着这个目标进入AI分析",
            command=self._open_ai_chat_goal,
        ).pack(anchor="e", pady=(8, 0))
        ttk.Label(
            chat,
            text="AI不会自动修改账号或保存投资；所有正式方案必须通过来源和数字依据校验。",
            foreground="#9a6700",
        ).pack(anchor="w", pady=(6, 0))

        actions = ttk.LabelFrame(self.ai_hub_tab, text="AI工具", padding=12)
        actions.pack(fill="both", expand=True, pady=(12, 0))
        cards = (
            ("正式分析", self.third_stage_ui.ai_tab),
            ("活动推荐", self.third_stage_ui.activity_tab),
            ("模型选择", self.third_stage_ui.model_tab),
            ("分析历史", self.third_stage_ui.history_tab),
        )
        for index, (title, target) in enumerate(cards):
            ttk.Button(
                actions,
                text=title,
                command=lambda frame=target: self._navigate_to_page(frame),
            ).grid(row=0, column=index, sticky="ew", padx=(0, 8 if index < 3 else 0), pady=4)
            actions.columnconfigure(index, weight=1, uniform="ai_hub")

    def _open_ai_chat_goal(self) -> None:
        self._open_ai_chat_window()

    def _open_ai_chat_window(self) -> None:
        """Show the existing verified chat controller as an independent window.

        The chat frame is promoted to a native Tk toplevel with ``wm manage``.
        This keeps one set of widgets, one conversation history and one fact
        confirmation controller; no second chat database or update system is
        created.
        """
        if not hasattr(self, "home_chat_frame"):
            return
        frame = self.home_chat_frame
        try:
            if not self._ai_chat_window_managed:
                try:
                    frame.pack_forget()
                except tk.TclError:
                    pass
                self.tk.call("wm", "manage", str(frame))
                self.tk.call("wm", "title", str(frame), "梦幻账号成长投资顾问 · AI聊天")
                self.tk.call("wm", "geometry", str(frame), "1100x800")
                self.tk.call("wm", "minsize", str(frame), 900, 680)
                self.tk.call("wm", "protocol", str(frame), "WM_DELETE_WINDOW", self.register(self._hide_ai_chat_window))
                self._ai_chat_window_managed = True
            else:
                self.tk.call("wm", "deiconify", str(frame))
            self.tk.call("raise", str(frame))
            self.tk.call("focus", "-force", str(frame))
            self._ai_chat_window_opened_at = time.monotonic()
            self._load_ai_chat_history()
            pending = str(self._pending_ai_quick_question or "").strip()
            if pending:
                self.ai_chat_input.delete("1.0", "end")
                self.ai_chat_input.insert("1.0", pending)
                self._pending_ai_quick_question = ""
            self.ai_chat_input.focus_set()
            self.status_var.set("AI聊天窗口已打开；主窗口仍可查看账号、网址和设置。")
        except tk.TclError as exc:
            self.status_var.set(f"AI聊天窗口打开失败：{exc}")

    def _hide_ai_chat_window(self) -> None:
        if self._ai_chat_window_managed:
            try:
                self.tk.call("wm", "withdraw", str(self.home_chat_frame))
            except tk.TclError:
                self._ai_chat_window_managed = False

    def _copy_to_clipboard(self, text: str, success_text: str) -> bool:
        try:
            value = str(text)
            if os.name == "nt":
                # Tk's clipboard path can corrupt long mixed Chinese/Markdown
                # payloads after roughly one UTF-8 buffer.  Write the native
                # CF_UNICODETEXT format so 5,000+ characters, code blocks and
                # line breaks are copied byte-for-byte.
                import ctypes

                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                kernel32.GlobalAlloc.argtypes = (ctypes.c_uint, ctypes.c_size_t)
                kernel32.GlobalAlloc.restype = ctypes.c_void_p
                kernel32.GlobalLock.argtypes = (ctypes.c_void_p,)
                kernel32.GlobalLock.restype = ctypes.c_void_p
                kernel32.GlobalUnlock.argtypes = (ctypes.c_void_p,)
                kernel32.GlobalFree.argtypes = (ctypes.c_void_p,)
                user32.OpenClipboard.argtypes = (ctypes.c_void_p,)
                user32.OpenClipboard.restype = ctypes.c_bool
                user32.SetClipboardData.argtypes = (ctypes.c_uint, ctypes.c_void_p)
                user32.SetClipboardData.restype = ctypes.c_void_p
                encoded = (value + "\0").encode("utf-16-le")
                handle = kernel32.GlobalAlloc(0x0002, len(encoded))
                if not handle:
                    raise OSError("无法分配剪贴板内存")
                pointer = kernel32.GlobalLock(handle)
                if not pointer:
                    kernel32.GlobalFree(handle)
                    raise OSError("无法锁定剪贴板内存")
                ctypes.memmove(pointer, encoded, len(encoded))
                kernel32.GlobalUnlock(handle)
                opened = False
                for _attempt in range(20):
                    if user32.OpenClipboard(None):
                        opened = True
                        break
                    time.sleep(0.01)
                if not opened:
                    kernel32.GlobalFree(handle)
                    raise OSError("剪贴板正在被其他程序占用")
                try:
                    user32.EmptyClipboard()
                    if not user32.SetClipboardData(13, handle):  # CF_UNICODETEXT
                        kernel32.GlobalFree(handle)
                        raise OSError("无法写入系统剪贴板")
                    handle = None  # ownership transferred to Windows
                finally:
                    user32.CloseClipboard()
            else:
                self.clipboard_clear()
                self.clipboard_append(value)
                self.update_idletasks()
        except (tk.TclError, OSError):
            self.ai_copy_status_var.set("复制失败，请重试")
            return False
        self.ai_copy_status_var.set(success_text)
        self.after(2000, lambda: self.ai_copy_status_var.set(""))
        return True

    def _current_ai_response(self, *, plain_text: bool = False) -> str:
        text = str(self._last_ai_response_text or "")
        if not plain_text:
            return text
        # Preserve paragraph and list boundaries while removing only Markdown
        # presentation markers.  Never read from the visible scroll viewport.
        result = re.sub(r"```(?:[A-Za-z0-9_+.-]+)?\n?", "", text)
        result = result.replace("```", "")
        result = re.sub(r"(?m)^#{1,6}\s+", "", result)
        result = re.sub(r"\*\*(.*?)\*\*", r"\1", result)
        result = re.sub(r"(?m)^\s*[-*+]\s+", "• ", result)
        return result

    def _copy_ai_response_markdown(self) -> None:
        text = self._current_ai_response()
        self._copy_to_clipboard(text, "已复制当前完整AI回答（Markdown）") if text else self.ai_copy_status_var.set("当前没有可复制的AI回答")

    def _copy_ai_response_plain(self) -> None:
        text = self._current_ai_response(plain_text=True)
        self._copy_to_clipboard(text, "已复制当前完整AI回答（纯文本）") if text else self.ai_copy_status_var.set("当前没有可复制的AI回答")

    def _copy_ai_selected(self, _event=None) -> str:
        table = getattr(self, "ai_chat_answer_table", None)
        if table is not None and table.tree.selection():
            values = table.tree.item(table.tree.selection()[0], "values")
            selected = "｜".join(str(value) for value in values if str(value).strip())
            self._copy_to_clipboard(selected, "已复制选中的表格内容")
            return "break"
        try:
            selected = self.ai_chat_transcript.get("sel.first", "sel.last")
        except tk.TclError:
            self.ai_copy_status_var.set("请先选中需要复制的内容")
            return "break"
        self._copy_to_clipboard(selected, "已复制选中内容")
        return "break"

    def _copy_ai_complete_response_shortcut(self, _event=None) -> str:
        self._copy_ai_response_markdown()
        return "break"

    def _set_ai_quick_question(self, question: str) -> None:
        if not hasattr(self, "ai_chat_input"):
            self._pending_ai_quick_question = question
            return
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_input.insert("1.0", question)
        self.ai_chat_input.focus_set()

    def _refresh_ai_chat_question_list(self) -> None:
        question_list = getattr(self, "ai_chat_question_list", None)
        if question_list is None:
            return
        entries = list(getattr(self, "_ai_chat_display_entries", []))
        indexes = [
            index for index, entry in enumerate(entries)
            if str(entry.get("role") or "") == "user"
        ]
        selected_entry = getattr(self, "_ai_chat_selected_question_entry", None)
        if selected_entry not in indexes:
            selected_entry = indexes[-1] if indexes else None
            self._ai_chat_selected_question_entry = selected_entry
        self._ai_chat_question_list_refreshing = True
        try:
            question_list.delete(0, "end")
            self._ai_chat_question_entry_indexes = indexes
            for number, entry_index in enumerate(indexes, start=1):
                content = user_friendly_text(entries[entry_index].get("content") or "")
                compact = re.sub(r"\s+", " ", content).strip() or "（空问题）"
                if len(compact) > 28:
                    compact = compact[:27] + "……"
                question_list.insert("end", f"问题{number}｜{compact}")
            if selected_entry in indexes:
                list_index = indexes.index(selected_entry)
                question_list.selection_set(list_index)
                question_list.activate(list_index)
                question_list.see(list_index)
                content = user_friendly_text(entries[selected_entry].get("content") or "")
                self.ai_chat_question_preview_var.set(content or "（空问题）")
            elif hasattr(self, "ai_chat_question_preview_var"):
                self.ai_chat_question_preview_var.set("还没有问题；发送后会在这里建立定位标记。")
        finally:
            self._ai_chat_question_list_refreshing = False

    def _on_ai_chat_question_select(self, _event=None) -> None:
        if getattr(self, "_ai_chat_question_list_refreshing", False):
            return
        selection = self.ai_chat_question_list.curselection()
        if not selection:
            return
        list_index = int(selection[0])
        indexes = getattr(self, "_ai_chat_question_entry_indexes", [])
        if not (0 <= list_index < len(indexes)):
            return
        selected_entry = indexes[list_index]
        entries = getattr(self, "_ai_chat_display_entries", [])
        if 0 <= selected_entry < len(entries):
            content = user_friendly_text(entries[selected_entry].get("content") or "")
            self.ai_chat_question_preview_var.set(content or "（空问题）")
        if selected_entry == getattr(self, "_ai_chat_selected_question_entry", None):
            return
        self._ai_chat_selected_question_entry = selected_entry
        self._sync_ai_chat_display()

    def _on_ai_chat_question_hover(self, event: tk.Event[Any]) -> None:
        indexes = getattr(self, "_ai_chat_question_entry_indexes", [])
        if not indexes:
            return
        list_index = int(self.ai_chat_question_list.nearest(event.y))
        if not (0 <= list_index < len(indexes)):
            return
        entry_index = indexes[list_index]
        entries = getattr(self, "_ai_chat_display_entries", [])
        if 0 <= entry_index < len(entries):
            content = user_friendly_text(entries[entry_index].get("content") or "")
            self.ai_chat_question_preview_var.set(content or "（空问题）")

    def _append_ai_chat(self, role: str, content: str) -> None:
        self.ai_chat_transcript.configure(state="normal")
        labels = {"user": "你", "assistant": "AI顾问", "status": "AI状态"}
        label = labels.get(role, "AI顾问")
        tag = role if role in {"user", "assistant", "status"} else "assistant"
        if self.ai_chat_transcript.get("1.0", "end-1c").strip():
            self.ai_chat_transcript.insert("end", "\n\n")
        self.ai_chat_transcript.insert("end", f"{label}：{content}", tag)
        self.ai_chat_transcript.see("end")
        self.ai_chat_transcript.configure(state="disabled")
        entries = getattr(self, "_ai_chat_display_entries", None)
        if entries is not None:
            entries.append({"role": role, "content": str(content)})
            del entries[:-24]
            if role == "user":
                self._ai_chat_selected_question_entry = len(entries) - 1
            self._sync_ai_chat_display()
        self.update_idletasks()

    def _sync_ai_chat_display(self) -> None:
        table = getattr(self, "ai_chat_answer_table", None)
        if table is None:
            return
        self._refresh_ai_chat_question_list()
        all_entries = list(getattr(self, "_ai_chat_display_entries", []))[-24:]
        selected_entry = getattr(self, "_ai_chat_selected_question_entry", None)
        visible_entries = all_entries
        selected_is_latest = True
        if isinstance(selected_entry, int) and 0 <= selected_entry < len(all_entries):
            stop = len(all_entries)
            for index in range(selected_entry + 1, len(all_entries)):
                if str(all_entries[index].get("role") or "") == "user":
                    stop = index
                    selected_is_latest = False
                    break
            visible_entries = all_entries[selected_entry:stop]
        rows: list[tuple[str, str, str]] = []
        for entry in visible_entries:
            role = str(entry.get("role") or "assistant")
            content = user_friendly_text(entry.get("content") or "")
            if role == "user":
                rows.append(("你提出的问题", "问题", content))
                continue
            if role == "status":
                rows.append(("处理状态", "提示", content))
                continue
            for section, item, detail in structured_text_rows(content):
                combined = f"{item} {detail}"
                visible_section = section
                visible_item = item
                if section in {"推荐方案", "优先方案", "提升优先级", "优先提升方案"}:
                    if any(token in combined for token in ("资料", "缺少", "未记录", "补齐", "补充")):
                        visible_section = "资料补充"
                    else:
                        visible_section = "提升建议"
                    visible_item = re.sub(r"^方案\s*", "第", item)
                rows.append((f"AI回答·{visible_section}", visible_item, detail))
        if getattr(self, "_ai_chat_streaming", False) and selected_is_latest:
            rows.append(("AI回答", "正在分析", "正在读取资料并整理成表格，请稍候……"))
        table.set_rows(rows or [("AI回答", "使用提示", "请直接输入账号、装备、价格或培养问题。")])
        children = table.tree.get_children()
        if children:
            table.tree.see(children[-1])

    def _set_ai_chat_progress(self, request_no: int, message: str) -> None:
        if self._ai_chat_busy and request_no == self._ai_chat_request_no:
            self.ai_chat_status_var.set(message)

    def _queue_ai_chat_progress(self, request_no: int, message: str) -> None:
        self._background_results.put(
            (
                lambda value: self._set_ai_chat_progress(request_no, str(value)),
                None,
                message,
                None,
            )
        )

    def _begin_ai_chat_stream(self, request_no: int) -> None:
        if request_no != self._ai_chat_request_no or not self._ai_chat_busy:
            return
        mark = f"ai_stream_{request_no}"
        self.ai_chat_transcript.configure(state="normal")
        if self.ai_chat_transcript.get("1.0", "end-1c").strip():
            self.ai_chat_transcript.insert("end", "\n\n")
        self.ai_chat_transcript.mark_set(mark, "end-1c")
        self.ai_chat_transcript.mark_gravity(mark, "left")
        self.ai_chat_transcript.insert("end", "AI顾问（生成中）：", "assistant")
        self.ai_chat_transcript.configure(state="disabled")
        self._ai_chat_streaming = True
        self._sync_ai_chat_display()

    def _append_ai_chat_stream_delta(self, request_no: int, delta: str) -> None:
        mark = f"ai_stream_{request_no}"
        if request_no != self._ai_chat_request_no or not self._ai_chat_busy:
            return
        if mark not in self.ai_chat_transcript.mark_names():
            self._begin_ai_chat_stream(request_no)
        self.ai_chat_transcript.configure(state="normal")
        self.ai_chat_transcript.insert("end", str(delta), "assistant")
        self.ai_chat_transcript.see("end")
        self.ai_chat_transcript.configure(state="disabled")

    def _queue_ai_chat_stream_delta(self, request_no: int, delta: str) -> None:
        self._background_results.put(
            (
                lambda value: self._append_ai_chat_stream_delta(request_no, str(value)),
                None,
                delta,
                None,
            )
        )

    def _end_ai_chat_stream(self, request_no: int) -> None:
        mark = f"ai_stream_{request_no}"
        self._ai_chat_streaming = False
        if not hasattr(self, "ai_chat_transcript") or mark not in self.ai_chat_transcript.mark_names():
            self._sync_ai_chat_display()
            return
        self.ai_chat_transcript.configure(state="normal")
        self.ai_chat_transcript.delete(mark, "end-1c")
        self.ai_chat_transcript.mark_unset(mark)
        self.ai_chat_transcript.configure(state="disabled")
        self._sync_ai_chat_display()

    def _load_ai_chat_history(self) -> None:
        if not hasattr(self, "ai_chat_transcript") or self.current_group_id is None:
            return
        group_id = int(self.current_group_id)
        if getattr(self, "_ai_chat_group_id", None) == group_id and self._ai_conversation_id:
            return
        self._ai_chat_group_id = group_id
        self._ai_conversation_id = self.advisor_chat_service.memory_manager.latest_or_create_conversation(group_id)
        rows = self.advisor_chat_service.memory_manager.load_messages(self._ai_conversation_id, limit=40)
        self.ai_chat_history = [
            {"role": str(row["role"]), "content": str(row["content"])}
            for row in rows if row.get("role") in {"user", "assistant"}
        ]
        self._ai_chat_display_entries = [dict(item) for item in self.ai_chat_history[-24:]]
        self._ai_chat_selected_question_entry = None
        self.ai_chat_transcript.configure(state="normal")
        self.ai_chat_transcript.delete("1.0", "end")
        if not self.ai_chat_history:
            self.ai_chat_transcript.insert(
                "end", "AI顾问：请直接输入账号、装备、价格或培养问题。资料不完整时会列出已有信息。\n",
                "assistant",
            )
        else:
            for item in self.ai_chat_history:
                label = "你" if item["role"] == "user" else "AI顾问"
                self.ai_chat_transcript.insert("end", f"{label}：{item['content']}\n\n", item["role"])
        self.ai_chat_transcript.configure(state="disabled")
        self.ai_chat_transcript.see("end")
        self._sync_ai_chat_display()

    def _update_ai_attachment_display(self) -> None:
        if not hasattr(self, "ai_attachment_var"):
            return
        if not self._ai_chat_attachments:
            self.ai_attachment_var.set("未添加附件；文档和图片默认只用于当前分析。")
            self.ai_attachment_confirm_button.configure(state="disabled")
            self.ai_attachment_save_button.configure(state="disabled")
            self._render_ai_attachment_previews()
            return
        images = [item for item in self._ai_chat_attachments if item.get("attachment_kind") == "IMAGE"]
        pending = [item for item in images if not item.get("confirmed")]
        names = "、".join(str(item.get("file_name") or "附件") for item in self._ai_chat_attachments[:4])
        suffix = "……" if len(self._ai_chat_attachments) > 4 else ""
        self.ai_attachment_var.set(
            f"已临时读取{len(self._ai_chat_attachments)}个文件：{names}{suffix}；"
            f"图片待确认{len(pending)}张。"
        )
        self.ai_attachment_confirm_button.configure(state="normal" if pending else "disabled")
        self.ai_attachment_save_button.configure(state="normal" if images and not pending else "disabled")
        self._render_ai_attachment_previews()

    def _render_ai_attachment_previews(self) -> None:
        """Render image thumbnails without creating a second attachment system."""

        if not hasattr(self, "ai_attachment_preview_inner"):
            return
        for child in self.ai_attachment_preview_inner.winfo_children():
            child.destroy()
        self._ai_attachment_photo_refs.clear()
        images = [
            item for item in self._ai_chat_attachments
            if str(item.get("attachment_kind") or "").upper() == "IMAGE"
        ]
        if not images:
            if hasattr(self, "ai_attachment_preview_host"):
                self.ai_attachment_preview_host.pack_forget()
            return
        self.ai_attachment_preview_host.pack(
            fill="x", pady=(0, 4), before=self.ai_chat_transcript_host
        )
        from PIL import Image, ImageTk

        for index, item in enumerate(images):
            image_id = str(item.get("image_id") or item.get("content_hash") or index)
            card = ttk.Frame(self.ai_attachment_preview_inner, padding=4, relief="solid")
            card.grid(row=0, column=index, padx=(0, 6), sticky="ns")
            path = Path(str(item.get("file_path") or ""))
            try:
                with Image.open(path) as source:
                    preview = source.convert("RGB")
                    preview.thumbnail((118, 78))
                    photo = ImageTk.PhotoImage(preview)
                self._ai_attachment_photo_refs[image_id] = photo
                ttk.Label(card, image=photo).pack()
            except Exception:
                ttk.Label(card, text="图片预览", width=14, anchor="center").pack(ipady=18)
            name = str(item.get("file_name") or "图片")
            ttk.Label(card, text=name[:24], width=20, anchor="center").pack(pady=(3, 0))
            status = str(item.get("status") or "")
            status_text = {
                "PENDING_RECOGNITION": "正在识别图片…",
                "OCR_SUCCESS": "识别完成，待确认",
                "OCR_UNCERTAIN": "识别不确定，待核对",
                "OCR_NO_TEXT": "未识别到文字",
                "OCR_FAILED": "识别失败",
            }.get(status, status or "已读取")
            ttk.Label(
                card, text=status_text, foreground="#7a5a00" if "待" in status_text or "正在" in status_text else "#5b6570"
            ).pack()
            actions = ttk.Frame(card)
            actions.pack(fill="x", pady=(2, 0))
            ttk.Button(
                actions, text="删除图片", width=8,
                command=lambda value=image_id: self._remove_ai_attachment(value),
            ).pack(side="left")
            ttk.Button(
                actions, text="重新选择", width=8, command=self._select_ai_attachments,
            ).pack(side="left", padx=(3, 0))
        self.ai_attachment_preview_inner.update_idletasks()
        self.ai_attachment_preview_canvas.configure(
            scrollregion=self.ai_attachment_preview_canvas.bbox("all")
        )

    def _remove_ai_attachment(self, image_id: str) -> None:
        retained: list[dict[str, Any]] = []
        for item in self._ai_chat_attachments:
            key = str(item.get("image_id") or item.get("content_hash") or "")
            if key == str(image_id):
                path = Path(str(item.get("file_path") or ""))
                try:
                    if path.is_file() and "mh_growth_chat_images" in str(path.parent):
                        path.unlink()
                except OSError:
                    pass
                continue
            retained.append(item)
        self._ai_chat_attachments[:] = retained
        self._update_ai_attachment_display()

    def _merge_recognized_attachment(self, recognized: dict[str, Any]) -> None:
        image_id = str(recognized.get("image_id") or "")
        for index, current in enumerate(self._ai_chat_attachments):
            if str(current.get("image_id") or "") == image_id:
                self._ai_chat_attachments[index] = recognized
                break
        self._ai_attachment_recognizing.discard(image_id)
        self._update_ai_attachment_display()
        self._show_ai_attachment_preview([recognized])
        if not self._ai_attachment_recognizing:
            self._ai_attachment_busy = False
            self.ai_chat_status_var.set("图片识别完成；请核对识别字段并点击“确认图片识别”。")

    def _recognize_captured_images(self, captured: list[dict[str, Any]]) -> None:
        for payload in captured:
            image_id = str(payload.get("image_id") or "")
            self._ai_attachment_recognizing.add(image_id)

            def completed(item: Any, *, expected=image_id) -> None:
                result = item.as_dict() if hasattr(item, "as_dict") else dict(item)
                if str(result.get("image_id") or "") != expected:
                    result["image_id"] = expected
                self._merge_recognized_attachment(result)

            def failed(exc: Exception, *, expected=image_id) -> None:
                self._ai_attachment_recognizing.discard(expected)
                for current in self._ai_chat_attachments:
                    if str(current.get("image_id") or "") == expected:
                        current["status"] = "OCR_FAILED"
                        current.setdefault("warnings", []).append(f"图片无法识别：{exc}")
                self._ai_attachment_busy = bool(self._ai_attachment_recognizing)
                self._update_ai_attachment_display()
                self.ai_chat_status_var.set(f"图片识别失败：{exc}")

            self._submit_background(
                lambda value=dict(payload): self.chat_attachment_service.recognize_attachment(value),
                completed,
                failed,
            )

    def _show_ai_attachment_preview(self, items: list[dict[str, Any]]) -> None:
        lines = []
        for item in items:
            confidence = item.get("confidence")
            confidence_text = f"{float(confidence) * 100:.1f}%" if confidence is not None else "不适用"
            structured = item.get("structured_data") or {}
            warnings = "；".join(item.get("warnings") or []) or "无"
            lines.append(
                f"{item.get('file_name')}｜{item.get('status')}｜置信度：{confidence_text}\n"
                f"识别字段：{json.dumps(structured, ensure_ascii=False)}\n提示：{warnings}"
            )
        if lines:
            self._append_ai_chat("status", "附件识别预览（图片确认后才可分析）：\n" + "\n\n".join(lines))

    def _load_ai_attachment_paths(self, paths: tuple[str, ...]) -> None:
        if not paths or self._ai_attachment_busy:
            return
        self._ai_attachment_busy = True
        self.ai_attachment_var.set(f"正在后台读取{len(paths)}个文件……")

        def completed(items: list[Any]) -> None:
            self._ai_attachment_busy = False
            payload = [item.as_dict() for item in items]
            known = {item.get("content_hash") for item in self._ai_chat_attachments}
            self._ai_chat_attachments.extend(item for item in payload if item.get("content_hash") not in known)
            self._update_ai_attachment_display()
            self._show_ai_attachment_preview(payload)

        def failed(exc: Exception) -> None:
            self._ai_attachment_busy = False
            self.ai_attachment_var.set(f"附件读取失败：{exc}")

        self._submit_background(
            lambda: self.chat_attachment_service.load_paths([Path(item) for item in paths]),
            completed,
            failed,
        )

    def _select_ai_attachments(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择聊天资料或图片（可多选）",
            filetypes=(
                ("支持的资料和图片", "*.md *.txt *.doc *.docx *.pdf *.xls *.xlsx *.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
                ("所有文件", "*.*"),
            ),
            parent=self,
        )
        self._load_ai_attachment_paths(tuple(paths))

    def _paste_ai_images(self) -> None:
        self._capture_ai_clipboard_images()

    def _capture_ai_clipboard_images(self) -> bool:
        """Capture clipboard pixels immediately; OCR always continues in workers."""

        started = time.perf_counter()
        try:
            items = self.chat_attachment_service.capture_clipboard()
        except Exception as exc:
            self.ai_attachment_var.set(f"剪贴板图片读取失败：{exc}")
            return False
        if not items:
            return False
        payload = [item.as_dict() for item in items]
        known = {str(item.get("content_hash") or "") for item in self._ai_chat_attachments}
        # Consecutive pastes are deliberately allowed, even for identical pixels.
        self._ai_chat_attachments.extend(payload)
        self._ai_attachment_busy = True
        self._update_ai_attachment_display()
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        self.ai_chat_status_var.set(f"图片已进入输入区（{elapsed_ms}毫秒）；正在识别图片……")
        self._recognize_captured_images(payload)
        return True

    def _handle_ai_paste(self, _event=None):
        # Do not use Tk clipboard_get() as an image detector.  Windows screenshot
        # tools expose CF_DIB/Bitmap rather than text; ImageGrab understands that
        # representation.  When no image is present, returning None preserves
        # Tk's native text paste behavior.
        if self._capture_ai_clipboard_images():
            return "break"
        return None

    def _confirm_ai_image_results(self) -> None:
        pending = [item for item in self._ai_chat_attachments if item.get("attachment_kind") == "IMAGE" and not item.get("confirmed")]
        if not pending:
            return
        if not messagebox.askyesno(
            "确认图片识别结果",
            "请确认预览中的装备/宝宝文字和数字已经人工核对。确认后仅用于当前AI分析，不会自动写入数据库。",
            parent=self,
        ):
            return
        for item in pending:
            item["confirmed"] = True
        self._update_ai_attachment_display()
        self._append_ai_chat("status", f"已确认{len(pending)}张图片识别结果；现在可以发送问题进行比较分析。")

    def _clear_ai_attachments(self) -> None:
        self._ai_chat_attachments.clear()
        self._ai_attachment_recognizing.clear()
        self._update_ai_attachment_display()

    def _save_ai_image_observations(self) -> None:
        images = [
            item for item in self._ai_chat_attachments
            if item.get("attachment_kind") == "IMAGE" and item.get("confirmed")
        ]
        if not images:
            return
        if not messagebox.askyesno(
            "保存市场观察",
            "只会保存已确认且识别到游戏币价格的装备/宝宝图片为B级市场观察；不会修改账号事实。是否继续？",
            parent=self,
        ):
            return
        group = self.repository.get_group(int(self.current_group_id)) if self.current_group_id else {}
        created: list[int] = []
        skipped: list[str] = []
        for item in images:
            data = dict(item.get("structured_data") or {})
            price = data.get("game_coin_wan")
            name = str(data.get("name") or Path(str(item.get("file_name") or "截图物品")).stem)
            if not price or not name:
                skipped.append(str(item.get("file_name") or "图片"))
                continue
            kind = "PET" if data.get("object_type") == "宝宝" else "EQUIPMENT"
            attributes = {key: value for key, value in data.items() if key not in {"object_type", "name", "game_coin_wan"}}
            created.append(
                self.analysis_repository.add_market_observation(
                    {
                        "item_kind": kind,
                        "item_type": data.get("object_type") or "装备",
                        "standard_name": name,
                        "attribute_spec": json.dumps(attributes, ensure_ascii=False),
                        "item_level": data.get("level"),
                        "primary_attributes": json.dumps(attributes, ensure_ascii=False),
                        "growth": data.get("growth"),
                        "skill_count": data.get("skill_count"),
                        "skill_combo": "、".join(data.get("skills") or []),
                        "price_amount": price,
                        "input_currency": "GAME_COIN_WAN",
                        "server_name": str((group or {}).get("server_name") or ""),
                        "observed_at": date.today().isoformat(),
                        "source": "聊天截图人工确认",
                        "user_note": "OCR识别后由用户确认；B级观察，不是成交价",
                        "raw_text": str(item.get("content") or ""),
                        "credibility_grade": "B",
                    }
                )
            )
        messagebox.showinfo(
            "保存结果",
            f"已保存{len(created)}条B级市场观察。" + (f"\n未保存（缺价格）：{'、'.join(skipped)}" if skipped else ""),
            parent=self,
        )

    def _hide_chat_knowledge_capture(self) -> None:
        self._pending_chat_knowledge_capture = None
        if hasattr(self, "ai_knowledge_capture_frame"):
            self.ai_knowledge_capture_frame.pack_forget()
            self.ai_knowledge_capture_text.configure(state="normal")
            self.ai_knowledge_capture_text.delete("1.0", "end")
            self.ai_knowledge_capture_text.configure(state="disabled")
        if hasattr(self, "ai_knowledge_confirm_button"):
            self.ai_knowledge_confirm_button.configure(text="保存到知识库", state="normal")
            self.ai_knowledge_open_button.configure(text="仅临时阅读", command=lambda: self._cancel_chat_knowledge_capture(temporary=True))
            self.ai_knowledge_modify_button.pack(side="right", padx=(0, 5), before=self.ai_knowledge_confirm_button)

    def _set_chat_knowledge_preview(self, text: str) -> None:
        self.ai_knowledge_capture_text.configure(state="normal")
        self.ai_knowledge_capture_text.delete("1.0", "end")
        self.ai_knowledge_capture_text.insert("1.0", text)
        self.ai_knowledge_capture_text.configure(state="disabled")

    def _cancel_chat_knowledge_capture(self, *, temporary: bool = False) -> None:
        if not self._pending_chat_knowledge_capture:
            return
        self._hide_chat_knowledge_capture()
        if temporary:
            response = "已保留为本次临时阅读，没有提交知识候选，也没有修改正式知识库。"
        else:
            response = "已取消本次知识采集，没有提交候选，也没有修改账号事实。"
        self._append_ai_chat("assistant", response)
        self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
        self.ai_chat_status_var.set(response)

    def _modify_chat_knowledge_capture(self) -> None:
        pending = self._pending_chat_knowledge_capture
        if not pending:
            return
        original = str(pending.get("question") or "")
        self._hide_chat_knowledge_capture()
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_input.insert("1.0", original)
        self.ai_chat_input.focus_set()
        self.ai_chat_status_var.set("请修改采集说明后重新发送；当前没有进入正式知识库。")

    def _open_detected_shared_link(self, *, read_and_organize: bool) -> None:
        pending = self._pending_chat_knowledge_capture
        if not pending or str(pending.get("kind") or "") != "SHARED_LINK":
            return
        shared = dict(pending.get("shared_content") or {})
        url = str(shared.get("original_url") or "")
        if not url:
            return
        self.url_resources_ui.open_url(
            url,
            trust_level=str(shared.get("trust_level") or "C"),
            category="用户分享",
            source_name=str(shared.get("platform_name") or "用户分享链接"),
            auto_capture_page=read_and_organize,
        )
        self._hide_chat_knowledge_capture()
        response = (
            "已在内置浏览器打开真实网页，并将在页面加载稳定后生成整篇采集预览。"
            "预览仍需你一次确认才会加入知识库。"
            if read_and_organize else
            "已在内置浏览器打开真实网页；当前只浏览，不采集、不保存。"
        )
        self._append_ai_chat("assistant", response)
        self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
        self.ai_chat_status_var.set("已打开分享网页；正式知识库尚未改变。")

    def _handle_chat_knowledge_capture(
        self, question: str, attachments: tuple[dict[str, Any], ...]
    ) -> bool:
        routing = classify_knowledge_capture(question, attachments)
        if routing.get("route") != "KNOWLEDGE_CAPTURE":
            return False
        self._append_ai_chat("user", question)
        self._remember_chat_message(
            "user", question, question_type="KNOWLEDGE_CAPTURE", attachments=attachments
        )
        self.ai_chat_input.delete("1.0", "end")
        mode = str(routing.get("mode") or "")
        if mode == "MISSING_CONTENT":
            response = str(routing.get("reason") or "请提供可采集内容。")
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("知识采集未开始；缺少来源内容。")
            return True
        if mode == "URL" and not attachments:
            shared = dict(routing.get("shared_content") or {})
            title = str(shared.get("title_candidate") or "网页标题等待加载后确认")
            platform_name = str(shared.get("platform_name") or "普通网页")
            url = str(shared.get("original_url") or (routing.get("urls") or [""])[0])
            self._pending_chat_knowledge_capture = {
                "kind": "SHARED_LINK", "question": question, "shared_content": shared,
            }
            self._set_chat_knowledge_preview(
                "检测到文章分享\n\n"
                f"平台：{platform_name}\n"
                f"标题候选：{title}\n"
                f"原始网址：{url}\n"
                "最终网址：打开并完成跳转后自动记录\n\n"
                "读取并整理：生成1篇主知识文档，内部按章节建立检索Chunk。\n"
                "仅打开网页：只浏览，不采集、不保存。"
            )
            self.ai_knowledge_capture_frame.pack(fill="x", pady=(4, 3), before=self.ai_chat_input_row)
            self.ai_knowledge_confirm_button.configure(text="读取并整理", state="normal")
            self.ai_knowledge_open_button.configure(
                text="仅打开网页", command=lambda: self._open_detected_shared_link(read_and_organize=False)
            )
            self.ai_knowledge_modify_button.pack_forget()
            response = f"检测到一篇{platform_name}文章《{title}》。请选择读取并整理、仅打开网页或取消。"
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("已识别分享文本；等待你选择，不会自动写入知识库。")
            return True

        self._ai_chat_busy = True
        self.ai_chat_send_button.configure(state="disabled", text="读取中…")
        self.ai_chat_status_var.set("正在合并分享资料、去除连续截图重复区域……")

        def worker() -> dict[str, Any]:
            payload = build_shared_capture_payload(question, attachments)
            return self.web_capture_service.ingest_capture(payload)

        def completed(preview: dict[str, Any]) -> None:
            self._ai_chat_busy = False
            self.ai_chat_send_button.configure(state="normal", text="发送")
            self._pending_chat_knowledge_capture = {
                "question": question,
                "capture_id": str(preview["capture_id"]),
                "preview": preview,
                "image_ids": [
                    str(item.get("image_id") or "") for item in attachments
                    if item.get("attachment_kind") == "IMAGE" and item.get("image_id")
                ],
            }
            preview_text = format_capture_preview(preview).replace(
                "URL：\n", "URL：来源链接未提供\n"
            )
            self._set_chat_knowledge_preview(preview_text)
            self.ai_knowledge_capture_frame.pack(
                fill="x", pady=(4, 3), before=self.ai_chat_input_row
            )
            response = (
                "已生成知识采集预览。你可以保存到知识库、修改、仅临时阅读或取消；"
                "未点击保存前不会进入正式AI知识上下文。"
            )
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("知识采集预览已完成，等待人工确认。")

        def failed(exc: Exception) -> None:
            self._ai_chat_busy = False
            self.ai_chat_send_button.configure(state="normal", text="发送")
            response = f"知识采集预览失败：{exc}"
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("知识采集失败；没有写入正式知识库。")

        self._submit_background(worker, completed, failed)
        return True

    def _confirm_chat_knowledge_capture(self) -> None:
        pending = self._pending_chat_knowledge_capture
        if not pending or self._ai_chat_busy:
            return
        if str(pending.get("kind") or "") == "SHARED_LINK":
            self._open_detected_shared_link(read_and_organize=True)
            return
        if not messagebox.askyesno(
            "确认保存知识",
            "确认把预览中的内容提交到现有知识体系？\n\n"
            "无冲突内容会作为已确认知识保存；重复内容只合并证据；冲突内容保留待审核。\n"
            "本操作不会修改账号事实。",
            parent=self,
        ):
            return
        self._ai_chat_busy = True
        self.ai_knowledge_confirm_button.configure(state="disabled")
        self.ai_chat_status_var.set("正在去重、检测冲突并保存知识证据……")

        def worker() -> dict[str, Any]:
            result = self.web_capture_service.submit_for_review(str(pending["capture_id"]))
            confirmed = 0
            pending_conflicts = 0
            for item in result.get("items") or []:
                if item.get("duplicate"):
                    continue
                if item.get("conflict_count"):
                    pending_conflicts += 1
                    continue
                self.web_learning_service.review(
                    int(item["knowledge_candidate_id"]),
                    approve=True,
                    note="用户在AI对话知识采集预览中明确确认保存",
                )
                confirmed += 1
            result["confirmed"] = confirmed
            result["pending_conflicts"] = pending_conflicts
            return result

        def completed(result: dict[str, Any]) -> None:
            self._ai_chat_busy = False
            self.ai_knowledge_confirm_button.configure(state="normal")
            self._hide_chat_knowledge_capture()
            self._ai_chat_attachments.clear()
            self._update_ai_attachment_display()
            if hasattr(self, "url_resources_ui"):
                self.url_resources_ui.refresh()
            if self.current_group_id is not None:
                self.advisor_chat_service.invalidate_analysis_caches(int(self.current_group_id))
            image_ids = list(pending.get("image_ids") or [])
            if image_ids:
                self.advisor_chat_service.memory_manager.update_chat_image_linkage(
                    image_ids,
                    {
                        "knowledge_candidate_ids": [
                            int(item["knowledge_candidate_id"])
                            for item in result.get("items") or []
                            if item.get("knowledge_candidate_id")
                        ],
                        "capture_id": str(pending.get("capture_id") or ""),
                    },
                )
            response = (
                f"知识采集已处理：确认保存{result.get('confirmed', 0)}条，"
                f"重复合并{result.get('duplicates', 0)}条，"
                f"冲突待审核{result.get('pending_conflicts', 0)}条。\n"
                "来源和截图证据已保留；账号事实没有被修改。"
            )
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("知识采集完成；AI知识缓存已刷新。")

        def failed(exc: Exception) -> None:
            self._ai_chat_busy = False
            self.ai_knowledge_confirm_button.configure(state="normal")
            response = f"知识保存失败：{exc}"
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_CAPTURE")
            self.ai_chat_status_var.set("知识保存失败；未修改账号事实。")

        self._submit_background(worker, completed, failed)

    def _persist_chat_image_records(
        self,
        attachments: tuple[dict[str, Any], ...] | list[dict[str, Any]],
        *,
        message_id: int,
        linkage: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not self._ai_conversation_id:
            return list(attachments)
        persisted = self.chat_attachment_service.persist_confirmed_images(
            attachments,
            storage_root=self.chat_image_storage_root,
            message_id=int(message_id),
            conversation_id=str(self._ai_conversation_id),
            linkage=linkage,
        )
        self.advisor_chat_service.memory_manager.record_chat_images(
            int(message_id), str(self._ai_conversation_id), persisted
        )
        by_id = {
            str(item.get("image_id") or ""): item for item in persisted if item.get("image_id")
        }
        for index, current in enumerate(self._ai_chat_attachments):
            replacement = by_id.get(str(current.get("image_id") or ""))
            if replacement is not None:
                self._ai_chat_attachments[index] = replacement
        return persisted

    def _remember_chat_message(
        self,
        role: str,
        content: str,
        *,
        question_type: str = "CHAT_FACT_UPDATE",
        attachments: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    ) -> int | None:
        if self.current_group_id is None:
            return None
        if not self._ai_conversation_id:
            self._ai_conversation_id = self.advisor_chat_service.memory_manager.latest_or_create_conversation(
                int(self.current_group_id)
            )
        message_id = self.advisor_chat_service.memory_manager.append_message(
            self._ai_conversation_id, role, content, question_type=question_type,
            attachments=attachments,
        )
        if role == "user" and attachments:
            self._persist_chat_image_records(attachments, message_id=message_id)
        self.ai_chat_history.append({"role": role, "content": content})
        self.ai_chat_history = self.ai_chat_history[-24:]
        return message_id

    def _hide_chat_fact_update(self) -> None:
        self._pending_chat_fact_update = None
        if hasattr(self, "ai_fact_update_frame"):
            self.ai_fact_update_frame.pack_forget()
            self.ai_fact_update_text.configure(state="normal")
            self.ai_fact_update_text.delete("1.0", "end")
            self.ai_fact_update_text.configure(state="disabled")

    def _hide_knowledge_gap_search(self) -> None:
        self._pending_knowledge_gap_search = None
        if hasattr(self, "ai_knowledge_gap_frame"):
            self.ai_knowledge_gap_frame.pack_forget()
            self.ai_knowledge_gap_text.configure(state="normal")
            self.ai_knowledge_gap_text.delete("1.0", "end")
            self.ai_knowledge_gap_text.configure(state="disabled")

    def _cancel_knowledge_gap_search(self) -> None:
        if not self._pending_knowledge_gap_search:
            return
        self._hide_knowledge_gap_search()
        response = "已取消外部搜索；没有打开网页，也没有写入候选或正式知识库。"
        self._append_ai_chat("assistant", response)
        self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_GAP_SEARCH")
        self.ai_chat_status_var.set("外部搜索已取消。")

    def _start_knowledge_gap_search(self, scope: str) -> None:
        pending = dict(self._pending_knowledge_gap_search or {})
        if not pending or self._ai_chat_busy:
            return
        scope = str(scope).upper()
        labels = {"OFFICIAL": "官方资料", "GUIDE": "攻略经验", "ALL": "全部来源"}
        self._ai_chat_busy = True
        self.ai_chat_status_var.set(f"正在搜索{labels.get(scope, scope)}；结果只生成待采集清单……")
        for button in getattr(self, "ai_knowledge_gap_buttons", []):
            button.configure(state="disabled")

        def completed(results: list[dict[str, Any]]) -> None:
            self._ai_chat_busy = False
            for button in getattr(self, "ai_knowledge_gap_buttons", []):
                button.configure(state="normal")
            pending["results"] = results
            pending["scope"] = scope
            self._pending_knowledge_gap_search = pending
            lines = [
                f"搜索范围：{labels.get(scope, scope)}",
                f"找到{len(results)}个网页候选。搜索结果尚未读取、尚未进入知识库。",
                "",
            ]
            for index, item in enumerate(results[:8], 1):
                lines.append(
                    f"{index}. [{item.get('trust_level')}] {item.get('title')}\n"
                    f"   {item.get('url')}\n"
                    f"   相关度：{item.get('relevance_score', '未记录')}｜"
                    f"筛选：{item.get('filter_reason') or '已通过来源初筛'}\n"
                    f"   {str(item.get('excerpt') or '')[:180]}"
                )
            if results:
                lines.append("\n点击“打开首条并采集”进入现有WebView2整篇采集与人工审核流程。")
            else:
                lines.append("没有找到可验证网页。请修改关键词，系统不会编造资料。")
            self.ai_knowledge_gap_text.configure(state="normal")
            self.ai_knowledge_gap_text.delete("1.0", "end")
            self.ai_knowledge_gap_text.insert("1.0", "\n".join(lines))
            self.ai_knowledge_gap_text.configure(state="disabled")
            self.ai_knowledge_gap_open_button.configure(state="normal" if results else "disabled")
            self.ai_chat_status_var.set("搜索完成；等待你选择网页，不会自动入库。")

        def failed(exc: Exception) -> None:
            self._ai_chat_busy = False
            for button in getattr(self, "ai_knowledge_gap_buttons", []):
                button.configure(state="normal")
            self.ai_chat_status_var.set(f"外部搜索失败：{exc}；本地知识库未改变。")

        self._submit_background(
            lambda: self.knowledge_gap_search_service.search(
                str(pending.get("question") or ""), scope=scope
            ),
            completed,
            failed,
        )

    def _open_knowledge_gap_result(self) -> None:
        pending = dict(self._pending_knowledge_gap_search or {})
        results = list(pending.get("results") or [])
        if not results:
            return
        row = dict(results[0])
        self.url_resources_ui.open_url(
            str(row["url"]),
            trust_level=str(row.get("trust_level") or "C"),
            category="知识缺口补全",
            source_name=str(row.get("title") or "外部搜索结果"),
            auto_capture_page=True,
        )
        self._hide_knowledge_gap_search()
        response = (
            f"已在内置浏览器打开《{row.get('title')}》。页面加载后进入现有整篇采集预览；"
            "只有你审核确认后才会进入正式知识库。"
        )
        self._append_ai_chat("assistant", response)
        self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_GAP_SEARCH")
        self.ai_chat_status_var.set("已进入现有网页采集链路；正式知识库尚未改变。")

    def _handle_knowledge_gap_search(self, question: str) -> bool:
        decision = self.knowledge_gap_search_service.assess(question)
        if decision.get("route") != "KNOWLEDGE_GAP_SEARCH":
            return False
        self._append_ai_chat("user", question)
        self._remember_chat_message("user", question, question_type="KNOWLEDGE_GAP_SEARCH")
        self.ai_chat_input.delete("1.0", "end")
        self._pending_knowledge_gap_search = {"question": question, "decision": decision}
        topics = "、".join(decision.get("missing_topics") or ["相关资料"])
        preview = (
            "检测到资料不足\n\n"
            f"缺少：{topics}\n"
            f"本地命中：{int(decision.get('local_result_count') or 0)}份\n"
            f"模式：{'学习模式' if decision.get('mode') == 'LEARNING' else '补全模式'}\n\n"
            "请选择搜索范围。搜索只返回网页候选，不会自动读取、不会自动入库。"
        )
        self.ai_knowledge_gap_text.configure(state="normal")
        self.ai_knowledge_gap_text.delete("1.0", "end")
        self.ai_knowledge_gap_text.insert("1.0", preview)
        self.ai_knowledge_gap_text.configure(state="disabled")
        self.ai_knowledge_gap_frame.pack(fill="x", pady=(4, 3), before=self.ai_chat_input_row)
        self.ai_knowledge_gap_open_button.configure(state="disabled")
        response = f"检测到本地缺少{topics}。是否开始搜索？请选择官方资料、攻略经验、全部搜索或取消。"
        self._append_ai_chat("assistant", response)
        self._remember_chat_message("assistant", response, question_type="KNOWLEDGE_GAP_SEARCH")
        self.ai_chat_status_var.set("等待搜索确认；当前未访问外部网站。")
        return True

    def _chat_fact_account_selected(self, _event=None) -> None:
        self._rebuild_chat_fact_preview()

    def _chat_fact_target_selected(self, _event=None) -> None:
        self._rebuild_chat_fact_preview()

    def _set_chat_fact_preview_text(self, text: str) -> None:
        self.ai_fact_update_text.configure(state="normal")
        self.ai_fact_update_text.delete("1.0", "end")
        self.ai_fact_update_text.insert("1.0", text)
        self.ai_fact_update_text.configure(state="disabled")

    def _rebuild_chat_fact_preview(self, *, operation_type: str | None = None) -> None:
        pending = self._pending_chat_fact_update
        if not pending:
            return
        account_id = pending["account_map"].get(self.ai_fact_account_var.get())
        if account_id is None:
            self.ai_fact_confirm_button.configure(state="disabled")
            self._set_chat_fact_preview_text(
                "检测到资料变化，但账号归属不唯一。请选择正确账号；未选择前不会写入任何数据。"
            )
            return
        operation = operation_type or pending.get("operation_type") or pending["prepared"]["parsed"]["operation_type"]
        pending["operation_type"] = operation
        if operation in {"PATCH_EQUIPMENT", "PATCH_PET"}:
            pending["prepared"]["parsed"]["update_mode"] = "PATCH"
        elif operation in {"REPLACE_EQUIPMENT", "REPLACE_PET"}:
            pending["prepared"]["parsed"]["update_mode"] = "REPLACE"
        target_key = pending.get("target_map", {}).get(self.ai_fact_target_var.get(), "")
        try:
            preview = self.realtime_update_ui.service.build_preview(
                pending["prepared"], int(account_id), operation_type=operation, target_key=target_key
            )
        except ValidationError as exc:
            parsed = pending["prepared"]["parsed"]
            targets = self.realtime_update_ui.service.list_targets(int(account_id), operation)
            pending["target_map"] = {label: key for key, label in targets}
            self.ai_fact_target_combo["values"] = tuple(pending["target_map"])
            if len(targets) == 1:
                self.ai_fact_target_var.set(targets[0][1])
                return self._rebuild_chat_fact_preview(operation_type=operation)
            self.ai_fact_target_combo.configure(state="readonly" if targets else "disabled")
            self.ai_fact_confirm_button.configure(state="disabled")
            self._set_chat_fact_preview_text(
                "【检测到账号资料变化——尚未写入】\n"
                f"{exc}\n请在卡片中补充选择；没有完成确认前不会更新正式账号。"
            )
            return
        pending["preview"] = preview
        pending["account_id"] = int(account_id)
        self.ai_fact_confirm_button.configure(state="normal")
        parsed = preview["parsed"]
        self.ai_fact_patch_button.configure(
            state="normal" if parsed.get("item_kind") in {"EQUIPMENT", "PET"} else "disabled"
        )
        self.ai_fact_replace_button.configure(
            state="normal" if parsed.get("item_kind") in {"EQUIPMENT", "PET"} else "disabled"
        )
        correction_note = ""
        if pending.get("candidate_before_changes"):
            old_by_key = {
                (row.get("entity"), row.get("asset_slot"), row.get("pet_name"), row.get("field")): row.get("after")
                for row in pending["candidate_before_changes"]
            }
            correction_lines = []
            for row in preview.get("field_changes") or []:
                key = (row.get("entity"), row.get("asset_slot"), row.get("pet_name"), row.get("field"))
                if key in old_by_key and old_by_key[key] != row.get("after"):
                    correction_lines.append(
                        f"- 未确认候选 {row.get('field')}：{old_by_key[key]} → {row.get('after')}"
                    )
            if correction_lines:
                correction_note = "\n\n【对上一条未确认候选的纠正】\n" + "\n".join(correction_lines)
        self._set_chat_fact_preview_text(
            "检测到账号资料变化（来源：AI对话）\n\n"
            + format_realtime_preview(preview) + correction_note
        )

    def _set_chat_fact_mode(self, mode: str) -> None:
        pending = self._pending_chat_fact_update
        if not pending:
            return
        kind = pending["prepared"]["parsed"].get("item_kind")
        if kind not in {"EQUIPMENT", "PET"}:
            return
        operation = f"{mode}_{kind}"
        self._rebuild_chat_fact_preview(operation_type=operation)

    def _cancel_chat_fact_update(self, *, announce: bool = True) -> None:
        if not self._pending_chat_fact_update:
            return
        self._hide_chat_fact_update()
        if announce:
            message = "已取消本次账号资料更新，正式账号事实没有发生变化。"
            self._append_ai_chat("assistant", message)
            self._remember_chat_message("assistant", message)
        self.ai_chat_status_var.set("资料更新已取消；没有写入正式数据库。")

    def _modify_chat_fact_update(self) -> None:
        pending = self._pending_chat_fact_update
        if not pending:
            return
        original = str(pending.get("raw_text") or "")
        self._hide_chat_fact_update()
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_input.insert("1.0", original)
        self.ai_chat_input.focus_set()
        self.ai_chat_status_var.set("请修改原话后重新发送；尚未写入正式账号。")

    def _confirm_chat_fact_update(self) -> None:
        pending = self._pending_chat_fact_update
        if not pending or not pending.get("preview"):
            return
        preview = pending["preview"]
        group_id = int(preview["account"]["group_id"])
        account_id = int(preview["account"]["account_id"])
        self.ai_fact_confirm_button.configure(state="disabled")
        self.ai_fact_cancel_button.configure(state="disabled")
        self.ai_fact_modify_button.configure(state="disabled")
        self.ai_chat_status_var.set("正在事务化保存新快照、历史与数据血缘……")

        def worker() -> dict[str, Any]:
            return self.realtime_update_ui.service.confirm_user_chat(
                preview,
                conversation_id=str(self._ai_conversation_id or ""),
                session_id=self._ai_chat_session_id,
            )

        def completed(result: dict[str, Any]) -> None:
            followup_question = str(pending.get("followup_question") or "").strip()
            lines = ["账号资料已确认更新。", *result.get("change_lines", [])]
            allocation_reports = (
                (result.get("asset_transition") or {}).get("asset_allocation_reports") or []
            )
            if allocation_reports:
                lines.extend(("", "旧资产已进入现有资产流转分析："))
                lines.append(str(allocation_reports[0].get("report_text") or ""))
            response = "\n".join(lines) + f"\n新事实：snapshot_id:{result['snapshot_id']}"
            image_ids = list(pending.get("image_ids") or [])
            if image_ids:
                self.advisor_chat_service.memory_manager.update_chat_image_linkage(
                    image_ids,
                    {
                        "asset_update_id": result.get("realtime_update_id"),
                        "snapshot_id": result.get("snapshot_id"),
                        "asset_ids": list(result.get("related_asset_ids") or []),
                    },
                )
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response)
            self._hide_chat_fact_update()
            self.advisor_chat_service.invalidate_analysis_caches(group_id)
            self._invalidate_analysis_caches(group_id)
            self.current_account_id = account_id
            self._refresh_accounts(select_id=account_id)
            self._refresh_investments()
            if hasattr(self, "market_ui"):
                self.market_ui.refresh_context()
            if hasattr(self, "third_stage_ui"):
                self.third_stage_ui.refresh_context()
            self._refresh_home(force=True)
            if self.analysis_repository.latest_ai_upgrade_analysis(group_id):
                # Confirmed facts make the saved advisory snapshot obsolete.
                # Rebuild in the background; never block the chat window.
                self.after(50, self._run_home_ai_upgrade_analysis)
            self.ai_chat_status_var.set(
                f"账号事实已更新并清理L1/L2/L3缓存；当前snapshot_id:{result['snapshot_id']}"
            )
            if followup_question:
                self.ai_chat_input.delete("1.0", "end")
                self.ai_chat_input.insert("1.0", followup_question)
                self.ai_chat_status_var.set("事实已经确认，正在基于新事实继续回答后半句分析问题……")
                self.after(10, self._send_ai_chat)

        def failed(exc: Exception) -> None:
            self.ai_fact_confirm_button.configure(state="normal")
            self.ai_fact_cancel_button.configure(state="normal")
            self.ai_fact_modify_button.configure(state="normal")
            self._append_ai_chat("assistant", f"本次事实更新失败，未留下半更新状态。\n原因：{exc}")
            self.ai_chat_status_var.set("更新失败；数据库已自动回滚，可以修改后重试。")

        self._submit_background(worker, completed, failed)

    @staticmethod
    def _image_fact_update_question(
        question: str, attachments: tuple[dict[str, Any], ...]
    ) -> str:
        text = str(question or "").strip()
        if not re.search(r"刚买|购买|买的|刚换|换成|已经装备|穿上|主宠|补充|更新|替换", text):
            return text
        account = re.search(r"(?<!\d)([1-6])\s*号", text)
        account_prefix = f"{account.group(1)}号" if account else ""
        fragments: list[str] = []
        for item in attachments:
            if item.get("attachment_kind") != "IMAGE" or not item.get("confirmed"):
                continue
            data = dict(item.get("structured_data") or {})
            object_type = str(data.get("object_type") or "")
            if object_type == "装备":
                slot = str(data.get("slot") or "武器")
                first = (
                    f"{account_prefix}刚换了一件{int(data['level'])}级{slot}"
                    if data.get("level") is not None else f"{account_prefix}刚换了一件{slot}"
                )
                parts = [first]
                labels = (
                    ("伤害", "damage"), ("命中", "hit"), ("防御", "defense"),
                    ("气血", "hp"), ("魔法", "mp"), ("灵力", "spirit"),
                    ("速度", "speed"), ("力量", "strength"), ("魔力", "magic"),
                    ("体质", "constitution"), ("耐力", "endurance"), ("敏捷", "agility"),
                )
                parts.extend(f"{label}{data[key]}" for label, key in labels if data.get(key) is not None)
                if data.get("socket_count") is not None:
                    parts.append(f"{int(data['socket_count'])}孔")
                if data.get("gem"):
                    parts.append(f"宝石{data['gem']}")
                if data.get("rune"):
                    parts.append(f"符石组合{data['rune']}")
                parts.append("已经装备上了")
                fragments.append("，".join(parts))
            elif object_type == "宝宝":
                name = str(data.get("name") or "召唤兽")
                first = f"{account_prefix}主宠换成"
                if data.get("level") is not None:
                    first += f"{int(data['level'])}级"
                first += name
                parts = [first]
                labels = (
                    ("攻资", "attack_qualification"), ("防资", "defense_qualification"),
                    ("体资", "health_qualification"), ("法资", "mana_qualification"),
                    ("速资", "speed_qualification"), ("成长", "growth"),
                )
                parts.extend(f"{label}{data[key]}" for label, key in labels if data.get(key) is not None)
                if data.get("skill_count") is not None:
                    parts.append(f"{int(data['skill_count'])}技能")
                fragments.append("，".join(parts))
        return text + ("\n图片识别候选：" + "；".join(fragments) if fragments else "")

    def _handle_chat_fact_update(
        self,
        question: str,
        *,
        original_question: str | None = None,
        attachments: tuple[dict[str, Any], ...] = (),
    ) -> bool:
        display_question = str(original_question or question).strip()
        routing = classify_chat_fact_update(question)
        if routing["route"] != "CHAT_FACT_UPDATE":
            return False
        # The confirmation gate belongs to the independent conversation
        # window.  Opening it here also covers quick actions and direct calls
        # from other pages without reintroducing an embedded home-page card.
        self._open_ai_chat_window()
        if self.current_group_id is None:
            self.ai_chat_status_var.set("请先选择五开组合，再更新账号资料。")
            return True
        self._append_ai_chat("user", display_question)
        self._remember_chat_message("user", display_question, attachments=attachments)
        self.ai_chat_input.delete("1.0", "end")
        fact_text = str(routing.get("fact_text") or question).strip()
        previous = self._pending_chat_fact_update
        if previous and any(word in fact_text for word in ("说错了", "纠正", "更正")):
            previous_account_id = previous.get("account_id") or (
                (previous.get("preview") or {}).get("account_id")
            )
            if previous_account_id and not re.search(r"(?<!\d)[1-6]\s*号", fact_text):
                previous_account = self.repository.get_account(int(previous_account_id))
                if previous_account:
                    fact_text = (
                        f"{previous_account.get('slot_no')}号"
                        f"{previous_account.get('character_name') or ''}，{fact_text}"
                    )
        try:
            prepared = self.realtime_update_ui.service.prepare(fact_text, int(self.current_group_id))
            prepared["parsed"]["raw_text"] = display_question
        except (ValueError, ValidationError) as exc:
            response = f"检测到你可能在更新账号资料，但当前不能生成确认卡。\n{exc}\n请提供明确账号、字段和新数值。"
            self._append_ai_chat("assistant", response)
            self._remember_chat_message("assistant", response)
            self.ai_chat_status_var.set("资料变化未写入；请补充明确数值。")
            return True
        candidates = prepared["account_candidates"]
        account_map: dict[str, int] = {}
        selected = ""
        for account in candidates:
            display = (
                f"{account['slot_no']}号·{account['character_name']}·"
                f"{account.get('sect') or '门派未填'}"
            )
            account_map[display] = int(account["account_id"])
            if int(account["account_id"]) == prepared.get("suggested_account_id"):
                selected = display
        if prepared["parsed"].get("is_correction") and previous and not selected:
            previous_id = previous.get("account_id")
            selected = next((name for name, value in account_map.items() if value == previous_id), "")
        self._pending_chat_fact_update = {
            "raw_text": display_question,
            "prepared": prepared,
            "preview": None,
            "account_map": account_map,
            "target_map": {},
            "operation_type": prepared["parsed"]["operation_type"],
            "candidate_before_changes": (
                list((previous.get("preview") or {}).get("field_changes") or [])
                if prepared["parsed"].get("is_correction") and previous else []
            ),
            "followup_question": str(routing.get("followup_question") or "").strip(),
            "image_ids": [
                str(item.get("image_id") or "") for item in attachments
                if item.get("attachment_kind") == "IMAGE" and item.get("image_id")
            ],
        }
        self.ai_fact_account_combo["values"] = tuple(account_map)
        self.ai_fact_account_var.set(selected)
        self.ai_fact_target_var.set("")
        self.ai_fact_target_combo["values"] = ()
        self.ai_fact_target_combo.configure(state="disabled")
        self.ai_fact_confirm_button.configure(state="disabled")
        self.ai_fact_cancel_button.configure(state="normal")
        self.ai_fact_modify_button.configure(state="normal")
        self.ai_fact_update_frame.pack(
            fill="x", pady=(4, 3), before=self.ai_chat_input_row
        )
        self._rebuild_chat_fact_preview()
        prompt = "检测到账号资料变化，已生成待确认卡。只有点击“确认更新”才会写入正式事实。"
        self._append_ai_chat("assistant", prompt)
        self._remember_chat_message("assistant", prompt)
        self.ai_chat_status_var.set("等待你核对并确认；当前没有写入正式数据库。")
        return True

    def _format_chat_market_preview(self, pending: dict[str, Any]) -> str:
        draft = pending["prepared"]["draft"]
        features = draft.get("features") or {}
        feature_text = "、".join(
            f"{key}={value}" for key, value in features.items()
        ) or "关键属性未识别，确认后只作低可信样本"
        price_wan = draft.get("game_coin_price_wan")
        price_text = (
            f"{float(price_wan):g}万游戏币（{float(price_wan) * 10000:g}游戏币）"
            if price_wan not in (None, "") else "未识别"
        )
        lines = [
            "检测到市场价格样本（尚未写入）",
            f"服务器：{draft.get('server_name') or '未识别'}",
            f"商品：{draft.get('standard_name') or '未识别'}｜类型：{draft.get('item_kind')}",
            f"属性：{feature_text}",
            f"价格：{price_text}",
            f"来源：{draft.get('source_type')}｜{draft.get('price_type')}｜可信等级{draft.get('credibility_grade')}",
            "确认后只写入个人行情库，不会修改当前账号装备或宝宝。",
        ]
        duplicate = pending["prepared"].get("possible_duplicate")
        if duplicate:
            lines.append(
                f"注意：可能与market_sample_id:{duplicate['market_sample_id']}重复；确认时会再次询问。"
            )
        if pending.get("corrects_sample_id"):
            lines.append(
                f"本次为纠错：保留原记录market_sample_id:{pending['corrects_sample_id']}，新增修正记录。"
            )
        return "\n".join(lines)

    def _show_chat_market_pending(self) -> None:
        pending = self._pending_chat_market_observation
        if not pending:
            self.ai_market_observation_frame.pack_forget()
            return
        self._show_text(
            self.ai_market_observation_text,
            self._format_chat_market_preview(pending),
        )
        self.ai_market_observation_frame.pack(
            fill="x", pady=(4, 3), before=self.ai_chat_input_row
        )

    def _cancel_chat_market_observation(self) -> None:
        self._pending_chat_market_observation = None
        self.ai_market_observation_frame.pack_forget()
        self.ai_chat_status_var.set("已取消市场记录；没有写入行情库。")

    def _modify_chat_market_observation(self) -> None:
        pending = self._pending_chat_market_observation
        if not pending:
            return
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_input.insert("1.0", pending["prepared"]["draft"]["raw_text"])
        self.ai_chat_input.focus_set()
        self._cancel_chat_market_observation()

    def _handle_chat_market_observation(self, question: str) -> bool:
        routing = classify_market_message(question)
        if routing["route"] != "MARKET_OBSERVATION":
            return False
        group = self.repository.get_group(int(self.current_group_id)) if self.current_group_id else {}
        default_server = str((group or {}).get("server_name") or "威海卫")
        try:
            prepared = self.personal_market_service.prepare(
                question, default_server=default_server
            )
        except Exception as exc:
            self._append_ai_chat("user", question)
            self._append_ai_chat("assistant", str(exc))
            self.ai_chat_status_var.set("市场信息缺少明确字段；没有写入行情库。")
            return True

        previous = self._pending_chat_market_observation
        corrects_sample_id: int | None = None
        if prepared["draft"].get("is_correction"):
            if previous:
                old = previous["prepared"]["draft"]
                revised = prepared["draft"]
                for key in (
                    "item_kind", "item_type", "standard_name", "features",
                    "market_item_fingerprint", "layered_match_key", "server_name",
                    "source_type", "price_type", "credibility_grade",
                ):
                    if key not in revised or not revised.get(key) or key in {
                        "item_kind", "item_type", "standard_name", "features",
                        "market_item_fingerprint", "layered_match_key",
                    }:
                        revised[key] = old.get(key)
                previous["prepared"]["draft"] = revised
                previous["prepared"]["possible_duplicate"] = None
                self._show_chat_market_pending()
                self._append_ai_chat("assistant", "已修正上一条尚未确认的市场候选，请重新核对后确认。")
                return True
            last_id = getattr(self, "_last_market_sample_id", None)
            if last_id:
                original = self.personal_market_service.get_sample(int(last_id))
                if original:
                    revised = prepared["draft"]
                    for key in (
                        "item_kind", "item_type", "standard_name", "features",
                        "market_item_fingerprint", "layered_match_key", "server_name",
                    ):
                        revised[key] = original.get(key)
                    prepared["draft"] = revised
                    corrects_sample_id = int(last_id)
        self._append_ai_chat("user", question)
        self.ai_chat_input.delete("1.0", "end")
        self._pending_chat_market_observation = {
            "prepared": prepared,
            "corrects_sample_id": corrects_sample_id,
        }
        self._show_chat_market_pending()
        self._append_ai_chat(
            "assistant",
            "检测到市场样本。请核对确认卡；确认后才记录并分析，不会写入账号事实。",
        )
        self.ai_chat_status_var.set("等待确认市场样本；尚未写入。")
        return True

    def _confirm_chat_market_observation(self) -> None:
        pending = self._pending_chat_market_observation
        if not pending or self._ai_chat_busy:
            return
        duplicate = pending["prepared"].get("possible_duplicate")
        allow_duplicate = False
        if duplicate:
            allow_duplicate = messagebox.askyesno(
                "可能重复观察",
                f"与market_sample_id:{duplicate['market_sample_id']}可能重复。\n"
                "选择“是”仍然作为一次独立观察保存；选择“否”保持不写入。",
                parent=self,
            )
            if not allow_duplicate:
                self.ai_chat_status_var.set("已忽略可能重复的市场观察；没有写入。")
                self._cancel_chat_market_observation()
                return
        self._ai_chat_busy = True
        self.ai_market_confirm_button.configure(state="disabled")
        self.ai_chat_status_var.set("正在保存个人行情并计算同服相似样本……")
        group_id = self.current_group_id

        def worker() -> dict[str, Any]:
            correction_id = pending.get("corrects_sample_id")
            if correction_id:
                correction = self.personal_market_service.correct(
                    int(correction_id),
                    pending["prepared"]["draft"]["raw_text"],
                )
                result = self.personal_market_service.analyze(
                    int(correction["correction_sample_id"]), group_id=group_id
                )
                result["correction"] = correction
                return result
            return self.personal_market_service.confirm_and_analyze(
                pending["prepared"], group_id=group_id,
                allow_duplicate=allow_duplicate,
            )

        def completed(result: dict[str, Any]) -> None:
            self._ai_chat_busy = False
            self.ai_market_confirm_button.configure(state="normal")
            self._pending_chat_market_observation = None
            self.ai_market_observation_frame.pack_forget()
            self._last_market_sample_id = int(result["market_sample_id"])
            self._append_ai_chat("assistant", format_market_decision(result))
            self.ai_chat_status_var.set("市场样本已确认保存并完成本地行情分析。")
            self._refresh_home_market()

        def failed(exc: Exception) -> None:
            self._ai_chat_busy = False
            self.ai_market_confirm_button.configure(state="normal")
            self.ai_chat_status_var.set(f"市场记录失败：{exc}")
            messagebox.showerror("市场记录失败", str(exc), parent=self)

        self._submit_background(worker, completed, failed)

    def _show_behavior_profile_candidate(
        self,
        profile: dict[str, Any],
        *,
        mode: str = "CONFIRM",
    ) -> None:
        self._pending_behavior_profile = {"profile": dict(profile), "mode": mode}
        lines = [
            f"分类：{profile.get('category') or '未记录'}",
            f"候选偏好：{profile.get('preference') or '未记录'}",
            f"行为证据：近期重复{int(profile.get('support_count') or 0)}次",
            f"置信度：{float(profile.get('confidence') or 0):.0%}",
            f"来源：{profile.get('source') or 'AI_CHAT_REPEATED_BEHAVIOR'}",
            "",
            (
                "确认后仅影响建议排序、表达方式和提醒优先级；"
                "不会修改账号事实、资产或游戏规则。"
            ),
        ]
        self.ai_behavior_profile_frame.configure(
            text=(
                "撤销已确认长期偏好（等待确认）"
                if mode == "REVOKE"
                else "检测到长期偏好候选（尚未保存）"
            )
        )
        self.ai_behavior_profile_text.configure(state="normal")
        self.ai_behavior_profile_text.delete("1.0", "end")
        self.ai_behavior_profile_text.insert("1.0", "\n".join(lines))
        self.ai_behavior_profile_text.configure(state="disabled")
        self.ai_behavior_confirm_button.configure(
            text="确认撤销" if mode == "REVOKE" else "确认保存",
            state="normal",
        )
        self.ai_behavior_reject_button.configure(
            text="取消" if mode == "REVOKE" else "拒绝保存"
        )
        self.ai_behavior_profile_frame.pack(
            fill="x", pady=(4, 3), before=self.ai_chat_input_row
        )

    def _confirm_behavior_profile(self) -> None:
        pending = self._pending_behavior_profile or {}
        profile = dict(pending.get("profile") or {})
        if not profile:
            return
        profile_id = int(profile.get("profile_id") or 0)
        try:
            if pending.get("mode") == "REVOKE":
                updated = self.behavior_profile_service.revoke(profile_id)
                message = f"已撤销长期偏好：{updated.get('preference')}"
            else:
                updated = self.behavior_profile_service.confirm(profile_id)
                message = f"已确认长期偏好：{updated.get('preference')}"
            if self.current_group_id:
                self.advisor_chat_service.invalidate_analysis_caches(
                    int(self.current_group_id)
                )
            self._append_ai_chat("assistant", message)
            self.ai_chat_status_var.set(message)
            self._clear_behavior_profile_card()
        except Exception as exc:
            messagebox.showerror("长期偏好更新失败", str(exc), parent=self)

    def _reject_behavior_profile(self) -> None:
        pending = self._pending_behavior_profile or {}
        profile = dict(pending.get("profile") or {})
        if not profile:
            return
        if pending.get("mode") == "REVOKE":
            self._clear_behavior_profile_card()
            self.ai_chat_status_var.set("已取消撤销，原偏好继续有效。")
            return
        try:
            self.behavior_profile_service.reject(int(profile["profile_id"]))
            self._append_ai_chat(
                "assistant", f"已拒绝保存长期偏好：{profile.get('preference')}"
            )
            self.ai_chat_status_var.set("候选偏好已拒绝，不会进入长期记忆。")
            self._clear_behavior_profile_card()
        except Exception as exc:
            messagebox.showerror("拒绝偏好失败", str(exc), parent=self)

    def _clear_behavior_profile_card(self) -> None:
        self._pending_behavior_profile = None
        if hasattr(self, "ai_behavior_profile_frame"):
            self.ai_behavior_profile_frame.pack_forget()

    def _handle_behavior_profile_command(self, question: str) -> bool:
        text = str(question or "").strip()
        if not re.search(r"(撤销|取消|停用|不再使用).{0,10}(长期)?偏好", text):
            return False
        if not self.current_group_id:
            self.ai_chat_status_var.set("请先选择五开组合。")
            return True
        active = self.behavior_profile_service.active_profiles(int(self.current_group_id))
        category_tokens = {
            "EQUIPMENT_PREFERENCE": ("装备", "武器"),
            "ACTIVITY_INTEREST": ("活动", "任务"),
            "OUTPUT_PREFERENCE": ("输出", "报告", "详细"),
            "INVESTMENT_STYLE": ("投资", "低成本", "性价比"),
            "RISK_PREFERENCE": ("风险", "保守"),
            "GAME_STYLE": ("玩法", "效率", "出售"),
        }
        matched = [
            row
            for row in active
            if any(token in text for token in category_tokens.get(str(row.get("category")), ()))
        ]
        if len(matched) != 1:
            self._append_ai_chat(
                "assistant",
                (
                    "未找到唯一可撤销的已确认偏好。请说明类型，"
                    "例如“撤销我的装备偏好”或“撤销我的活动偏好”。"
                ),
            )
            return True
        self._show_behavior_profile_candidate(matched[0], mode="REVOKE")
        return True

    def _send_ai_chat(self) -> None:
        if self._ai_chat_busy:
            self.ai_chat_status_var.set("上一条问题仍在分析，请等待回答显示后再继续提问。")
            return
        question = self.ai_chat_input.get("1.0", "end-1c").strip()
        if not question and self._ai_chat_attachments:
            question = "请识别并分析这些图片，列出已识别文字、结构化字段和不确定项。"
        if not question:
            self.ai_chat_status_var.set("请先输入账号、装备、宝宝、价格或培养问题。")
            self.ai_chat_input.focus_set()
            return
        if self._handle_behavior_profile_command(question):
            return
        group_id = self.current_group_id
        conversation = tuple(dict(item) for item in self.ai_chat_history)
        attachments = tuple(dict(item) for item in self._ai_chat_attachments)
        model_preference = "AUTO"
        if hasattr(self, "ai_model_route_combo"):
            model_preference = getattr(self, "_ai_model_route_choices", {}).get(
                self.ai_model_route_combo.get(), "AUTO"
            )
        output_mode = getattr(self, "_ai_output_mode", OUTPUT_MODE_BOSS)
        pending_images = [
            item for item in attachments
            if item.get("attachment_kind") == "IMAGE" and not item.get("confirmed")
        ]
        if pending_images:
            self.ai_chat_status_var.set("请先点击“确认图片识别”，核对后再发送。")
            return
        if self._handle_chat_knowledge_capture(question, attachments):
            return
        if self._handle_knowledge_gap_search(question):
            return
        if self._handle_chat_market_observation(question):
            return
        image_fact_question = self._image_fact_update_question(question, attachments)
        if self._handle_chat_fact_update(
            image_fact_question,
            original_question=question,
            attachments=attachments,
        ):
            return
        self._ai_chat_busy = True
        self._ai_chat_request_no += 1
        request_no = self._ai_chat_request_no
        self._append_ai_chat("user", question)
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_send_button.configure(state="disabled", text="分析中…")
        self.ai_chat_status_var.set("正在读取资料……")
        self._last_ai_solution_details = ""
        if hasattr(self, "ai_solution_details_button"):
            self.ai_solution_details_button.configure(state="disabled")
        stream_var = getattr(self, "ai_stream_enabled_var", None)
        stream_enabled = bool(stream_var.get()) if stream_var is not None else False
        if stream_enabled:
            self._begin_ai_chat_stream(request_no)
        self.after(
            650,
            lambda: self._set_ai_chat_progress(
                request_no, "正在分析账号、攻略与价格证据……"
            ),
        )

        def completed(result: dict[str, Any]) -> None:
            if request_no != self._ai_chat_request_no:
                return
            self._end_ai_chat_stream(request_no)
            response = str(result.get("response") or "").strip()
            if not response:
                response = (
                    "模型调用已经完成，但没有返回可显示的content。"
                    "请检查模型兼容模式或重新提问。"
                )
            self._append_ai_chat("assistant", response)
            if attachments and self._ai_conversation_id:
                user_message_id = self.advisor_chat_service.memory_manager.latest_message_id(
                    str(self._ai_conversation_id), role="user"
                )
                if user_message_id is not None:
                    self._persist_chat_image_records(
                        attachments,
                        message_id=user_message_id,
                        linkage={"analysis_record": result.get("analysis_run_id")},
                    )
            self.ai_chat_history.extend(
                (
                    {"role": "user", "content": question},
                    {"role": "assistant", "content": response},
                )
            )
            self.ai_chat_history = self.ai_chat_history[-24:]
            context = result.get("context") or {}
            self._last_ai_analysis_debug = dict(result.get("analysis_debug") or {})
            self._last_ai_response_text = response
            self._last_ai_question_text = question
            self._last_ai_conversation_id = str(
                result.get("conversation_id") or self._ai_conversation_id or ""
            )
            self._last_ai_solution_details = str(
                result.get("solution_details") or ""
            ).strip()
            if hasattr(self, "ai_solution_details_button"):
                self.ai_solution_details_button.configure(
                    state="normal" if self._last_ai_solution_details else "disabled"
                )
            self._last_ai_response_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if hasattr(self, "ai_read_debug_button"):
                self.ai_read_debug_button.configure(
                    state="normal" if self._last_ai_analysis_debug else "disabled"
                )
            self._ai_chat_busy = False
            self.ai_chat_send_button.configure(state="normal", text="发送")
            self.ai_chat_status_var.set(
                ("记忆缓存回答" if result.get("cache_hit") else "分析完成")
                + f"：{result.get('question_type') or '账号问题'}｜"
                + (
                    f"模型{result.get('model_name')}·"
                    f"{(result.get('model_routing') or {}).get('complexity', '')}｜"
                    if result.get("model_name") else ""
                )
                + f"攻略依据{int(self._last_ai_analysis_debug.get('guide_count') or 0)}篇｜"
                + f"耗时{int(result.get('elapsed_ms') or 0)}毫秒｜"
                + f"本次API调用{int((result.get('usage') or {}).get('api_calls', 1 if not result.get('cache_hit') else 0))}次"
            )
            self._sync_ai_summary_views()
            self.ai_chat_transcript.see("end")
            self.ai_chat_input.focus_set()
            self._ai_chat_attachments.clear()
            self._update_ai_attachment_display()
            conversation_id = str(
                result.get("conversation_id") or self._ai_conversation_id or ""
            )
            if conversation_id and group_id:
                self._ai_conversation_id = conversation_id
                try:
                    message_id = self.advisor_chat_service.memory_manager.latest_message_id(
                        conversation_id, role="user"
                    )
                    candidates = self.behavior_profile_service.observe_message(
                        int(group_id),
                        question,
                        conversation_id=conversation_id,
                        message_id=message_id,
                    )
                    if candidates:
                        self._show_behavior_profile_candidate(candidates[0])
                except Exception as exc:
                    self.ai_chat_status_var.set(
                        f"分析完成；行为偏好检测未完成：{exc}"
                    )

        def failed(exc: Exception) -> None:
            if request_no != self._ai_chat_request_no:
                return
            self._end_ai_chat_stream(request_no)
            self._ai_chat_busy = False
            self.ai_chat_send_button.configure(state="normal", text="发送")
            self._append_ai_chat(
                "assistant",
                "本次分析没有完成，未生成可显示答案。"
                f"\n错误：{exc}\n请检查模型连接后重新提问。",
            )
            self.ai_chat_status_var.set("分析失败；窗口仍可操作，可以修改问题后重试。")
            self._sync_ai_summary_views()

        def worker() -> dict[str, Any]:
            parameters = inspect.signature(self.advisor_chat_service.ask).parameters
            kwargs: dict[str, Any] = {"conversation": conversation}
            if "conversation_id" in parameters:
                kwargs["conversation_id"] = self._ai_conversation_id
            if "attachments" in parameters:
                kwargs["attachments"] = attachments
            if "model_preference" in parameters:
                kwargs["model_preference"] = model_preference
            if "output_mode" in parameters:
                kwargs["output_mode"] = output_mode
            if "progress_callback" in parameters:
                kwargs["progress_callback"] = (
                    lambda message: self._queue_ai_chat_progress(request_no, message)
                )
            if stream_enabled and "stream_callback" in parameters:
                kwargs["stream_callback"] = (
                    lambda delta: self._queue_ai_chat_stream_delta(request_no, delta)
                )
            result = self.advisor_chat_service.ask(group_id, question, **kwargs)
            return result

        self._submit_background(
            worker,
            completed,
            failed,
        )

    def _refresh_ai_model_route_choices(self) -> None:
        """Refresh the chat selector from the existing encrypted profiles/catalog."""

        if not hasattr(self, "ai_model_route_combo"):
            return
        choices: dict[str, str] = {
            "自动（按任务选择）": "AUTO",
            "快速模型（手动）": "TIER:FAST",
            "标准模型（手动）": "TIER:STANDARD",
            "推理模型（手动）": "TIER:REASONING",
        }
        try:
            catalog = self.analysis_repository.list_available_models()
        except Exception:
            catalog = []
        for item in catalog:
            tags = {str(value).casefold() for value in item.get("capability_tags") or []}
            if "reasoning" in tags:
                purpose = "复杂推理"
            elif "fast" in tags:
                purpose = "快速/日常"
            else:
                purpose = "普通分析"
            display = (
                f"{item.get('model_name') or item.get('model_id')} · {purpose}"
                f" · {item.get('profile_name') or ''}"
            ).strip(" ·")
            choices[display] = f"{int(item['model_profile_id'])}:{item['model_id']}"
        if not catalog:
            try:
                profile = self.analysis_repository.get_model_profile()
                if profile:
                    display = f"{profile['model_name']} · 已配置默认模型"
                    choices[display] = (
                        f"{int(profile['model_profile_id'])}:{profile['model_name']}"
                    )
            except Exception:
                pass
        current = self.ai_model_route_combo.get()
        self._ai_model_route_choices = choices
        self.ai_model_route_combo.configure(values=tuple(choices))
        self.ai_model_route_combo.set(
            current if current in choices else "自动（按任务选择）"
        )

    def _sync_ai_summary_views(self) -> None:
        """Push only a compact answer summary to non-chat pages."""
        if not hasattr(self, "overview_ai_summary_var"):
            return
        response = str(self._last_ai_response_text or "").strip()
        summary = response[:160].replace("\n", " ")
        if len(response) > 160:
            summary += "……"
        self.overview_ai_summary_var.set(
            f"最近AI结论：{summary}" if summary else "最近AI结论：尚未完成分析"
        )
        self.overview_ai_time_var.set(
            "最近分析时间：" + (self._last_ai_response_at or "暂无")
        )
        if hasattr(self, "overview_ai_status_var"):
            self.overview_ai_status_var.set(
                "AI状态：正在分析（独立聊天窗口可继续查看进度）"
                if self._ai_chat_busy else "AI状态：空闲，等待打开独立聊天窗口"
            )

    def _show_ai_analysis_debug(self) -> None:
        debug = dict(self._last_ai_analysis_debug or {})
        if not debug:
            messagebox.showinfo("本次分析使用数据", "当前还没有可显示的分析读取记录。", parent=self)
            return
        lines = [
            f"问题路由：{debug.get('route') or '未记录'}",
            f"结构化账号接口：{'已使用' if debug.get('structured_api_used') else '未使用'}",
            "读取链路：" + " → ".join(debug.get("api_chain") or ["未记录"]),
            f"读取账号：{debug.get('account_count') or 0}个",
            f"结构化字段：{debug.get('total_field_count') or 0}项",
            f"攻略：{debug.get('guide_count') or 0}份",
            f"价格样本：{debug.get('price_sample_count') or 0}条",
            f"投资记录：{debug.get('investment_count') or 0}条",
            "",
            "账号明细：",
        ]
        for item in debug.get("accounts_read") or []:
            sections = "、".join(
                f"{name}{count}" for name, count in (item.get("section_field_counts") or {}).items()
            )
            lines.append(
                f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}｜"
                f"snapshot_id:{item.get('snapshot_id')}｜字段{item.get('field_count') or 0}｜"
                f"资产{item.get('asset_count') or 0}｜{sections}｜更新{item.get('updated_at') or '未记录'}"
            )
            for source in item.get("sources") or []:
                lines.append(f"  来源：{source}")
        if debug.get("document_ids"):
            lines.extend(("", "攻略document_id：" + "、".join(map(str, debug["document_ids"]))))
        window = tk.Toplevel(self)
        window.title("本次分析使用数据")
        window.geometry("920x620")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        text_widget = StructuredTextTable(frame, height=20)
        text_widget.pack(fill="both", expand=True)
        text_widget.set_text("\n".join(lines))

    def _record_ai_decision_feedback(self, choice: str) -> None:
        if self.current_group_id is None:
            messagebox.showwarning("无法记录", "请先选择五开组合。", parent=self)
            return
        response = str(self._last_ai_response_text or "").strip()
        if not response:
            messagebox.showwarning("无法记录", "请先完成一次AI分析。", parent=self)
            return
        label = {"EXECUTED": "已执行", "DEFERRED": "暂缓", "REJECTED": "拒绝"}.get(
            str(choice).upper()
        )
        if label is None:
            raise ValidationError("建议反馈状态不合法")
        debug = dict(self._last_ai_analysis_debug or {})
        evidence = [
            f"snapshot_id:{value}" for value in debug.get("snapshot_ids") or []
        ]
        decision_id = self.analysis_repository.add_user_decision(
            {
                "group_id": int(self.current_group_id),
                "recommendation": response[:1000],
                "user_choice": label,
                "reason": self.ai_feedback_reason_var.get().strip(),
                "preference_tags": [label],
                "evidence": evidence,
            }
        )
        self.advisor_chat_service.invalidate_analysis_caches(int(self.current_group_id))
        self.ai_feedback_reason_var.set("")
        self.ai_chat_status_var.set(
            f"已记录建议反馈 #{decision_id}：{label}。只影响以后建议排序，不修改账号事实。"
        )

    def _record_v6_answer_feedback(self, feedback_type: str) -> None:
        if self.current_group_id is None:
            messagebox.showwarning("无法记录", "请先选择五开组合。", parent=self)
            return
        answer = str(self._last_ai_response_text or "").strip()
        if not answer:
            messagebox.showwarning("无法记录", "请先完成一次AI分析。", parent=self)
            return
        normalized = str(feedback_type or "").upper()
        correction = ""
        category = ""
        if normalized == "INACCURATE":
            correction = simpledialog.askstring(
                "说明不准确之处",
                "请填写正确内容或需要修正的地方。该内容只会先生成待确认个人经验：",
                parent=self,
            ) or ""
            if not correction.strip():
                self.ai_chat_status_var.set("已取消不准确反馈；未保存任何长期经验。")
                return
            category = simpledialog.askstring(
                "错误类型",
                "可选：事实错误、建议不适合、表达问题、来源问题：",
                initialvalue="建议不适合",
                parent=self,
            ) or "用户纠正"
        result = self.ai_feedback_learning_service.record(
            group_id=int(self.current_group_id),
            feedback_type=normalized,
            question=self._last_ai_question_text,
            answer=answer,
            correction_text=correction,
            error_category=category,
            conversation_id=self._last_ai_conversation_id,
            source_signature=str(
                (getattr(self, "home_growth_payload", {}).get("ai_advisor_context") or {}).get(
                    "source_signature"
                ) or ""
            ),
        )
        error_candidate = None
        if normalized == "INACCURATE" and correction.strip():
            error_candidate = self.error_learning_v2_service.create_candidate(
                group_id=int(self.current_group_id),
                question=self._last_ai_question_text,
                original_answer=answer,
                user_correction=correction,
                error_category=category or "USER_CORRECTION",
                conversation_id=self._last_ai_conversation_id,
                source_signature=str(
                    (getattr(self, "home_growth_payload", {}).get("ai_advisor_context") or {}).get(
                        "source_signature"
                    ) or ""
                ),
            ).get("candidate")
        candidate = result.get("experience_candidate")
        if candidate:
            decision = messagebox.askyesnocancel(
                "确认个人经验",
                (
                    "检测到一条用户纠正。是否确认保存为个人经验？\n\n"
                    f"{candidate.get('content')}\n\n"
                    "是：确认；否：拒绝；取消：保留待确认。"
                ),
                parent=self,
            )
            if decision is True:
                self.ai_feedback_learning_service.confirm(int(candidate["experience_id"]))
                if error_candidate:
                    self.error_learning_v2_service.confirm(
                        int(error_candidate["error_case_id"]),
                        final_result=correction,
                    )
                self.ai_advisor_context_service.invalidate(int(self.current_group_id))
                status_text = "已确认进入个人经验层；不会改账号事实或游戏规则。"
            elif decision is False:
                self.ai_feedback_learning_service.reject(int(candidate["experience_id"]))
                if error_candidate:
                    self.error_learning_v2_service.reject(
                        int(error_candidate["error_case_id"])
                    )
                status_text = "已拒绝个人经验候选；不会影响后续分析。"
            else:
                status_text = "已保留为待确认个人经验，确认前不参与分析。"
        else:
            status_text = "回答质量反馈已记录。"
        self.ai_chat_status_var.set(status_text)
        if normalized == "REANALYZE":
            question = self._last_ai_question_text
            if question:
                self.ai_chat_input.delete("1.0", "end")
                self.ai_chat_input.insert("1.0", question)
                self._send_ai_chat()

    def _open_v6_text_window(self, title: str, content: str) -> None:
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry("980x700")
        body = ttk.Frame(window, padding=10)
        body.pack(fill="both", expand=True)
        widget = StructuredTextTable(body, height=20)
        widget.pack(fill="both", expand=True)
        widget.set_text(str(content or "暂无可显示内容"))

    def _open_v6_execution_center(self) -> None:
        if self.current_group_id is None:
            messagebox.showwarning("执行计划", "请先选择五开组合。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("AI执行计划中心")
        window.geometry("1040x660")
        body = ttk.Frame(window, padding=10)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="这里只管理AI建议的执行状态，不修改账号事实，不创建每日打卡监督。",
            foreground="#5b6570",
        ).pack(fill="x", pady=(0, 7))
        tree = ttk.Treeview(
            body, columns=("priority", "task", "target", "status", "updated"),
            show="headings", height=20,
        )
        for key, title, width in (
            ("priority", "优先级", 90), ("task", "执行事项", 270),
            ("target", "目标", 280), ("status", "状态", 90),
            ("updated", "更新时间", 170),
        ):
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor="w")
        tree.pack(fill="both", expand=True)

        def reload_rows() -> None:
            tree.delete(*tree.get_children())
            for row in self.execution_plan_service.history(int(self.current_group_id), limit=300):
                tree.insert(
                    "", "end", iid=str(row["growth_task_id"]),
                    values=(
                        PRIORITY_LABELS.get(row.get("priority"), row.get("priority")),
                        row.get("task_name"), row.get("target_text"),
                        STATUS_LABELS.get(row.get("status"), row.get("status")),
                        str(row.get("updated_at") or "")[:19],
                    ),
                )

        def transition(action: str) -> None:
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("执行计划", "请先选择一项计划。", parent=window)
                return
            note = simpledialog.askstring(
                "执行说明", "可填写完成、取消或延期原因：", parent=window
            ) or ""
            self.execution_plan_service.transition(int(selected[0]), action, note=note)
            reload_rows()
            self._schedule_home_payload(int(self.current_group_id), force=True)

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(8, 0))
        for label, action in (
            ("开始", "START"), ("完成", "COMPLETE"), ("延期", "DEFER"),
            ("恢复", "RESUME"), ("取消", "CANCEL"),
        ):
            ttk.Button(
                actions, text=label, command=lambda value=action: transition(value)
            ).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
        reload_rows()

    def _open_v6_asset_center(self) -> None:
        payload = dict(getattr(self, "_last_v6_dashboard_payload", {}).get("asset_center") or {})
        lines = [
            "【资产智能调配中心】",
            f"当前使用：{payload.get('current_use_count') or 0}件",
            f"团队资产：{payload.get('team_asset_count') or 0}件",
            f"待调配/备用：{payload.get('idle_or_flow_count') or 0}件",
            "",
            "【发现资源】",
        ]
        for row in payload.get("discoveries") or []:
            lines.extend(
                [
                    f"• {row.get('name')}（{row.get('asset_type') or '未分类'}）",
                    f"  适合账号：{row.get('suitable_account_id') or '尚无可确认对象'}",
                    f"  提升收益：{row.get('improvement')}",
                    f"  建议操作：{row.get('recommended_action')}｜{row.get('reason')}",
                ]
            )
        if not payload.get("discoveries"):
            lines.append("当前没有需要人工处理的闲置或流转资产。")
        lines.extend(["", "【安全边界】", str(payload.get("safety") or "只提供建议")])
        self._open_v6_text_window("资产智能调配中心", "\n".join(lines))

    def _open_v6_completeness(self) -> None:
        payload = dict(getattr(self, "_last_v6_dashboard_payload", {}).get("completeness") or {})
        lines = ["【账号资料完整度主动提醒】", str(payload.get("summary") or "尚无诊断"), ""]
        for row in payload.get("reminders") or []:
            lines.extend(
                [
                    f"【{row.get('account')}】完整度{row.get('completeness')}%",
                    "缺失项目：" + "、".join(row.get("missing") or []),
                    "影响分析：" + str(row.get("impact") or ""),
                    "补充建议：" + str(row.get("suggestion") or ""),
                    "",
                ]
            )
        if not payload.get("reminders"):
            lines.append("当前未发现影响分析的明确资料缺口。")
        self._open_v6_text_window("账号资料完整度主动提醒", "\n".join(lines))

    def _open_v6_growth_reports(self) -> None:
        payload = getattr(self, "_last_v6_dashboard_payload", {})
        lines: list[str] = []
        for title, key in (("周成长报告", "weekly_report"), ("月成长报告", "monthly_report")):
            report = dict(payload.get(key) or {})
            lines.extend(
                [
                    f"【{title}】{report.get('period_start') or '-'}～{report.get('period_end') or '-'}",
                    f"效率：{(report.get('efficiency') or {}).get('grade') or '待确认'}",
                    "账号变化：",
                ]
            )
            for row in report.get("account_changes") or []:
                lines.append(
                    f"• {row.get('slot_no')}号{row.get('character_name')}｜"
                    f"快照{row.get('snapshot_count')}次｜人物变化{row.get('character_changes') or '无确认数字变化'}｜"
                    f"装备数量变化{row.get('equipment_count_change')}｜宝宝数量变化{row.get('pet_count_change')}"
                )
            lines.append("下一阶段：")
            for index, row in enumerate(report.get("next_stage_plan") or [], 1):
                lines.append(f"{index}. {row.get('project')}｜{row.get('reason')}")
            lines.append("")
        self._open_v6_text_window("周报/月报成长系统", "\n".join(lines))

    def _open_v6_knowledge_status(self) -> None:
        payload = dict(getattr(self, "_last_v6_dashboard_payload", {}).get("knowledge_growth") or {})
        self._open_v6_text_window(
            "AI知识自增长状态",
            (
                "【正式知识库】\n"
                f"已确认文档：{payload.get('formal_knowledge_count') or 0}\n\n"
                "【候选知识库】\n"
                f"待用户审核：{payload.get('candidate_knowledge_count') or 0}\n\n"
                "【个人经验库】\n"
                f"待确认：{payload.get('personal_experience_pending') or 0}\n"
                f"已确认：{payload.get('personal_experience_confirmed') or 0}\n\n"
                f"{payload.get('policy') or ''}"
            ),
        )

    def _open_v6_code_insight(self) -> None:
        question = simpledialog.askstring(
            "AI代码查看助手",
            "请输入想了解的功能，例如：模型路由在哪里？",
            parent=self,
        )
        if not question:
            return
        payload = self.code_maintenance_v2_service.inspect(question)
        lines = [f"问题：{question}", "", "【代码位置与作用】"]
        rows = payload.get("relationships") or payload.get("results") or []
        for row in rows:
            lines.extend(
                [
                    f"• {row.get('file')}（第{row.get('line')}行）",
                    f"  功能：{row.get('symbol')}｜{row.get('role')}",
                    f"  修改影响：{row.get('impact')}",
                    "  可能调用方：" + "、".join(row.get("possible_callers") or ["未定位"]),
                ]
            )
        if not rows:
            lines.append("没有找到明确位置；请换一个更具体的功能名称。")
        lines.extend(["", "该工具只读，不执行代码写入。"])
        self._open_v6_text_window("AI代码查看助手", "\n".join(lines))

    def _show_v6_backup_health(self) -> None:
        if self.backup_health_service is None:
            messagebox.showwarning("备份健康", "当前启动方式没有数据环境管理器。", parent=self)
            return
        payload = self.backup_health_service.check(self.data_environment)
        self._open_v6_text_window(
            "备份与恢复健康检查",
            (
                f"数据库完整性：{'正常' if payload.get('database_integrity_ok') else '异常'}\n"
                f"数据库数量：{payload.get('database_count')}\n"
                f"最近数据库备份：{payload.get('latest_database_backup') or '无'}\n"
                f"备份提醒：{payload.get('backup_reminder')}\n"
                f"最近项目版本封存：{payload.get('latest_project_archive') or '无'}\n"
                f"恢复检查：{payload.get('recovery_check')}\n\n"
                "本功能复用现有备份体系，没有创建第二套备份系统。"
            ),
        )

    def _open_v7_operating_report(self) -> None:
        payload = dict(
            getattr(self, "_last_v7_dashboard_payload", {}).get("daily_briefing") or {}
        )
        self._open_v6_text_window(
            "V7 今日经营汇报",
            format_v7_briefing(payload) if payload else "当前还没有生成经营汇报。",
        )

    def _open_v7_team_route(self) -> None:
        payload = dict(
            getattr(self, "_last_v7_dashboard_payload", {}).get("team_operations") or {}
        )
        lines = [
            "【当前阶段】",
            str(payload.get("current_stage") or "待确认"),
            "",
            "【目标】",
            f"{payload.get('target_label') or '待确认'}（等级{payload.get('target_level') or '待确认'}）",
            "",
            "【1个月】",
            str(payload.get("one_month") or "待确认"),
            "",
            "【3个月】",
            str(payload.get("three_months") or "待确认"),
            "",
            "【长期路线】",
            str(payload.get("long_term") or "待确认"),
            "",
            "【当前焦点】",
        ]
        lines.extend(f"• {row}" for row in payload.get("focuses") or ["暂无已确认焦点"])
        lines.extend(["", "【安全规则】", str(payload.get("guardrail") or "")])
        self._open_v6_text_window("V7 五开经营与成长路线", "\n".join(lines))

    def _open_v7_investment_simulator(self) -> None:
        if self.current_group_id is None:
            messagebox.showwarning("投资模拟", "请先选择五开组合。", parent=self)
            return
        question = simpledialog.askstring(
            "投资 A/B/C 模拟",
            "请输入预算或问题，例如：500万游戏币怎么投入？",
            initialvalue="500万游戏币怎么投入？",
            parent=self,
        )
        if not question:
            return
        payload = self.investment_simulator_v7_service.build(
            int(self.current_group_id), question=question
        )
        lines = [
            "【投资模拟问题】", question, "",
            f"已识别预算：{payload.get('budget_game_coin_wan') if payload.get('budget_game_coin_wan') is not None else '未明确'}万游戏币",
            "",
        ]
        for row in payload.get("options") or []:
            cost = row.get("cost_game_coin_wan")
            lines.extend(
                [
                    f"【方案{row.get('code')}】{row.get('name')}",
                    f"投入：{str(cost) + '万游戏币' if cost is not None else '待核算'}",
                    f"收益方向：{row.get('benefit')}",
                    f"风险：{row.get('risk')}",
                    f"长期：{row.get('long_term')}",
                    "",
                ]
            )
        lines.extend(["【说明】", "没有公式或价格样本时，只排序，不虚构收益率。"])
        self._open_v6_text_window("V7 投资 A/B/C 模拟", "\n".join(lines))

    def _open_v7_system_health(self) -> None:
        payload = getattr(self, "_last_v7_dashboard_payload", {})
        model = dict(payload.get("model_scheduling") or {})
        project = dict(payload.get("project_health") or {})
        lines = [
            "【模型调度】",
            f"可用模型：{len(model.get('available_models') or [])}",
            f"配置模型：{len(model.get('profiles') or [])}",
            f"容灾记录：{model.get('failover_count') or 0}",
        ]
        for row in model.get("usage_statistics") or []:
            lines.append(
                f"• {row.get('model_id')}｜调用{row.get('calls')}｜成功{row.get('success_rate')}%"
                f"｜平均{row.get('average_latency_ms')}ms"
            )
        lines.extend(
            [
                "", "【项目健康】",
                f"数据库：{'9库完整' if project.get('database_integrity_ok') and project.get('database_count') == 9 else '需检查'}",
                f"当前版本：{project.get('project_version') or '未记录'}",
                f"分析库结构：{project.get('analysis_schema_version') or '未记录'}",
                f"最近安装包：{project.get('latest_installer') or '尚未生成'}",
                f"备份：{(project.get('backup') or {}).get('backup_reminder') or '待检查'}",
                "", "只读检查，不会自动修改代码或正式数据。",
            ]
        )
        self._open_v6_text_window("V7 模型与项目健康", "\n".join(lines))

    def _build_settings_hub(self) -> None:
        self._hub_heading(
            self.settings_hub_tab,
            "设置",
            "管理模型和本机数据安全。正式数据与测试沙盒物理隔离，测试清理不能访问正式数据库。",
        )
        environment = ttk.LabelFrame(
            self.settings_hub_tab, text="当前数据环境", padding=12
        )
        environment.pack(fill="x")
        self.settings_environment_var = tk.StringVar(
            value=f"当前：{ENVIRONMENT_LABELS[self.data_environment]}"
        )
        ttk.Label(
            environment,
            textvariable=self.settings_environment_var,
            font=("Microsoft YaHei UI", 11, "bold"),
            foreground=("#1f6d42" if self.data_environment == PRODUCTION else "#9a6700"),
        ).pack(side="left", fill="x", expand=True)
        switch_target = TEST if self.data_environment == PRODUCTION else PRODUCTION
        self.settings_environment_switch_button = ttk.Button(
            environment,
            text=("打开测试沙盒" if switch_target == TEST else "返回正式数据"),
            command=lambda target=switch_target: self._run_action(
                lambda: self._restart_in_environment(target)
            ),
            state=("normal" if self.environment_manager is not None else "disabled"),
        )
        self.settings_environment_switch_button.pack(side="right")

        model = ttk.LabelFrame(self.settings_hub_tab, text="模型配置", padding=12)
        model.pack(fill="x", pady=(10, 0))
        ttk.Label(
            model, text="服务商、API地址、模型、参数和连接测试均在模型设置中管理。"
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            model,
            text="打开模型设置",
            command=lambda: self._navigate_to_page(self.third_stage_ui.model_tab),
        ).pack(side="right")
        ttk.Button(
            model,
            text="游戏版本管理",
            command=self._open_game_version_manager,
        ).pack(side="right", padx=(0, 8))

        chat_settings = ttk.LabelFrame(
            self.settings_hub_tab, text="AI聊天设置", padding=12
        )
        chat_settings.pack(fill="x", pady=(10, 0))
        ttk.Label(chat_settings, text="输入发送方式：").pack(side="left")
        self.ai_chat_send_mode_var = tk.StringVar(
            value=AI_CHAT_SEND_MODE_LABELS[self._ai_chat_send_mode]
        )
        send_mode_combo = ttk.Combobox(
            chat_settings,
            textvariable=self.ai_chat_send_mode_var,
            values=tuple(AI_CHAT_SEND_MODE_LABELS.values()),
            state="readonly",
            width=31,
        )
        send_mode_combo.pack(side="left", padx=(6, 10))
        send_mode_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._save_ai_chat_send_mode()
        )
        self.settings_chat_status_var = tk.StringVar(
            value="当前：" + AI_CHAT_SEND_MODE_LABELS[self._ai_chat_send_mode]
        )
        ttk.Label(
            chat_settings,
            textvariable=self.settings_chat_status_var,
            foreground="#5b6570",
        ).pack(side="left", fill="x", expand=True)

        data = ttk.LabelFrame(self.settings_hub_tab, text="数据管理", padding=12)
        data.pack(fill="both", expand=True, pady=(10, 0))
        entry_row = ttk.Frame(data)
        entry_row.pack(fill="x", pady=(0, 9))
        ttk.Label(entry_row, text="资料与知识：", foreground="#5b6570").pack(
            side="left", padx=(0, 6)
        )
        for title, callback in (
            ("资料导入", self._open_first_account_import),
            (
                "AI知识管理中心",
                lambda: self._navigate_to_page(
                    self.knowledge_management_tab, self._refresh_knowledge_management
                ),
            ),
            (
                "同步管理",
                lambda: self._navigate_to_page(
                    self.v085_knowledge_tab, self._refresh_v085_data
                ),
            ),
            ("备份恢复", self._open_backup_restore_panel),
        ):
            ttk.Button(entry_row, text=title, command=callback).pack(
                side="left", padx=(0, 8)
            )
        action_row = ttk.Frame(data)
        action_row.pack(fill="x")
        for title, callback in (
            ("数据状态检查", self._check_data_status),
            ("查看测试数据", self._view_test_data),
            ("检查正式库疑似测试残留", self._view_suspected_production_data),
            ("清理测试数据", self._cleanup_test_data),
            ("备份当前环境", self._backup_databases),
        ):
            state = (
                "normal"
                if self.environment_manager is not None or title == "备份当前环境"
                else "disabled"
            )
            if title == "清理测试数据" and self.data_environment != PRODUCTION:
                state = "disabled"
            ttk.Button(
                action_row,
                text=title,
                command=lambda action=callback: self._run_action(action),
                state=state,
            ).pack(side="left", padx=(0, 8))

        v6_tools = ttk.Frame(data)
        v6_tools.pack(fill="x", pady=(8, 0))
        ttk.Label(v6_tools, text="V6辅助：", foreground="#5b6570").pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(
            v6_tools, text="AI代码查看助手", command=self._open_v6_code_insight
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            v6_tools, text="备份健康与恢复检查", command=self._show_v6_backup_health
        ).pack(side="left", padx=(0, 8))

        self.settings_test_tree = ttk.Treeview(
            data,
            columns=("type", "count", "created", "source", "is_test"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("type", "数据类型", 120),
            ("count", "数量", 70),
            ("created", "创建时间范围", 250),
            ("source", "来源标记", 190),
            ("is_test", "测试数据", 80),
        ):
            self.settings_test_tree.heading(key, text=title)
            self.settings_test_tree.column(
                key, width=width, anchor="center" if key in {"count", "is_test"} else "w"
            )
        self.settings_test_tree.pack(fill="x", pady=(10, 0))

        self.settings_data_status_var = tk.StringVar(
            value="点击“数据状态检查”查看数据库完整性；点击“查看测试数据”查看测试清单。"
        )
        ttk.Label(
            data,
            textvariable=self.settings_data_status_var,
            justify="left",
            wraplength=900,
            foreground="#5b6570",
        ).pack(fill="x", anchor="w", pady=(8, 0))

        advanced = ttk.LabelFrame(data, text="高级信息", padding=8)
        advanced.pack(fill="x", pady=(8, 0))
        self.settings_data_var = tk.StringVar()
        ttk.Label(
            advanced,
            textvariable=self.settings_data_var,
            justify="left",
            wraplength=900,
            foreground="#5b6570",
        ).pack(fill="x", anchor="w")
        self.settings_backup_var = tk.StringVar(value="尚未在本次运行中创建备份")
        ttk.Label(
            advanced,
            textvariable=self.settings_backup_var,
            foreground="#2e74b5",
            wraplength=900,
        ).pack(fill="x", anchor="w", pady=(8, 0))
        self._refresh_settings_data()

    def _open_game_version_manager(self) -> None:
        window = tk.Toplevel(self)
        window.title("游戏版本管理")
        window.geometry("850x540")
        window.transient(self)
        body = ttk.Frame(window, padding=10)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="历史分析永久绑定当时规则版本；切换当前版本不会改写旧分析。",
            foreground="#1f4e79",
        ).pack(anchor="w", pady=(0, 8))
        tree = ttk.Treeview(
            body,
            columns=("id", "code", "name", "released", "status", "source"),
            show="headings",
            height=13,
        )
        for key, title, width in (
            ("id", "ID", 55), ("code", "版本号", 120), ("name", "版本名称", 180),
            ("released", "更新时间", 100), ("status", "状态", 90), ("source", "来源", 240),
        ):
            tree.heading(key, text=title)
            tree.column(key, width=width)
        tree.pack(fill="both", expand=True)

        def refresh() -> None:
            tree.delete(*tree.get_children())
            for row in self.game_rule_repository.list_game_versions():
                tree.insert(
                    "", "end", iid=str(row["game_version_id"]),
                    values=(
                        row["game_version_id"], row["version_code"], row["version_name"],
                        row.get("released_at"), row.get("status"), row.get("source"),
                    ),
                )

        def add_version() -> None:
            code = simpledialog.askstring("新增游戏版本", "版本号：", parent=window)
            if not code:
                return
            name = simpledialog.askstring("新增游戏版本", "版本名称：", parent=window)
            if not name:
                return
            released = simpledialog.askstring(
                "新增游戏版本", "更新时间（YYYY-MM-DD）：", initialvalue=date.today().isoformat(), parent=window
            ) or ""
            source = simpledialog.askstring("新增游戏版本", "来源：", parent=window) or ""
            self.game_rule_repository.add_game_version(
                {
                    "version_code": code,
                    "version_name": name,
                    "released_at": released,
                    "source": source,
                    "impact": {"note": "新版本候选；规则变化需逐项确认"},
                },
                make_current=False,
            )
            refresh()

        def activate() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showwarning("请选择版本", "请先选择一条版本记录。", parent=window)
                return
            if not messagebox.askyesno(
                "确认切换",
                "只影响以后新生成的分析；历史分析保持原版本绑定。确认设为当前版本？",
                parent=window,
            ):
                return
            self.game_rule_repository.activate_game_version(int(selection[0]))
            self.advisor_chat_service.invalidate_analysis_caches(
                int(self.current_group_id) if self.current_group_id else 0
            ) if self.current_group_id else None
            refresh()

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="新增候选版本", command=add_version).pack(side="left")
        ttk.Button(buttons, text="设为当前版本", command=activate).pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text="刷新", command=refresh).pack(side="left", padx=(6, 0))
        refresh()

    def _open_backup_restore_panel(self) -> None:
        """Show the existing backup entry without performing an implicit write."""
        window = tk.Toplevel(self)
        window.title("备份恢复")
        window.geometry("620x260")
        window.transient(self)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame, text="数据备份与恢复", font=("Microsoft YaHei UI", 14, "bold")
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text=(
                "创建备份不会修改正式数据。恢复操作为高风险操作，继续保持停机检查、"
                "完整性验证和人工确认流程，不在页面打开时自动执行。"
            ),
            wraplength=560,
            justify="left",
            foreground="#5b6570",
        ).pack(anchor="w", pady=(8, 12))
        ttk.Label(
            frame,
            textvariable=self.settings_backup_var,
            wraplength=560,
            foreground="#2e74b5",
        ).pack(anchor="w", fill="x")
        actions = ttk.Frame(frame)
        actions.pack(fill="x", side="bottom")
        ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
        ttk.Button(
            actions,
            text="创建当前环境备份",
            command=lambda: self._run_action(self._backup_databases),
        ).pack(side="right", padx=(0, 8))

    def _refresh_settings_data(self) -> None:
        if not hasattr(self, "settings_data_var"):
            return
        paths = (
            ("账号数据", self.database_path),
            ("资料数据", self.knowledge_database_path),
            ("分析数据", self.analysis_database_path),
            ("导入审计", self.batch_import_database_path),
            ("资料分析", self.content_analysis_database_path),
        )
        self.settings_data_var.set(
            "本机数据位置（高级）：\n"
            + "\n".join(f"{label}：{path}" for label, path in paths)
        )

    def _backup_databases(self) -> None:
        if self.environment_manager is not None:
            result = self.environment_manager.backup_environment(
                self.data_environment, reason="设置页面手动备份"
            )
            self.settings_backup_var.set(
                f"备份完成：{result['backup_path']}（{result['database_count']}个数据库）"
            )
            self._success(
                f"已备份{ENVIRONMENT_LABELS[self.data_environment]}："
                f"{result['database_count']}个数据库"
            )
            return
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup_dir = self.database_path.parent / "backups" / timestamp
        backup_dir.mkdir(parents=True, exist_ok=False)
        copied = 0
        for source in (
            self.database_path,
            self.knowledge_database_path,
            self.analysis_database_path,
            self.batch_import_database_path,
            self.content_analysis_database_path,
        ):
            if not source.exists():
                continue
            destination = backup_dir / source.name
            source_connection = sqlite3.connect(source)
            destination_connection = sqlite3.connect(destination)
            try:
                source_connection.backup(destination_connection)
            finally:
                destination_connection.close()
                source_connection.close()
            copied += 1
        if copied == 0:
            backup_dir.rmdir()
            raise ValidationError("当前没有可备份的数据库文件")
        self.settings_backup_var.set(f"备份完成：{backup_dir}（{copied}个数据库）")
        self._success(f"已备份{copied}个数据库到：{backup_dir}")

    def _view_test_data(self) -> None:
        if self.environment_manager is None:
            raise ValidationError("自定义数据库路径模式不支持测试沙盒管理")
        rows = self.environment_manager.list_data_rows(TEST)
        for item in self.settings_test_tree.get_children():
            self.settings_test_tree.delete(item)
        for index, row in enumerate(rows):
            self.settings_test_tree.insert(
                "",
                "end",
                iid=f"test-data-{index}",
                values=(
                    row["data_type"],
                    row["count"],
                    row["created_range"],
                    row["source_tag"],
                    "是" if row["is_test"] else "否",
                ),
            )
        total = sum(int(row["count"]) for row in rows)
        events = self.environment_manager.list_audit_events(limit=5)
        cleanup_events = [row for row in events if row["event_type"] == "TEST_CLEANUP"]
        cleanup_note = (
            f"最近清理：{cleanup_events[0]['created_at']}，{cleanup_events[0]['summary']}"
            if cleanup_events else "尚无测试数据清理记录"
        )
        self.settings_data_status_var.set(
            f"测试沙盒共{total}条分类记录。{cleanup_note}"
        )

    def _check_data_status(self) -> None:
        if self.environment_manager is None:
            paths = (
                self.database_path,
                self.knowledge_database_path,
                self.analysis_database_path,
                self.batch_import_database_path,
                self.content_analysis_database_path,
            )
            statuses = []
            for path in paths:
                with sqlite3.connect(path) as connection:
                    statuses.append(f"{path.name}：{connection.execute('PRAGMA integrity_check').fetchone()[0]}")
            self.settings_data_status_var.set("；".join(statuses))
            return
        status = self.environment_manager.status_check(self.data_environment)
        problems = [
            row for row in status["files"]
            if row["exists"] and str(row["integrity"]).lower() != "ok"
        ]
        existing = sum(1 for row in status["files"] if row["exists"])
        result = "正常" if not problems else f"发现{len(problems)}个异常数据库"
        self.settings_data_status_var.set(
            f"{status['environment_label']}检查结果：{result}；"
            f"数据库{existing}/4个；分类记录{status['total_records']}条；"
            f"检查时间：{status['checked_at']}"
        )
        self._success(f"数据状态检查完成：{result}")

    def _view_suspected_production_data(self) -> None:
        if self.environment_manager is None:
            raise ValidationError("自定义数据库路径模式不支持正式库残留检查")
        rows = self.environment_manager.scan_suspected_production_test_data()
        for item in self.settings_test_tree.get_children():
            self.settings_test_tree.delete(item)
        for index, row in enumerate(rows):
            self.settings_test_tree.insert(
                "",
                "end",
                iid=f"production-suspect-{index}",
                values=(
                    f"疑似组合 #{row['group_id']}",
                    row["account_count"],
                    row["created_at"],
                    f"{row['group_name']}｜{'；'.join(row['reasons'])}",
                    "待人工确认",
                ),
            )
        if rows:
            self.settings_data_status_var.set(
                f"发现{len(rows)}个疑似早期测试组合。这里只做只读报告，"
                "不会自动删除正式数据；请核对组合名称、账号和来源后再决定。"
            )
        else:
            self.settings_data_status_var.set("未发现带有未命名/测试标记的正式组合。")

    def _cleanup_test_data(self) -> None:
        if self.environment_manager is None:
            raise ValidationError("自定义数据库路径模式不支持测试沙盒清理")
        if self.data_environment != PRODUCTION:
            raise ValidationError("清理测试数据前必须先返回正式数据环境")
        preview = self.environment_manager.preview_test_cleanup()
        if preview["database_count"] == 0:
            raise ValidationError("测试沙盒当前没有可清理的数据")
        type_lines = [
            f"{row['data_type']}：{row['count']}条"
            for row in preview["data_rows"] if int(row["count"]) > 0
        ]
        first_confirmed = messagebox.askyesno(
            "第一次确认：仅清理测试沙盒",
            "即将清理测试沙盒：\n"
            f"数据库：{preview['database_count']}个\n"
            f"分类记录：{preview['total_records']}条\n"
            + ("\n".join(type_lines[:10]) if type_lines else "没有业务记录")
            + "\n\n正式数据不会参与本次操作。是否继续？",
            parent=self,
        )
        if not first_confirmed:
            self.settings_data_status_var.set("已取消测试数据清理")
            return
        confirmation = simpledialog.askstring(
            "第二次确认",
            f"请输入“{CLEAR_TEST_CONFIRMATION}”后继续。\n测试数据库会移入可恢复备份目录。",
            parent=self,
        )
        if confirmation is None:
            self.settings_data_status_var.set("已取消测试数据清理")
            return
        try:
            result = self.environment_manager.clear_test_data(
                preview_token=preview["preview_token"],
                confirmation_text=confirmation,
                active_environment=self.data_environment,
            )
        except EnvironmentSafetyError as exc:
            raise ValidationError(str(exc)) from exc
        self._view_test_data()
        self.settings_data_status_var.set(
            f"测试沙盒已清理：{result['database_count']}个数据库，"
            f"{result['total_records']}条分类记录；可恢复备份：{result['backup_path']}"
        )
        self._success("测试沙盒清理完成；正式数据未访问")

    def _restart_in_environment(self, target_environment: str) -> None:
        if self.environment_manager is None:
            raise ValidationError("自定义数据库路径模式不能切换数据环境")
        target_label = ENVIRONMENT_LABELS[target_environment]
        confirmed = messagebox.askyesno(
            "切换数据环境",
            f"软件将重新打开并切换到“{target_label}”。是否继续？",
            parent=self,
        )
        if not confirmed:
            return
        launcher = Path(__file__).resolve().parents[2] / "run_account_manager.py"
        subprocess.Popen(
            [sys.executable, str(launcher), "--environment", target_environment],
            cwd=str(launcher.parent),
        )
        self.destroy()

    @staticmethod
    def _add_entry(parent, row, column, label, variable, *, width=24, columnspan=1):
        ttk.Label(parent, text=label).grid(
            row=row, column=column * 2, sticky="e", padx=(4, 6), pady=5
        )
        entry = ttk.Entry(parent, textvariable=variable, width=width)
        entry.grid(
            row=row,
            column=column * 2 + 1,
            columnspan=columnspan,
            sticky="ew",
            padx=(0, 12),
            pady=5,
        )
        return entry

    @staticmethod
    def _set_text(widget: tk.Text, value: Any) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", _display_value(value))

    @staticmethod
    def _get_text(widget: tk.Text) -> str:
        return widget.get("1.0", "end-1c").strip()

    def _dual_from_yuan(self, value: Any) -> str:
        if value in (None, ""):
            return "未填"
        rate = self.analysis_repository.get_exchange_rate()
        return format_dual_price(
            cny_to_game_coin(value, rate), value, input_currency="CNY"
        )

    def _dual_from_coin(self, value: Any) -> str:
        if value in (None, ""):
            return "未填"
        return format_dual_price(float(value), rate=self.analysis_repository.get_exchange_rate())

    def _investment_display(self, record: dict[str, Any]) -> str:
        rate = self.analysis_repository.get_exchange_rate()
        game_coin = float(record.get("game_coin_cost_wan") or 0)
        cash = float(record.get("cash_cost_yuan") or 0)
        if game_coin > 0:
            display = format_dual_price(game_coin, rate=rate)
            return display + (f"；另现金{cash:g}元" if cash > 0 else "")
        if cash > 0:
            return self._dual_from_yuan(cash)
        return "0万游戏币（≈0元）"

    @staticmethod
    def _optional_int(value: str, label: str) -> int | None:
        text = value.strip()
        if not text:
            return None
        try:
            number = int(text)
        except ValueError as exc:
            raise ValidationError(f"{label}必须填写整数") from exc
        if number < 0:
            raise ValidationError(f"{label}不能小于0")
        return number

    @staticmethod
    def _optional_float(value: str, label: str) -> float | None:
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError as exc:
            raise ValidationError(f"{label}必须填写数字") from exc
        if number < 0:
            raise ValidationError(f"{label}不能小于0")
        return number

    def _run_action(self, action) -> None:
        try:
            action()
        except ValidationError as exc:
            messagebox.showwarning("请检查录入内容", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("保存失败", f"发生未预期错误：{exc}", parent=self)

    def _submit_background(
        self,
        worker: Callable[[], Any],
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        """Run slow work outside Tk's event thread and marshal its result safely."""

        if self._destroying:
            return

        def run() -> None:
            try:
                value = worker()
            except Exception as exc:  # UI decides how much detail to expose.
                self._background_results.put((on_success, on_error, None, exc))
            else:
                self._background_results.put((on_success, on_error, value, None))

        thread = threading.Thread(target=run, daemon=True, name="mh-assistant-worker")
        self._background_threads.add(thread)
        thread.start()

    def _drain_background_results(self) -> None:
        """Apply completed worker results on the Tk thread without blocking input."""
        try:
            while True:
                on_success, on_error, value, error = self._background_results.get_nowait()
                if error is None:
                    if on_success is not None:
                        on_success(value)
                elif on_error is not None:
                    on_error(error)
                else:
                    self.status_var.set(f"后台读取失败：{error}")
        except queue.Empty:
            pass
        # Worker threads remove themselves too early if cleanup happens in the
        # worker's ``finally`` block: the function frame can still own an
        # SQLite connection for a few instructions after that removal.  Keep
        # completed threads registered until the Tk thread observes and joins
        # them, so application shutdown never races Windows file deletion.
        for thread in tuple(self._background_threads):
            if not thread.is_alive():
                thread.join(timeout=0)
                self._background_threads.discard(thread)
        if self.winfo_exists():
            self.after(50, self._drain_background_results)

    def _mark_page_refreshed(self, frame: ttk.Frame) -> None:
        self._page_refresh_times[str(frame)] = time.monotonic()

    def _invalidate_analysis_caches(self, group_id: int | None = None) -> None:
        if group_id is None:
            self._home_payload_cache.clear()
            self._panorama_cache.clear()
        else:
            self._home_payload_cache.pop(int(group_id), None)
            self._panorama_cache.clear()
        if hasattr(self, "guide_center_service"):
            self.guide_center_service.invalidate(group_id)
        if hasattr(self, "ai_advisor_context_service"):
            self.ai_advisor_context_service.invalidate(group_id)

    def _continue_guide_in_ai(self, guide: dict[str, Any]) -> None:
        """Open the existing chat window with guide and current-account context."""

        self._pending_ai_quick_question = (
            f"请结合当前五开最新确认事实，继续分析攻略《{guide.get('title')}》。"
            f"攻略document_id：{guide.get('document_id')}。请说明适用条件、现有优势、"
            "实际差距、低成本准备方向和不确定信息，不要把缺失资料当成事实。"
        )
        self._open_ai_chat_window()

    def _success(self, message: str) -> None:
        self.status_var.set(message)

    def _require_group(self) -> int:
        if self.current_group_id is None:
            raise ValidationError("请先在“五开组合”页创建并选择组合")
        return self.current_group_id

    def _require_account(self) -> int:
        if self.current_account_id is None:
            raise ValidationError("请先在“账号档案”页录入并选择一个账号")
        return self.current_account_id

    # ----- group/profile selection -----

    def _refresh_groups(self, select_id: int | None = None) -> None:
        self._invalidate_analysis_caches(select_id or self.current_group_id)
        groups = self.repository.list_groups()
        self.group_display_to_id = {
            f"{group['group_name']}  ·  {group['server_name'] or '未填服务器'}": int(group["group_id"])
            for group in groups
        }
        self.group_combo["values"] = list(self.group_display_to_id)
        candidate_id = select_id or self.current_group_id
        chosen_display = next(
            (display for display, group_id in self.group_display_to_id.items() if group_id == candidate_id),
            None,
        )
        if chosen_display is None and self.group_display_to_id:
            preferred_group = max(
                groups,
                key=lambda item: (
                    len(self.repository.list_accounts(int(item["group_id"]))),
                    int(item["group_id"]),
                ),
            )
            chosen_display = next(
                display
                for display, group_id in self.group_display_to_id.items()
                if group_id == int(preferred_group["group_id"])
            )
        if chosen_display is None:
            self.group_combo.set("")
            self.current_group_id = None
        else:
            self.group_combo.set(chosen_display)
            self.current_group_id = self.group_display_to_id[chosen_display]
        self._refresh_group_tree(groups)
        self._load_group_form(self.current_group_id)
        self._refresh_accounts()
        self._refresh_investments()
        if hasattr(self, "third_stage_ui"):
            self.third_stage_ui.refresh_context()
        if hasattr(self, "realtime_update_ui"):
            self.realtime_update_ui.refresh_context()
        if hasattr(self, "home_tab"):
            self._refresh_home()

    def _on_group_combo(self, _event=None) -> None:
        self.current_group_id = self.group_display_to_id.get(self.group_combo.get())
        self._invalidate_analysis_caches(self.current_group_id)
        self.current_account_id = None
        self._load_group_form(self.current_group_id)
        self._refresh_accounts()
        self._refresh_investments()
        if hasattr(self, "third_stage_ui"):
            self.third_stage_ui.refresh_context()
        if hasattr(self, "realtime_update_ui"):
            self.realtime_update_ui.refresh_context()
        if hasattr(self, "home_tab"):
            self._refresh_home()

    def _refresh_accounts(self, select_id: int | None = None) -> None:
        if self.current_group_id is not None:
            self._invalidate_analysis_caches(self.current_group_id)
        accounts = (
            self.repository.list_accounts(self.current_group_id)
            if self.current_group_id is not None
            else []
        )
        self.account_display_to_id = {
            f"{account['slot_no']}号 · {account['character_name']} · "
            f"{account['account_type']} · {account['sect'] or '未填门派'}": int(
                account["account_id"]
            )
            for account in accounts
        }
        self.account_combo["values"] = list(self.account_display_to_id)
        candidate_id = select_id or self.current_account_id
        chosen_display = next(
            (
                display
                for display, account_id in self.account_display_to_id.items()
                if account_id == candidate_id
            ),
            None,
        )
        if chosen_display is None and self.account_display_to_id:
            chosen_display = next(iter(self.account_display_to_id))
        if chosen_display is None:
            self.account_combo.set("")
            self.current_account_id = None
        else:
            self.account_combo.set(chosen_display)
            self.current_account_id = self.account_display_to_id[chosen_display]
        self._refresh_account_tree(accounts)
        self._refresh_investment_account_combo(accounts)
        self._refresh_batch_account_combo(accounts)
        self._load_selected_account_data()
        self._refresh_personal_link_label()
        self._refresh_panorama_versions()
        if hasattr(self, "realtime_update_ui"):
            self.realtime_update_ui.refresh_context()
        if hasattr(self, "home_tab"):
            self._refresh_home()

    def _on_account_combo(self, _event=None) -> None:
        account_id = self.account_display_to_id.get(self.account_combo.get())
        if account_id is None:
            return
        if hasattr(self, "panorama_version_combo"):
            self._select_panorama_account(int(account_id))
        else:
            self.current_account_id = int(account_id)

    def _load_selected_account_data(self) -> None:
        if self.current_account_id is None:
            self.version_var.set("当前状态：尚无资料")
            self._clear_snapshot_forms()
            return
        account = self.repository.get_account(self.current_account_id)
        if account:
            self.account_vars["slot_no"].set(_display_value(account["slot_no"]))
            self.account_vars["character_name"].set(account["character_name"])
            self.account_vars["sect"].set(account["sect"])
            self.account_vars["role_position"].set(account["role_position"])
            self.account_vars["account_type"].set(account["account_type"])
            self.account_vars["status"].set(ACCOUNT_STATUS_LABELS[account["status"]])
            self.account_vars["current_estimated_value_yuan"].set(
                _display_value(account["current_estimated_value_yuan"])
            )
            self._set_text(self.account_notes, account["notes"])
        snapshot = self.repository.get_latest_snapshot(self.current_account_id)
        if snapshot is None:
            self.version_var.set("当前状态：尚无资料")
            self._clear_snapshot_forms()
            return
        self.version_var.set("当前状态：已读取最新资料")
        self._load_character_snapshot(snapshot.get("character", {}))
        self.equipment_items = [dict(item) for item in snapshot.get("equipment", [])]
        self._refresh_equipment_tree()
        self.pet_items = [dict(item) for item in snapshot.get("pets", [])]
        self._refresh_pet_tree()
        self._load_cultivation_snapshot(snapshot.get("cultivation", {}))
        self._load_resource_snapshot(snapshot.get("resources", {}))

    def _clear_snapshot_forms(self) -> None:
        self._load_character_snapshot({})
        self.equipment_items = []
        self._refresh_equipment_tree()
        self.pet_items = []
        self._refresh_pet_tree()
        self._load_cultivation_snapshot({})
        self._load_resource_snapshot({})

    # ----- group tab -----

    def _build_group_tab(self) -> None:
        form = ttk.LabelFrame(
            self.group_tab, text="五开组合信息", style="Section.TLabelframe", padding=10
        )
        form.pack(fill="x")
        self.group_vars = {
            key: tk.StringVar()
            for key in (
                "group_name",
                "server_name",
                "game_mode",
                "daily_minutes",
                "sale_horizon_months",
                "cash_budget_yuan",
            )
        }
        self._add_entry(form, 0, 0, "组合名称*", self.group_vars["group_name"])
        self._add_entry(form, 0, 1, "服务器", self.group_vars["server_name"])
        self._add_entry(form, 0, 2, "主要玩法", self.group_vars["game_mode"])
        self._add_entry(form, 1, 0, "每日分钟", self.group_vars["daily_minutes"])
        self._add_entry(form, 1, 1, "预计出售（月）", self.group_vars["sale_horizon_months"])
        self._add_entry(form, 1, 2, "现金预算（元）", self.group_vars["cash_budget_yuan"])
        ttk.Label(form, text="备注").grid(row=2, column=0, sticky="ne", padx=(4, 6), pady=5)
        self.group_notes = tk.Text(form, height=3, wrap="word", font=("Microsoft YaHei UI", 10))
        self.group_notes.grid(row=2, column=1, columnspan=5, sticky="ew", padx=(0, 12), pady=5)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        buttons = ttk.Frame(form)
        buttons.grid(row=3, column=1, columnspan=5, sticky="w", pady=(8, 2))
        ttk.Button(buttons, text="新建组合", command=self._new_group_form).pack(side="left")
        ttk.Button(
            buttons, text="保存组合", command=lambda: self._run_action(self._save_group)
        ).pack(side="left", padx=8)

        list_frame = ttk.LabelFrame(
            self.group_tab, text="已保存组合", style="Section.TLabelframe", padding=8
        )
        list_frame.pack(fill="both", expand=True, pady=(12, 0))
        self.group_tree = ttk.Treeview(
            list_frame,
            columns=("id", "name", "server", "mode", "accounts", "budget"),
            show="headings",
            selectmode="browse",
        )
        headings = {
            "id": "编号",
            "name": "组合名称",
            "server": "服务器",
            "mode": "玩法",
            "accounts": "账号数",
            "budget": "现金预算",
        }
        widths = {"id": 70, "name": 220, "server": 150, "mode": 200, "accounts": 90, "budget": 120}
        for key, title in headings.items():
            self.group_tree.heading(key, text=title)
            self.group_tree.column(key, width=widths[key], anchor="center")
        self.group_tree.pack(fill="both", expand=True)
        self.group_tree.bind("<<TreeviewSelect>>", self._on_group_tree_select)

    def _new_group_form(self) -> None:
        self.editing_group_id = None
        for variable in self.group_vars.values():
            variable.set("")
        self._set_text(self.group_notes, "")
        self.status_var.set("正在新建五开组合")

    def _load_group_form(self, group_id: int | None) -> None:
        if group_id is None:
            self._new_group_form()
            return
        group = self.repository.get_group(group_id)
        if group is None:
            return
        self.editing_group_id = group_id
        for key, variable in self.group_vars.items():
            variable.set(_display_value(group[key]))
        self._set_text(self.group_notes, group["notes"])

    def _save_group(self) -> None:
        payload = {
            "group_name": self.group_vars["group_name"].get(),
            "server_name": self.group_vars["server_name"].get(),
            "game_mode": self.group_vars["game_mode"].get(),
            "daily_minutes": self._optional_int(
                self.group_vars["daily_minutes"].get(), "每日分钟"
            ),
            "sale_horizon_months": self._optional_int(
                self.group_vars["sale_horizon_months"].get(), "预计出售周期"
            ),
            "cash_budget_yuan": self._optional_float(
                self.group_vars["cash_budget_yuan"].get(), "现金预算"
            ),
            "notes": self._get_text(self.group_notes),
        }
        if self.editing_group_id is None:
            group_id = self.repository.create_group(payload)
            action = "新建"
        else:
            group_id = self.editing_group_id
            self.repository.update_group(group_id, payload)
            action = "更新"
        self._refresh_groups(group_id)
        self._success(f"已{action}五开组合：{payload['group_name']}")

    def _refresh_group_tree(self, groups: list[dict[str, Any]]) -> None:
        for item in self.group_tree.get_children():
            self.group_tree.delete(item)
        for group in groups:
            self.group_tree.insert(
                "",
                "end",
                iid=str(group["group_id"]),
                values=(
                    group["group_id"],
                    group["group_name"],
                    group["server_name"],
                    group["game_mode"],
                    f"{group['account_count']}（参战{group['combat_account_count']} / 辅助{group['auxiliary_account_count']}）",
                    _display_value(group["cash_budget_yuan"]),
                ),
            )

    def _on_group_tree_select(self, _event=None) -> None:
        selection = self.group_tree.selection()
        if not selection:
            return
        group_id = int(selection[0])
        display = next(
            (text for text, value in self.group_display_to_id.items() if value == group_id), ""
        )
        if display:
            self.group_combo.set(display)
            self.current_group_id = group_id
            self.current_account_id = None
            self._load_group_form(group_id)
            self._refresh_accounts()
            self._refresh_investments()

    # ----- account tab -----

    def _build_account_tab(self) -> None:
        form = ttk.LabelFrame(
            self.account_tab, text="五开号位档案", style="Section.TLabelframe", padding=10
        )
        form.pack(fill="x")
        self.account_vars = {
            key: tk.StringVar()
            for key in (
                "slot_no",
                "character_name",
                "sect",
                "role_position",
                "account_type",
                "status",
                "current_estimated_value_yuan",
            )
        }
        ttk.Label(form, text="号位*").grid(row=0, column=0, sticky="e", padx=(4, 6), pady=5)
        slot_combo = ttk.Combobox(
            form,
            textvariable=self.account_vars["slot_no"],
            values=tuple(str(value) for value in range(1, 21)),
            state="readonly",
            width=20,
        )
        slot_combo.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=5)
        self._add_entry(form, 0, 1, "角色名称*", self.account_vars["character_name"])
        self._add_entry(form, 0, 2, "门派", self.account_vars["sect"])
        self._add_entry(form, 1, 0, "队伍定位", self.account_vars["role_position"])
        ttk.Label(form, text="账号类型").grid(row=1, column=2, sticky="e", padx=(4, 6), pady=5)
        ttk.Combobox(
            form,
            textvariable=self.account_vars["account_type"],
            values=("参战账号", "辅助账号", "仓库账号", "摆摊账号"),
            state="readonly",
            width=22,
        ).grid(row=1, column=3, sticky="ew", padx=(0, 12), pady=5)
        ttk.Label(form, text="状态").grid(row=1, column=4, sticky="e", padx=(4, 6), pady=5)
        status_combo = ttk.Combobox(
            form,
            textvariable=self.account_vars["status"],
            values=list(ACCOUNT_STATUS_CODES),
            state="readonly",
            width=22,
        )
        status_combo.grid(row=1, column=5, sticky="ew", padx=(0, 12), pady=5)
        self._add_entry(
            form, 2, 0, "人工估值原值（元）", self.account_vars["current_estimated_value_yuan"]
        )
        ttk.Label(form, text="备注").grid(row=3, column=0, sticky="ne", padx=(4, 6), pady=5)
        self.account_notes = tk.Text(form, height=3, wrap="word", font=("Microsoft YaHei UI", 10))
        self.account_notes.grid(row=3, column=1, columnspan=5, sticky="ew", padx=(0, 12), pady=5)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=1, columnspan=5, sticky="w", pady=(8, 2))
        ttk.Button(buttons, text="新开号位", command=self._new_account_form).pack(side="left")
        ttk.Button(
            buttons, text="保存账号档案", command=lambda: self._run_action(self._save_account)
        ).pack(side="left", padx=8)
        ttk.Label(buttons, text="安全提示：不要在这里填写账号密码。", foreground="#9c2f2f").pack(
            side="left", padx=12
        )

        list_frame = ttk.LabelFrame(
            self.account_tab, text="当前组合账号", style="Section.TLabelframe", padding=8
        )
        list_frame.pack(fill="both", expand=True, pady=(12, 0))
        self.account_tree = ttk.Treeview(
            list_frame,
            columns=("slot", "type", "name", "sect", "role", "status", "value", "version"),
            show="headings",
            selectmode="browse",
        )
        columns = (
            ("slot", "号位", 70),
            ("type", "账号类型", 100),
            ("name", "角色名称", 190),
            ("sect", "门派", 130),
            ("role", "队伍定位", 220),
            ("status", "状态", 110),
            ("value", "人工估值（游戏币优先）", 210),
            ("version", "快照版本", 100),
        )
        for key, title, width in columns:
            self.account_tree.heading(key, text=title)
            self.account_tree.column(key, width=width, anchor="center")
        self.account_structure_summary_var = tk.StringVar(value="参战账号列表：无\n辅助账号列表：无")
        ttk.Label(
            list_frame,
            textvariable=self.account_structure_summary_var,
            wraplength=1100,
        ).pack(fill="x", anchor="w", pady=(0, 6))
        self.account_tree.pack(fill="both", expand=True)
        self.account_tree.bind("<<TreeviewSelect>>", self._on_account_tree_select)
        self._new_account_form()

    def _new_account_form(self) -> None:
        used_slots = {
            int(account["slot_no"])
            for account in (
                self.repository.list_accounts(self.current_group_id)
                if self.current_group_id is not None
                else []
            )
        }
        next_slot = next((slot for slot in range(1, 100) if slot not in used_slots), 1)
        self.account_vars["slot_no"].set(str(next_slot))
        for key in (
            "character_name",
            "sect",
            "role_position",
            "current_estimated_value_yuan",
        ):
            self.account_vars[key].set("")
        self.account_vars["status"].set("正常使用")
        self.account_vars["account_type"].set("参战账号")
        self._set_text(self.account_notes, "")

    def _save_account(self) -> None:
        group_id = self._require_group()
        slot_text = self.account_vars["slot_no"].get().strip()
        if not slot_text:
            raise ValidationError("请选择账号号位")
        account_id = self.repository.upsert_account(
            group_id,
            int(slot_text),
            {
                "character_name": self.account_vars["character_name"].get(),
                "sect": self.account_vars["sect"].get(),
                "role_position": self.account_vars["role_position"].get(),
                "account_type": self.account_vars["account_type"].get(),
                "status": ACCOUNT_STATUS_CODES.get(
                    self.account_vars["status"].get(), "ACTIVE"
                ),
                "current_estimated_value_yuan": self._optional_float(
                    self.account_vars["current_estimated_value_yuan"].get(), "人工估值"
                ),
                "notes": self._get_text(self.account_notes),
            },
        )
        self._refresh_accounts(account_id)
        self._refresh_groups(group_id)
        self._success(f"已保存{slot_text}号账号档案")

    def _refresh_account_tree(self, accounts: list[dict[str, Any]]) -> None:
        for item in self.account_tree.get_children():
            self.account_tree.delete(item)
        for account in accounts:
            self.account_tree.insert(
                "",
                "end",
                iid=str(account["account_id"]),
                values=(
                    account["slot_no"],
                    account["account_type"],
                    account["character_name"],
                    account["sect"],
                    account["role_position"],
                    ACCOUNT_STATUS_LABELS[account["status"]],
                    self._dual_from_yuan(account["current_estimated_value_yuan"]),
                    f"V{account['latest_version']}" if account["latest_version"] else "无",
                ),
            )
        combat = [
            f"{row['slot_no']}号{row['character_name']}"
            for row in accounts if row["account_type"] == "参战账号"
        ]
        auxiliary = [
            f"{row['slot_no']}号{row['character_name']}（{row['account_type']}）"
            for row in accounts if row["account_type"] != "参战账号"
        ]
        self.account_structure_summary_var.set(
            "参战账号列表：" + ("、".join(combat) or "无") + "\n"
            "辅助账号列表：" + ("、".join(auxiliary) or "无")
        )

    def _on_account_tree_select(self, _event=None) -> None:
        selection = self.account_tree.selection()
        if not selection:
            return
        account_id = int(selection[0])
        display = next(
            (text for text, value in self.account_display_to_id.items() if value == account_id), ""
        )
        if display:
            self.account_combo.set(display)
            self.current_account_id = account_id
            self._load_selected_account_data()

    # ----- character tab -----

    def _build_character_tab(self) -> None:
        form = ttk.LabelFrame(
            self.character_tab, text="人物当前属性", style="Section.TLabelframe", padding=12
        )
        form.pack(fill="x")
        labels = {
            "level": "等级",
            "hp": "气血",
            "mp": "魔法",
            "damage": "伤害",
            "spell_damage": "法伤",
            "defense": "防御",
            "speed": "速度",
            "spell_defense": "法防",
            "fixed_damage": "固伤",
            "healing": "治疗",
            "strength": "力量",
            "magic": "魔力",
            "constitution": "体质",
            "endurance": "耐力",
            "agility": "敏捷",
        }
        self.character_vars = {key: tk.StringVar() for key in labels}
        for index, (key, label) in enumerate(labels.items()):
            row, column = divmod(index, 5)
            self._add_entry(form, row, column, label, self.character_vars[key], width=13)
        for column in (1, 3, 5, 7, 9):
            form.columnconfigure(column, weight=1)
        ttk.Label(form, text="其他关键属性").grid(
            row=3, column=0, sticky="ne", padx=(4, 6), pady=8
        )
        self.character_other = tk.Text(
            form, height=5, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.character_other.grid(row=3, column=1, columnspan=9, sticky="ew", pady=8)
        bottom = ttk.Frame(form)
        bottom.grid(row=4, column=1, columnspan=9, sticky="ew", pady=(6, 0))
        ttk.Label(bottom, text="快照备注").pack(side="left")
        self.character_note_var = tk.StringVar()
        ttk.Entry(bottom, textvariable=self.character_note_var, width=55).pack(
            side="left", padx=8
        )
        ttk.Button(
            bottom,
            text="保存角色属性快照",
            command=lambda: self._run_action(self._save_character),
        ).pack(side="left")
        ttk.Label(
            self.character_tab,
            text="每次保存都会生成新版本，旧属性不会被覆盖。",
            foreground="#5b6570",
        ).pack(anchor="w", pady=12)

    def _load_character_snapshot(self, payload: dict[str, Any]) -> None:
        for key, variable in self.character_vars.items():
            variable.set(_display_value(payload.get(key)))
        self._set_text(self.character_other, payload.get("other_attributes", ""))

    def _save_character(self) -> None:
        account_id = self._require_account()
        payload = {
            key: self._optional_int(variable.get(), label)
            for (key, variable), label in zip(
                self.character_vars.items(),
                (
                    "等级",
                    "气血",
                    "魔法",
                    "伤害",
                    "法伤",
                    "防御",
                    "速度",
                    "法防",
                    "固伤",
                    "治疗",
                    "力量",
                    "魔力",
                    "体质",
                    "耐力",
                    "敏捷",
                ),
            )
        }
        payload["other_attributes"] = self._get_text(self.character_other)
        result = self.repository.save_sections_snapshot(
            account_id,
            {"character": payload},
            snapshot_note=self.character_note_var.get(),
        )
        self.character_note_var.set("")
        self._refresh_accounts(account_id)
        self._success(f"角色属性已保存为V{result['version_no']}")

    # ----- equipment tab -----

    def _build_equipment_tab(self) -> None:
        form = ttk.LabelFrame(
            self.equipment_tab, text="装备摘要编辑", style="Section.TLabelframe", padding=8
        )
        form.pack(fill="x")
        equipment_keys = (
            "slot",
            "item_name",
            "item_level",
            "primary_stats",
            "special_effects",
            "set_effect",
            "gem_summary",
            "repair_summary",
            "acquisition_cost_yuan",
            "estimated_value_yuan",
            "notes",
        )
        self.equipment_vars = {key: tk.StringVar() for key in equipment_keys}
        ttk.Label(form, text="装备部位*").grid(row=0, column=0, sticky="e", padx=(4, 6), pady=4)
        ttk.Combobox(
            form,
            textvariable=self.equipment_vars["slot"],
            values=EQUIPMENT_SLOTS,
            state="readonly",
            width=22,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4)
        self._add_entry(form, 0, 1, "装备名称", self.equipment_vars["item_name"])
        self._add_entry(form, 0, 2, "等级", self.equipment_vars["item_level"])
        self._add_entry(form, 1, 0, "主要属性", self.equipment_vars["primary_stats"])
        self._add_entry(form, 1, 1, "特技/特效", self.equipment_vars["special_effects"])
        self._add_entry(form, 1, 2, "套装", self.equipment_vars["set_effect"])
        self._add_entry(form, 2, 0, "宝石摘要", self.equipment_vars["gem_summary"])
        self._add_entry(form, 2, 1, "耐久/修理", self.equipment_vars["repair_summary"])
        self._add_entry(form, 2, 2, "成本原值（元）", self.equipment_vars["acquisition_cost_yuan"])
        self._add_entry(form, 3, 0, "估值原值（元）", self.equipment_vars["estimated_value_yuan"])
        self._add_entry(form, 3, 1, "备注", self.equipment_vars["notes"], columnspan=3)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=1, columnspan=5, sticky="w", pady=(6, 2))
        ttk.Button(
            buttons,
            text="加入/更新列表",
            command=lambda: self._run_action(self._stage_equipment),
        ).pack(side="left")
        ttk.Button(buttons, text="清空编辑框", command=self._clear_equipment_editor).pack(
            side="left", padx=8
        )
        ttk.Button(buttons, text="移除所选", command=self._remove_equipment).pack(side="left")
        ttk.Button(
            buttons,
            text="保存整套装备快照",
            command=lambda: self._run_action(self._save_equipment),
        ).pack(side="left", padx=18)

        list_frame = ttk.LabelFrame(
            self.equipment_tab, text="当前装备列表", style="Section.TLabelframe", padding=6
        )
        list_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.equipment_tree = ttk.Treeview(
            list_frame,
            columns=("slot", "name", "level", "stats", "calculated", "special", "cost", "value"),
            show="headings",
            selectmode="browse",
        )
        columns = (
            ("slot", "部位", 110),
            ("name", "装备名称", 170),
            ("level", "等级", 70),
            ("stats", "主要属性", 260),
            ("calculated", "公式计算后属性", 260),
            ("special", "特技/套装", 220),
            ("cost", "取得成本（游戏币优先）", 190),
            ("value", "人工估值（游戏币优先）", 190),
        )
        for key, title, width in columns:
            self.equipment_tree.heading(key, text=title)
            self.equipment_tree.column(key, width=width, anchor="center")
        self.equipment_tree.pack(fill="both", expand=True)
        self.equipment_tree.bind("<<TreeviewSelect>>", self._on_equipment_select)

    def _stage_equipment(self) -> None:
        slot = self.equipment_vars["slot"].get().strip()
        if not slot:
            raise ValidationError("请选择装备部位")
        item = {
            "slot": slot,
            "item_name": self.equipment_vars["item_name"].get().strip(),
            "item_level": self._optional_int(self.equipment_vars["item_level"].get(), "装备等级"),
            "primary_stats": self.equipment_vars["primary_stats"].get().strip(),
            "special_effects": self.equipment_vars["special_effects"].get().strip(),
            "set_effect": self.equipment_vars["set_effect"].get().strip(),
            "gem_summary": self.equipment_vars["gem_summary"].get().strip(),
            "repair_summary": self.equipment_vars["repair_summary"].get().strip(),
            "acquisition_cost_yuan": self._optional_float(
                self.equipment_vars["acquisition_cost_yuan"].get(), "取得成本"
            ),
            "estimated_value_yuan": self._optional_float(
                self.equipment_vars["estimated_value_yuan"].get(), "人工估值"
            ),
            "notes": self.equipment_vars["notes"].get().strip(),
        }
        existing = next(
            (index for index, candidate in enumerate(self.equipment_items) if candidate["slot"] == slot),
            None,
        )
        if existing is None:
            self.equipment_items.append(item)
        else:
            self.equipment_items[existing] = item
        self._refresh_equipment_tree()
        self._clear_equipment_editor()
        self._success(f"{slot}已加入装备列表，点击“保存整套装备快照”后写入数据库")

    def _clear_equipment_editor(self) -> None:
        for variable in self.equipment_vars.values():
            variable.set("")

    def _refresh_equipment_tree(self) -> None:
        for item in self.equipment_tree.get_children():
            self.equipment_tree.delete(item)
        for index, equipment in enumerate(self.equipment_items):
            calculated = self.equipment_effect_calculator.calculate_item(equipment)
            calculated_text = format_contributions(
                calculated.get("total_contributions") or {}
            )
            self.equipment_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    equipment.get("slot", ""),
                    equipment.get("item_name", ""),
                    _display_value(equipment.get("item_level")),
                    equipment.get("primary_stats", ""),
                    calculated_text,
                    " / ".join(
                        value
                        for value in (
                            equipment.get("special_effects", ""),
                            equipment.get("set_effect", ""),
                        )
                        if value
                    ),
                    self._dual_from_yuan(equipment.get("acquisition_cost_yuan")),
                    self._dual_from_yuan(equipment.get("estimated_value_yuan")),
                ),
            )

    def _on_equipment_select(self, _event=None) -> None:
        selection = self.equipment_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index >= len(self.equipment_items):
            return
        item = self.equipment_items[index]
        for key, variable in self.equipment_vars.items():
            variable.set(_display_value(item.get(key)))

    def _remove_equipment(self) -> None:
        selection = self.equipment_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index < len(self.equipment_items):
            removed = self.equipment_items.pop(index)
            self._refresh_equipment_tree()
            self._success(f"已从待保存列表移除：{removed.get('slot', '')}")

    def _save_equipment(self) -> None:
        account_id = self._require_account()
        latest = self.repository.get_latest_snapshot(account_id) or {}
        sections, patch_origins, projection = self._prepare_equipment_snapshot_update(
            account_id, latest, self.equipment_items
        )
        result = self.repository.save_sections_snapshot(
            account_id,
            sections,
            snapshot_note="装备摘要更新；人物面板按已确认装备公式同步差额",
            asset_patch_origin_keys=patch_origins,
        )
        self._refresh_accounts(account_id)
        delta_text = format_contributions(projection.get("deltas") or {})
        self._success(
            f"整套装备已保存为V{result['version_no']}｜面板变化：{delta_text}"
        )

    def _prepare_equipment_snapshot_update(
        self,
        account_id: int,
        latest: Mapping[str, Any],
        target_equipment: Sequence[Mapping[str, Any]],
    ) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
        """Build an equipment snapshot and formula-derived panel delta."""
        current_equipment = [dict(item) for item in latest.get("equipment") or []]
        target = [dict(item) for item in target_equipment]
        character = dict(latest.get("character") or {})
        account = dict(latest.get("account") or latest.get("identity") or {})
        projection = self.equipment_effect_calculator.apply_panel_projection(
            character, current_equipment, target, account=account
        )
        sections: dict[str, Any] = {"equipment": target}
        if projection.get("field_changes"):
            sections["character"] = projection["character"]

        current_by_slot = {
            str(item.get("slot") or ""): item for item in current_equipment
            if str(item.get("slot") or "")
        }
        patch_origins: list[str] = []
        for item in target:
            slot = str(item.get("slot") or "")
            old = current_by_slot.get(slot)
            if old is None:
                continue
            old_name = str(old.get("item_name") or "").strip()
            new_name = str(item.get("item_name") or "").strip()
            if old_name == new_name:
                patch_origins.append(f"account:{int(account_id)}:equipment:{slot}")
        return sections, patch_origins, projection

    # ----- pet tab -----

    def _build_pet_tab(self) -> None:
        form = ttk.LabelFrame(
            self.pet_tab, text="宝宝摘要编辑", style="Section.TLabelframe", padding=8
        )
        form.pack(fill="x")
        pet_keys = (
            "pet_name",
            "pet_type",
            "pet_level",
            "growth",
            "qualification_summary",
            "skills_summary",
            "attribute_summary",
            "purpose",
            "acquisition_cost_yuan",
            "estimated_value_yuan",
            "notes",
        )
        self.pet_vars = {key: tk.StringVar() for key in pet_keys}
        self._add_entry(form, 0, 0, "宝宝名称*", self.pet_vars["pet_name"])
        self._add_entry(form, 0, 1, "类型", self.pet_vars["pet_type"])
        self._add_entry(form, 0, 2, "等级", self.pet_vars["pet_level"])
        self._add_entry(form, 1, 0, "成长", self.pet_vars["growth"])
        self._add_entry(form, 1, 1, "资质摘要", self.pet_vars["qualification_summary"])
        self._add_entry(form, 1, 2, "技能摘要", self.pet_vars["skills_summary"])
        self._add_entry(form, 2, 0, "属性摘要", self.pet_vars["attribute_summary"])
        self._add_entry(form, 2, 1, "主要用途", self.pet_vars["purpose"])
        self._add_entry(form, 2, 2, "成本原值（元）", self.pet_vars["acquisition_cost_yuan"])
        self._add_entry(form, 3, 0, "估值原值（元）", self.pet_vars["estimated_value_yuan"])
        self._add_entry(form, 3, 1, "备注", self.pet_vars["notes"], columnspan=3)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=1, columnspan=5, sticky="w", pady=(6, 2))
        ttk.Button(
            buttons, text="加入/更新列表", command=lambda: self._run_action(self._stage_pet)
        ).pack(side="left")
        ttk.Button(buttons, text="清空编辑框", command=self._clear_pet_editor).pack(
            side="left", padx=8
        )
        ttk.Button(buttons, text="移除所选", command=self._remove_pet).pack(side="left")
        ttk.Button(
            buttons,
            text="保存全部宝宝快照",
            command=lambda: self._run_action(self._save_pets),
        ).pack(side="left", padx=18)

        list_frame = ttk.LabelFrame(
            self.pet_tab, text="当前宝宝列表", style="Section.TLabelframe", padding=6
        )
        list_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.pet_tree = ttk.Treeview(
            list_frame,
            columns=("name", "type", "level", "growth", "skills", "purpose", "cost", "value"),
            show="headings",
            selectmode="browse",
        )
        columns = (
            ("name", "名称", 150),
            ("type", "类型", 100),
            ("level", "等级", 70),
            ("growth", "成长", 80),
            ("skills", "技能摘要", 280),
            ("purpose", "用途", 150),
            ("cost", "取得成本（游戏币优先）", 190),
            ("value", "人工估值（游戏币优先）", 190),
        )
        for key, title, width in columns:
            self.pet_tree.heading(key, text=title)
            self.pet_tree.column(key, width=width, anchor="center")
        self.pet_tree.pack(fill="both", expand=True)
        self.pet_tree.bind("<<TreeviewSelect>>", self._on_pet_select)

    def _stage_pet(self) -> None:
        name = self.pet_vars["pet_name"].get().strip()
        if not name:
            raise ValidationError("宝宝名称不能为空")
        item = {
            "pet_name": name,
            "pet_type": self.pet_vars["pet_type"].get().strip(),
            "pet_level": self._optional_int(self.pet_vars["pet_level"].get(), "宝宝等级"),
            "growth": self._optional_float(self.pet_vars["growth"].get(), "成长"),
            "qualification_summary": self.pet_vars["qualification_summary"].get().strip(),
            "skills_summary": self.pet_vars["skills_summary"].get().strip(),
            "attribute_summary": self.pet_vars["attribute_summary"].get().strip(),
            "purpose": self.pet_vars["purpose"].get().strip(),
            "acquisition_cost_yuan": self._optional_float(
                self.pet_vars["acquisition_cost_yuan"].get(), "取得成本"
            ),
            "estimated_value_yuan": self._optional_float(
                self.pet_vars["estimated_value_yuan"].get(), "人工估值"
            ),
            "notes": self.pet_vars["notes"].get().strip(),
        }
        if self.pet_edit_index is None:
            self.pet_items.append(item)
        else:
            self.pet_items[self.pet_edit_index] = item
        self.pet_edit_index = None
        self._refresh_pet_tree()
        self._clear_pet_editor()
        self._success("宝宝已加入列表，点击“保存全部宝宝快照”后写入数据库")

    def _clear_pet_editor(self) -> None:
        self.pet_edit_index = None
        for variable in self.pet_vars.values():
            variable.set("")

    def _refresh_pet_tree(self) -> None:
        for item in self.pet_tree.get_children():
            self.pet_tree.delete(item)
        for index, pet in enumerate(self.pet_items):
            self.pet_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    pet.get("pet_name", ""),
                    pet.get("pet_type", ""),
                    _display_value(pet.get("pet_level")),
                    _display_value(pet.get("growth")),
                    pet.get("skills_summary", ""),
                    pet.get("purpose", ""),
                    self._dual_from_yuan(pet.get("acquisition_cost_yuan")),
                    self._dual_from_yuan(pet.get("estimated_value_yuan")),
                ),
            )

    def _on_pet_select(self, _event=None) -> None:
        selection = self.pet_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index >= len(self.pet_items):
            return
        self.pet_edit_index = index
        item = self.pet_items[index]
        for key, variable in self.pet_vars.items():
            variable.set(_display_value(item.get(key)))

    def _remove_pet(self) -> None:
        selection = self.pet_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index < len(self.pet_items):
            removed = self.pet_items.pop(index)
            self.pet_edit_index = None
            self._refresh_pet_tree()
            self._success(f"已从待保存列表移除：{removed.get('pet_name', '')}")

    def _save_pets(self) -> None:
        account_id = self._require_account()
        result = self.repository.save_sections_snapshot(
            account_id, {"pets": self.pet_items}, snapshot_note="宝宝摘要更新"
        )
        self._refresh_accounts(account_id)
        self._success(f"宝宝摘要已保存为V{result['version_no']}")

    # ----- cultivation/resource tab -----

    def _build_cultivation_tab(self) -> None:
        container = ttk.Frame(self.cultivation_tab)
        container.pack(fill="both", expand=True)
        cultivation_frame = ttk.LabelFrame(
            container, text="修炼与技能", style="Section.TLabelframe", padding=10
        )
        resource_frame = ttk.LabelFrame(
            container, text="当前资源", style="Section.TLabelframe", padding=10
        )
        cultivation_frame.pack(fill="x")
        resource_frame.pack(fill="x", pady=(10, 0))

        cultivation_labels = {
            "attack_cultivation": "攻击修炼",
            "spell_cultivation": "法术修炼",
            "defense_cultivation": "防御修炼",
            "resistance_cultivation": "抗法修炼",
            "pet_attack_cultivation": "宠攻修",
            "pet_spell_cultivation": "宠法修",
            "pet_defense_cultivation": "宠防修",
            "pet_resistance_cultivation": "宠抗修",
        }
        self.cultivation_vars = {key: tk.StringVar() for key in cultivation_labels}
        for index, (key, label) in enumerate(cultivation_labels.items()):
            row, column = divmod(index, 2)
            self._add_entry(
                cultivation_frame, row, column, label, self.cultivation_vars[key], width=15
            )
        for column in (1, 3):
            cultivation_frame.columnconfigure(column, weight=1)
        self.cultivation_school_var = tk.StringVar()
        self.cultivation_aux_var = tk.StringVar()
        self._add_entry(
            cultivation_frame, 4, 0, "门派技能摘要", self.cultivation_school_var, columnspan=3
        )
        self._add_entry(
            cultivation_frame, 5, 0, "辅助技能摘要", self.cultivation_aux_var, columnspan=3
        )
        ttk.Label(cultivation_frame, text="修炼备注").grid(
            row=6, column=0, sticky="ne", padx=(4, 6), pady=5
        )
        self.cultivation_notes = tk.Text(
            cultivation_frame, height=5, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.cultivation_notes.grid(row=6, column=1, columnspan=3, sticky="ew", pady=5)

        resource_labels = {
            "available_cash_yuan": "可用现金（元）",
            "game_coin_wan": "游戏币（万）",
            "reserve_coin_wan": "储备金（万）",
            "experience_wan": "经验（万）",
            "daily_minutes": "每日分钟",
            "weekly_hours": "每周小时",
        }
        self.resource_vars = {key: tk.StringVar() for key in resource_labels}
        for index, (key, label) in enumerate(resource_labels.items()):
            row, column = divmod(index, 2)
            self._add_entry(resource_frame, row, column, label, self.resource_vars[key], width=15)
        for column in (1, 3):
            resource_frame.columnconfigure(column, weight=1)
        self.resource_points_var = tk.StringVar()
        self.resource_inventory_var = tk.StringVar()
        self._add_entry(resource_frame, 3, 0, "积分摘要", self.resource_points_var, columnspan=3)
        self._add_entry(
            resource_frame, 4, 0, "可用物品摘要", self.resource_inventory_var, columnspan=3
        )
        ttk.Label(resource_frame, text="资源备注").grid(
            row=5, column=0, sticky="ne", padx=(4, 6), pady=5
        )
        self.resource_notes = tk.Text(
            resource_frame, height=5, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.resource_notes.grid(row=5, column=1, columnspan=3, sticky="ew", pady=5)

        bottom = ttk.Frame(self.cultivation_tab)
        bottom.pack(fill="x", pady=12)
        ttk.Label(bottom, text="快照备注").pack(side="left")
        self.cultivation_snapshot_note_var = tk.StringVar()
        ttk.Entry(bottom, textvariable=self.cultivation_snapshot_note_var, width=55).pack(
            side="left", padx=8
        )
        ttk.Button(
            bottom,
            text="保存修炼与资源快照",
            command=lambda: self._run_action(self._save_cultivation_resources),
        ).pack(side="left")

    def _load_cultivation_snapshot(self, payload: dict[str, Any]) -> None:
        for key, variable in self.cultivation_vars.items():
            variable.set(_display_value(payload.get(key)))
        self.cultivation_school_var.set(payload.get("school_skill_summary", ""))
        self.cultivation_aux_var.set(payload.get("auxiliary_skill_summary", ""))
        self._set_text(self.cultivation_notes, payload.get("notes", ""))

    def _load_resource_snapshot(self, payload: dict[str, Any]) -> None:
        for key, variable in self.resource_vars.items():
            variable.set(_display_value(payload.get(key)))
        self.resource_points_var.set(payload.get("points_summary", ""))
        self.resource_inventory_var.set(payload.get("inventory_summary", ""))
        self._set_text(self.resource_notes, payload.get("notes", ""))

    def _save_cultivation_resources(self) -> None:
        account_id = self._require_account()
        cultivation_labels = {
            "attack_cultivation": "攻击修炼",
            "spell_cultivation": "法术修炼",
            "defense_cultivation": "防御修炼",
            "resistance_cultivation": "抗法修炼",
            "pet_attack_cultivation": "宠攻修",
            "pet_spell_cultivation": "宠法修",
            "pet_defense_cultivation": "宠防修",
            "pet_resistance_cultivation": "宠抗修",
        }
        cultivation = {
            key: self._optional_int(self.cultivation_vars[key].get(), label)
            for key, label in cultivation_labels.items()
        }
        cultivation.update(
            {
                "school_skill_summary": self.cultivation_school_var.get(),
                "auxiliary_skill_summary": self.cultivation_aux_var.get(),
                "notes": self._get_text(self.cultivation_notes),
            }
        )
        resources = {
            "available_cash_yuan": self._optional_float(
                self.resource_vars["available_cash_yuan"].get(), "可用现金"
            ),
            "game_coin_wan": self._optional_float(
                self.resource_vars["game_coin_wan"].get(), "游戏币"
            ),
            "reserve_coin_wan": self._optional_float(
                self.resource_vars["reserve_coin_wan"].get(), "储备金"
            ),
            "experience_wan": self._optional_float(
                self.resource_vars["experience_wan"].get(), "经验"
            ),
            "daily_minutes": self._optional_int(
                self.resource_vars["daily_minutes"].get(), "每日分钟"
            ),
            "weekly_hours": self._optional_float(
                self.resource_vars["weekly_hours"].get(), "每周小时"
            ),
            "points_summary": self.resource_points_var.get(),
            "inventory_summary": self.resource_inventory_var.get(),
            "notes": self._get_text(self.resource_notes),
        }
        result = self.repository.save_sections_snapshot(
            account_id,
            {"cultivation": cultivation, "resources": resources},
            snapshot_note=self.cultivation_snapshot_note_var.get(),
        )
        self.cultivation_snapshot_note_var.set("")
        self._refresh_accounts(account_id)
        self._success(f"修炼与资源已保存为V{result['version_no']}")

    # ----- investment tab -----

    def _build_investment_tab(self) -> None:
        form = ttk.LabelFrame(
            self.investment_tab, text="新增投资记录", style="Section.TLabelframe", padding=8
        )
        form.pack(fill="x")
        investment_keys = (
            "investment_date",
            "category",
            "target_name",
            "cash_cost_yuan",
            "game_coin_cost_wan",
            "resource_source",
            "expected_value_gain_yuan",
            "actual_value_gain_yuan",
            "status",
            "description",
            "before_state",
            "after_state",
            "notes",
        )
        self.investment_vars = {key: tk.StringVar() for key in investment_keys}
        self.investment_vars["investment_date"].set(date.today().isoformat())
        self.investment_vars["category"].set("装备")
        self.investment_vars["status"].set("计划中")
        ttk.Label(form, text="归属账号").grid(row=0, column=0, sticky="e", padx=(4, 6), pady=4)
        self.investment_account_combo = ttk.Combobox(form, state="readonly", width=24)
        self.investment_account_combo.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4)
        self._add_entry(form, 0, 1, "投资日期*", self.investment_vars["investment_date"])
        ttk.Label(form, text="分类*").grid(row=0, column=4, sticky="e", padx=(4, 6), pady=4)
        ttk.Combobox(
            form,
            textvariable=self.investment_vars["category"],
            values=list(INVESTMENT_CATEGORY_CODES),
            state="readonly",
            width=22,
        ).grid(row=0, column=5, sticky="ew", padx=(0, 12), pady=4)
        self._add_entry(form, 1, 0, "投资目标*", self.investment_vars["target_name"])
        self._add_entry(form, 1, 1, "游戏币成本（万，优先）", self.investment_vars["game_coin_cost_wan"])
        self._add_entry(form, 1, 2, "现金辅助成本（元）", self.investment_vars["cash_cost_yuan"])
        self._add_entry(form, 2, 0, "资源来源", self.investment_vars["resource_source"])
        self._add_entry(
            form, 2, 1, "预计增值（元）", self.investment_vars["expected_value_gain_yuan"]
        )
        self._add_entry(
            form, 2, 2, "实际增值（元）", self.investment_vars["actual_value_gain_yuan"]
        )
        ttk.Label(form, text="状态").grid(row=3, column=0, sticky="e", padx=(4, 6), pady=4)
        ttk.Combobox(
            form,
            textvariable=self.investment_vars["status"],
            values=list(INVESTMENT_STATUS_CODES),
            state="readonly",
            width=22,
        ).grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=4)
        self._add_entry(form, 3, 1, "投资说明", self.investment_vars["description"])
        self._add_entry(form, 3, 2, "投资前状态", self.investment_vars["before_state"])
        self._add_entry(form, 4, 0, "投资后状态", self.investment_vars["after_state"])
        self._add_entry(form, 4, 1, "备注", self.investment_vars["notes"], columnspan=3)
        for column in (1, 3, 5):
            form.columnconfigure(column, weight=1)
        ttk.Button(
            form,
            text="保存投资记录",
            command=lambda: self._run_action(self._save_investment),
        ).grid(row=5, column=1, sticky="w", pady=(8, 2))

        list_frame = ttk.LabelFrame(
            self.investment_tab, text="当前组合投资记录", style="Section.TLabelframe", padding=6
        )
        list_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.investment_tree = ttk.Treeview(
            list_frame,
            columns=("date", "account", "category", "target", "cost", "source", "status"),
            show="headings",
        )
        columns = (
            ("date", "日期", 105),
            ("account", "账号", 155),
            ("category", "分类", 80),
            ("target", "投资目标", 230),
            ("cost", "投入（游戏币优先）", 230),
            ("source", "资源来源", 130),
            ("status", "状态", 100),
        )
        for key, title, width in columns:
            self.investment_tree.heading(key, text=title)
            self.investment_tree.column(key, width=width, anchor="center")
        self.investment_tree.pack(fill="both", expand=True)

    def _refresh_investment_account_combo(self, accounts: list[dict[str, Any]]) -> None:
        mapping: dict[str, int | None] = {"整个五开组合": None}
        for account in accounts:
            mapping[f"{account['slot_no']}号 · {account['character_name']}"] = int(
                account["account_id"]
            )
        self.investment_account_display_to_id = mapping
        self.investment_account_combo["values"] = list(mapping)
        current_display = next(
            (
                display
                for display, account_id in mapping.items()
                if account_id == self.current_account_id
            ),
            "整个五开组合",
        )
        self.investment_account_combo.set(current_display)

    def _save_investment(self) -> None:
        group_id = self._require_group()
        account_id = self.investment_account_display_to_id.get(
            self.investment_account_combo.get()
        )
        investment_id = self.repository.add_investment(
            {
                "group_id": group_id,
                "account_id": account_id,
                "investment_date": self.investment_vars["investment_date"].get(),
                "category": INVESTMENT_CATEGORY_CODES.get(
                    self.investment_vars["category"].get(), "OTHER"
                ),
                "target_name": self.investment_vars["target_name"].get(),
                "description": self.investment_vars["description"].get(),
                "cash_cost_yuan": self._optional_float(
                    self.investment_vars["cash_cost_yuan"].get(), "现金成本"
                )
                or 0,
                "game_coin_cost_wan": self._optional_float(
                    self.investment_vars["game_coin_cost_wan"].get(), "游戏币成本"
                )
                or 0,
                "resource_source": self.investment_vars["resource_source"].get(),
                "expected_value_gain_yuan": self._optional_float(
                    self.investment_vars["expected_value_gain_yuan"].get(), "预计增值"
                ),
                "actual_value_gain_yuan": self._optional_float(
                    self.investment_vars["actual_value_gain_yuan"].get(), "实际增值"
                ),
                "status": INVESTMENT_STATUS_CODES.get(
                    self.investment_vars["status"].get(), "PLANNED"
                ),
                "before_state": self.investment_vars["before_state"].get(),
                "after_state": self.investment_vars["after_state"].get(),
                "notes": self.investment_vars["notes"].get(),
            }
        )
        for key in (
            "target_name",
            "cash_cost_yuan",
            "game_coin_cost_wan",
            "resource_source",
            "expected_value_gain_yuan",
            "actual_value_gain_yuan",
            "description",
            "before_state",
            "after_state",
            "notes",
        ):
            self.investment_vars[key].set("")
        self._refresh_investments()
        self._success(f"投资记录 #{investment_id} 已保存")

    def _refresh_investments(self) -> None:
        if not hasattr(self, "investment_tree"):
            return
        for item in self.investment_tree.get_children():
            self.investment_tree.delete(item)
        if self.current_group_id is None:
            return
        for record in self.repository.list_investments(self.current_group_id):
            account_label = (
                f"{record['slot_no']}号·{record['character_name']}"
                if record["account_id"] is not None
                else "整个五开"
            )
            self.investment_tree.insert(
                "",
                "end",
                iid=str(record["investment_id"]),
                values=(
                    record["investment_date"],
                    account_label,
                    INVESTMENT_CATEGORY_LABELS[record["category"]],
                    record["target_name"],
                    self._investment_display(record),
                    record["resource_source"],
                    INVESTMENT_STATUS_LABELS[record["status"]],
                ),
            )
        self._refresh_investment_effect_controls()

    # ----- knowledge search -----

    def _build_knowledge_tab(self) -> None:
        controls = ttk.LabelFrame(
            self.knowledge_tab,
            text="866份攻略全文检索",
            style="Section.TLabelframe",
            padding=10,
        )
        controls.pack(fill="x")
        self.knowledge_query_var = tk.StringVar()
        self.knowledge_category_var = tk.StringVar(value="全部分类")
        ttk.Label(controls, text="关键词").grid(row=0, column=0, padx=(0, 6))
        query_entry = ttk.Entry(controls, textvariable=self.knowledge_query_var, width=48)
        query_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        query_entry.bind(
            "<Return>", lambda _event: self._run_action(self._search_knowledge)
        )
        ttk.Label(controls, text="分类").grid(row=0, column=2, padx=(0, 6))
        ttk.Combobox(
            controls,
            textvariable=self.knowledge_category_var,
            values=("全部分类", *CATEGORY_NAMES),
            state="readonly",
            width=14,
        ).grid(row=0, column=3, padx=(0, 10))
        ttk.Button(
            controls,
            text="搜索攻略",
            command=lambda: self._run_action(self._search_knowledge),
        ).grid(row=0, column=4, padx=(0, 8))
        ttk.Button(
            controls,
            text="重新同步攻略",
            command=lambda: self._run_action(self._sync_knowledge),
        ).grid(row=0, column=5)
        controls.columnconfigure(1, weight=1)
        self.knowledge_count_var = tk.StringVar(value="索引状态：正在读取")
        ttk.Label(
            controls,
            textvariable=self.knowledge_count_var,
            foreground="#2e74b5",
            wraplength=1120,
            justify="left",
        ).grid(row=1, column=0, columnspan=6, sticky="w", pady=(8, 0))

        result_frame = ttk.Frame(self.knowledge_tab)
        result_frame.pack(fill="both", expand=True, pady=(10, 0))
        columns = ("match_type", "category", "file_name", "document_id", "source_position")
        self.knowledge_tree = ttk.Treeview(
            result_frame, columns=columns, show="headings", height=13
        )
        headings = {
            "match_type": "匹配位置",
            "category": "分类",
            "file_name": "文档标题",
            "document_id": "document_id",
            "source_position": "原文位置",
        }
        widths = {
            "match_type": 115,
            "category": 100,
            "file_name": 330,
            "document_id": 195,
            "source_position": 260,
        }
        for column in columns:
            self.knowledge_tree.heading(column, text=headings[column])
            self.knowledge_tree.column(column, width=widths[column], anchor="w")
        scrollbar = ttk.Scrollbar(
            result_frame, orient="vertical", command=self.knowledge_tree.yview
        )
        self.knowledge_tree.configure(yscrollcommand=scrollbar.set)
        self.knowledge_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.knowledge_tree.bind("<<TreeviewSelect>>", self._on_knowledge_result_select)

        detail_frame = ttk.LabelFrame(
            self.knowledge_tab, text="命中片段与来源", padding=8
        )
        detail_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.knowledge_detail = StructuredTextTable(detail_frame, height=9)
        self.knowledge_detail.pack(fill="both", expand=True)
        self._refresh_knowledge_counts()

    def _refresh_knowledge_counts(self) -> None:
        if not hasattr(self, "knowledge_count_var"):
            return
        counts = self.knowledge_repository.knowledge_counts()
        nonzero = "；".join(
            f"{category}{amount}份"
            for category, amount in counts["categories"].items()
            if amount
        )
        self.knowledge_count_var.set(
            f"攻略索引：{counts['knowledge_active']}份"
            f"  ｜  个人资料：{counts['personal_current']}份当前版本 / "
            f"{counts['personal_versions']}个全部版本"
            + (f"  ｜  {nonzero}" if nonzero else "")
        )

    def _sync_knowledge(self) -> None:
        if self.knowledge_text_dir is None:
            raise ValidationError("未配置第一阶段攻略TXT目录")
        report = self.knowledge_repository.sync_knowledge_directory(
            self.knowledge_text_dir
        )
        self._refresh_knowledge_counts()
        self._success(
            f"攻略同步完成：扫描{report.scanned}份，新增{report.added}份，"
            f"更新{report.updated}份，未变化{report.unchanged}份，失败{report.failed}份"
        )

    def _search_knowledge(self) -> None:
        category = self.knowledge_category_var.get()
        results = self.knowledge_repository.search_knowledge(
            self.knowledge_query_var.get(),
            category=None if category == "全部分类" else category,
            limit=100,
        )
        self.knowledge_result_by_item = {}
        for item in self.knowledge_tree.get_children():
            self.knowledge_tree.delete(item)
        for index, result in enumerate(results, start=1):
            item_id = f"K{index}"
            self.knowledge_result_by_item[item_id] = result
            self.knowledge_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    f"【{result.get('match_badge') or result['match_type']}】",
                    result["category"],
                    result["file_name"],
                    result["document_id"],
                    result["source_position"],
                ),
            )
        if results:
            self.knowledge_tree.selection_set("K1")
            self.knowledge_tree.focus("K1")
            self.knowledge_tree.see("K1")
            self._show_result_detail(self.knowledge_detail, results[0])
        else:
            self._show_text(self.knowledge_detail, "没有找到匹配的攻略。")
        self._success(f"攻略检索完成：找到 {len(results)} 份相关资料")

    def _on_knowledge_result_select(self, _event=None) -> None:
        selection = self.knowledge_tree.selection()
        if selection:
            result = self.knowledge_result_by_item.get(selection[0])
            if result:
                self._show_result_detail(self.knowledge_detail, result)

    # ----- personal library -----

    def _build_personal_tab(self) -> None:
        inner = ttk.Notebook(self.personal_tab)
        self.personal_inner_notebook = inner
        inner.pack(fill="both", expand=True)
        import_page = ttk.Frame(inner, padding=10)
        batch_page = ttk.Frame(inner, padding=10)
        search_page = ttk.Frame(inner, padding=10)
        module_page = ttk.Frame(inner, padding=10)
        inner.add(import_page, text="导入与保存")
        inner.add(batch_page, text="批量智能导入")
        inner.add(search_page, text="检索与来源")
        inner.add(module_page, text="按功能模块查看")

        warning = ttk.Label(
            import_page,
            text="重要：导入资料不会覆盖账号数据库；历史AI方案只作为参考，并永久保留旧版本。",
            foreground="#9a6700",
        )
        warning.pack(fill="x", pady=(0, 8))

        trusted_frame = ttk.LabelFrame(
            import_page, text="威海卫受信任资料源", style="Section.TLabelframe", padding=10
        )
        trusted_frame.pack(fill="x", pady=(0, 10))
        self.trusted_folder_status_var = tk.StringVar(
            value=f"目录：{self.watch_root}｜等待同步"
        )
        ttk.Label(
            trusted_frame, textvariable=self.trusted_folder_status_var,
            foreground="#2e74b5", wraplength=850,
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            trusted_frame, text="同步全部资料",
            command=lambda: self._start_trusted_folder_sync(auto=False),
        ).pack(side="right")
        ttk.Button(
            trusted_frame, text="显示已记录资料",
            command=self._show_trusted_folder_documents,
        ).pack(side="right", padx=(0, 8))

        file_frame = ttk.LabelFrame(
            import_page,
            text="导入资料文件（TXT / MD / DOC / DOCX / PDF / XLS / XLSX）",
            style="Section.TLabelframe",
            padding=10,
        )
        file_frame.pack(fill="x")
        self.personal_file_var = tk.StringVar()
        self.personal_content_type_var = tk.StringVar(value="账号详情资料")
        self.personal_source_type_var = tk.StringVar(value="账号资料")
        self.personal_source_var = tk.StringVar(value="用户导入文件")
        self.personal_tags_var = tk.StringVar()
        self.personal_link_current_var = tk.BooleanVar(value=True)
        self.personal_link_label_var = tk.StringVar(value="关联对象：未选择账号")

        ttk.Label(file_frame, text="文件").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(file_frame, textvariable=self.personal_file_var).grid(
            row=0, column=1, columnspan=5, sticky="ew", padx=(0, 8), pady=4
        )
        ttk.Button(file_frame, text="选择文件", command=self._browse_personal_file).grid(
            row=0, column=6, pady=4
        )
        ttk.Label(file_frame, text="内容类型").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=4)
        content_combo = ttk.Combobox(
            file_frame,
            textvariable=self.personal_content_type_var,
            values=PERSONAL_CONTENT_TYPES,
            state="readonly",
            width=18,
        )
        content_combo.grid(row=1, column=1, sticky="w", padx=(0, 12), pady=4)
        content_combo.bind("<<ComboboxSelected>>", self._on_personal_content_type_changed)
        ttk.Label(file_frame, text="source_type").grid(row=1, column=2, sticky="e", padx=(0, 6), pady=4)
        ttk.Combobox(
            file_frame,
            textvariable=self.personal_source_type_var,
            values=SOURCE_TYPES,
            state="readonly",
            width=16,
        ).grid(row=1, column=3, sticky="w", padx=(0, 12), pady=4)
        ttk.Label(file_frame, text="来源").grid(row=1, column=4, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(file_frame, textvariable=self.personal_source_var, width=25).grid(
            row=1, column=5, columnspan=2, sticky="ew", pady=4
        )
        ttk.Label(file_frame, text="标签").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(file_frame, textvariable=self.personal_tags_var).grid(
            row=2, column=1, columnspan=3, sticky="ew", padx=(0, 12), pady=4
        )
        ttk.Checkbutton(
            file_frame,
            text="关联当前账号/五开",
            variable=self.personal_link_current_var,
        ).grid(row=2, column=4, sticky="w", pady=4)
        ttk.Label(file_frame, textvariable=self.personal_link_label_var, foreground="#2e74b5").grid(
            row=2, column=5, sticky="w", pady=4
        )
        ttk.Button(
            file_frame,
            text="导入并保存版本",
            command=lambda: self._run_action(self._import_personal_file),
        ).grid(row=2, column=6, padx=(8, 0), pady=4)
        file_frame.columnconfigure(1, weight=1)
        file_frame.columnconfigure(5, weight=1)

        manual_frame = ttk.LabelFrame(
            import_page,
            text="直接保存用户笔记或粘贴其他AI方案",
            style="Section.TLabelframe",
            padding=10,
        )
        manual_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.personal_manual_title_var = tk.StringVar()
        ttk.Label(manual_frame, text="资料标题").grid(row=0, column=0, padx=(0, 6), pady=4)
        ttk.Entry(manual_frame, textvariable=self.personal_manual_title_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 10), pady=4
        )
        ttk.Button(
            manual_frame,
            text="保存文字版本",
            command=lambda: self._run_action(self._save_manual_personal),
        ).grid(row=0, column=2, pady=4)
        self.personal_manual_text = tk.Text(
            manual_frame, height=15, wrap="word", font=("Microsoft YaHei UI", 10)
        )
        self.personal_manual_text.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=(4, 0))
        manual_frame.columnconfigure(1, weight=1)
        manual_frame.rowconfigure(1, weight=1)

        search_controls = ttk.Frame(search_page)
        search_controls.pack(fill="x")
        self.personal_search_var = tk.StringVar()
        self.personal_include_old_var = tk.BooleanVar(value=False)
        ttk.Label(search_controls, text="关键词").pack(side="left", padx=(0, 6))
        personal_entry = ttk.Entry(search_controls, textvariable=self.personal_search_var)
        personal_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        personal_entry.bind(
            "<Return>", lambda _event: self._run_action(self._search_personal)
        )
        ttk.Checkbutton(
            search_controls,
            text="包含旧版本",
            variable=self.personal_include_old_var,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            search_controls,
            text="搜索个人资料",
            command=lambda: self._run_action(self._search_personal),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            search_controls,
            text="检索个人资料＋攻略",
            command=lambda: self._run_action(self._search_all_libraries),
        ).pack(side="left")

        columns = ("priority", "source_type", "file_name", "version", "account", "position")
        self.personal_tree = ttk.Treeview(
            search_page, columns=columns, show="headings", height=13
        )
        headings = {
            "priority": "资料级别",
            "source_type": "source_type",
            "file_name": "文件名称",
            "version": "版本",
            "account": "关联账号",
            "position": "原文位置",
        }
        widths = {
            "priority": 115,
            "source_type": 100,
            "file_name": 320,
            "version": 65,
            "account": 155,
            "position": 235,
        }
        for column in columns:
            self.personal_tree.heading(column, text=headings[column])
            self.personal_tree.column(column, width=widths[column], anchor="w")
        self.personal_tree.pack(fill="both", expand=True, pady=(10, 8))
        self.personal_tree.bind("<<TreeviewSelect>>", self._on_personal_result_select)
        detail_frame = ttk.LabelFrame(search_page, text="检索片段、来源与可信规则", padding=8)
        detail_frame.pack(fill="both", expand=True)
        self.personal_detail = StructuredTextTable(detail_frame, height=9)
        self.personal_detail.pack(fill="both", expand=True)
        self._build_batch_import_page(batch_page)
        self._build_module_knowledge_page(module_page)
        self._refresh_personal_link_label()

    def _build_module_knowledge_page(self, page: ttk.Frame) -> None:
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=3)
        page.rowconfigure(3, weight=2)
        ttk.Label(
            page,
            text="同步知识按实际用途分组；同一份资料只保存一次，但可以在多个功能模块中使用。",
            foreground="#2e74b5",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8))
        toolbar = ttk.Frame(page)
        toolbar.grid(row=1, column=0, sticky="ew")
        self.module_knowledge_label_to_key = {label: key for key, label in MODULE_DEFINITIONS}
        self.module_knowledge_var = tk.StringVar(value=MODULE_DEFINITIONS[0][1])
        self.module_knowledge_query_var = tk.StringVar()
        self.module_knowledge_include_history_var = tk.BooleanVar(value=False)
        self.module_knowledge_status_var = tk.StringVar(value="等待读取模块资料。")
        ttk.Label(toolbar, text="功能模块").pack(side="left")
        module_combo = ttk.Combobox(
            toolbar,
            textvariable=self.module_knowledge_var,
            values=[label for _key, label in MODULE_DEFINITIONS],
            state="readonly",
            width=22,
        )
        module_combo.pack(side="left", padx=(6, 10))
        module_combo.bind("<<ComboboxSelected>>", lambda _event: self._refresh_module_knowledge())
        ttk.Label(toolbar, text="关键词").pack(side="left")
        query_entry = ttk.Entry(toolbar, textvariable=self.module_knowledge_query_var, width=28)
        query_entry.pack(side="left", fill="x", expand=True, padx=(6, 8))
        query_entry.bind("<Return>", lambda _event: self._refresh_module_knowledge())
        ttk.Checkbutton(
            toolbar,
            text="包含历史归档",
            variable=self.module_knowledge_include_history_var,
            command=self._refresh_module_knowledge,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(toolbar, text="刷新", command=self._refresh_module_knowledge).pack(side="left")
        ttk.Label(
            toolbar, textvariable=self.module_knowledge_status_var, foreground="#1f4e79"
        ).pack(side="right", padx=(10, 0))

        tree_frame = ttk.LabelFrame(page, text="模块资料目录", padding=6)
        tree_frame.grid(row=2, column=0, sticky="nsew", pady=(9, 7))
        columns = ("module", "status", "title", "account", "source_type")
        self.module_knowledge_tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", height=12, selectmode="browse"
        )
        for key, title, width, stretch in (
            ("module", "所属模块", 170, False),
            ("status", "资料状态", 105, False),
            ("title", "资料标题", 430, True),
            ("account", "关联账号", 160, False),
            ("source_type", "来源类型", 120, False),
        ):
            self.module_knowledge_tree.heading(key, text=title)
            self.module_knowledge_tree.column(
                key, width=width, minwidth=75, stretch=stretch, anchor="w"
            )
        yscroll = ttk.Scrollbar(
            tree_frame, orient="vertical", command=self.module_knowledge_tree.yview
        )
        controls = self._install_table_controls(
            tree_frame,
            self.module_knowledge_tree,
            layout_key="module_knowledge_catalog",
            weights=(0.16, 0.10, 0.42, 0.18, 0.14),
            minimums=(120, 90, 260, 120, 95),
        )
        self.module_knowledge_tree.configure(yscrollcommand=yscroll.set)
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.module_knowledge_tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(1, weight=1)
        self.module_knowledge_tree.bind(
            "<<TreeviewSelect>>", self._on_module_knowledge_select
        )
        self.module_knowledge_rows: dict[str, dict[str, Any]] = {}

        detail_frame = ttk.LabelFrame(page, text="资料摘要、命中位置与来源", padding=7)
        detail_frame.grid(row=3, column=0, sticky="nsew")
        self.module_knowledge_detail = StructuredTextTable(detail_frame, height=9)
        self.module_knowledge_detail.pack(fill="both", expand=True)

    def _refresh_module_knowledge(self) -> None:
        if not hasattr(self, "module_knowledge_tree"):
            return
        label = self.module_knowledge_var.get()
        module_key = self.module_knowledge_label_to_key.get(label, MODULE_DEFINITIONS[0][0])
        include_history = bool(self.module_knowledge_include_history_var.get())
        results = self.knowledge_repository.list_personal_by_module(
            module_key,
            self.module_knowledge_query_var.get(),
            linked_group_id=self.current_group_id,
            linked_account_id=(
                self.current_account_id if module_key == "ACCOUNT_REFERENCE" else None
            ),
            include_historical=include_history,
            limit=200,
        )
        self.module_knowledge_rows = {}
        for item in self.module_knowledge_tree.get_children():
            self.module_knowledge_tree.delete(item)
        for index, result in enumerate(results, start=1):
            item_id = f"M{index}"
            self.module_knowledge_rows[item_id] = result
            status = (
                "历史归档" if result.get("knowledge_status") == "HISTORICAL_ARCHIVE"
                else "当前参考"
            )
            self.module_knowledge_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    label,
                    status,
                    result.get("document_title") or result.get("file_name") or "未命名资料",
                    result.get("linked_account_label") or "适用于当前五开",
                    result.get("source_type") or "用户资料",
                ),
            )
        counts = self.knowledge_repository.personal_module_counts(
            linked_group_id=self.current_group_id,
            include_historical=True,
        )
        self.module_knowledge_status_var.set(
            f"当前模块{len(results)}份｜全部模块映射{sum(counts.values())}项"
        )
        if results:
            self.module_knowledge_tree.selection_set("M1")
            self.module_knowledge_tree.focus("M1")
            self.module_knowledge_tree.see("M1")
            self._show_result_detail(self.module_knowledge_detail, results[0])
        else:
            self._show_text(self.module_knowledge_detail, "当前模块没有匹配资料。")

    def _on_module_knowledge_select(self, _event=None) -> None:
        selection = self.module_knowledge_tree.selection()
        if not selection:
            return
        result = self.module_knowledge_rows.get(selection[0])
        if result:
            self._show_result_detail(self.module_knowledge_detail, result)

    def _open_knowledge_module(self, module_key: str, query: str = "") -> None:
        key = str(module_key or "").strip().upper()
        if key not in dict(MODULE_DEFINITIONS):
            key = MODULE_DEFINITIONS[0][0]
        self._select_navigation_group("知识库")
        self.personal_inner_notebook.select(3)
        self.module_knowledge_var.set(module_label(key))
        self.module_knowledge_query_var.set(str(query or ""))
        self.module_knowledge_include_history_var.set(key == "HISTORICAL_ARCHIVE")
        self._refresh_module_knowledge()

    def _build_batch_import_page(self, page: ttk.Frame) -> None:
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        warning = ttk.Label(
            page,
            text=(
                "安全流程：只解析并生成预览；首次导入无需预建五开，必须人工确认后才创建组合、账号或新快照。"
                "旧快照不覆盖，历史AI方案只保存为参考资料。"
            ),
            foreground="#9a6700",
        )
        warning.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        content_host = ttk.Frame(page)
        content_host.grid(row=1, column=0, sticky="nsew")
        content_host.columnconfigure(0, weight=1)
        content_host.rowconfigure(0, weight=1)
        self.batch_content_canvas = tk.Canvas(
            content_host, highlightthickness=0, borderwidth=0
        )
        content_scrollbar = ttk.Scrollbar(
            content_host, orient="vertical", command=self.batch_content_canvas.yview
        )
        self.batch_content_canvas.configure(yscrollcommand=content_scrollbar.set)
        self._bind_canvas_vertical_mousewheel(self.batch_content_canvas)
        self.batch_content_canvas.grid(row=0, column=0, sticky="nsew")
        content_scrollbar.grid(row=0, column=1, sticky="ns")
        self.batch_scroll_frame = ttk.Frame(self.batch_content_canvas, padding=(0, 0, 6, 8))
        self.batch_scroll_window = self.batch_content_canvas.create_window(
            (0, 0), window=self.batch_scroll_frame, anchor="nw"
        )
        self.batch_scroll_frame.bind(
            "<Configure>",
            lambda _event: self.batch_content_canvas.configure(
                scrollregion=self.batch_content_canvas.bbox("all")
            ),
        )
        self.batch_content_canvas.bind(
            "<Configure>",
            lambda event: self.batch_content_canvas.itemconfigure(
                self.batch_scroll_window, width=event.width
            ),
        )

        chooser = ttk.LabelFrame(
            self.batch_scroll_frame, text="第一步：选择文件", padding=8
        )
        chooser.pack(fill="x")
        mode_row = ttk.Frame(chooser)
        mode_row.pack(fill="x", pady=(0, 7))
        ttk.Label(mode_row, text="导入模式").pack(side="left", padx=(0, 6))
        self.batch_import_mode_var = tk.StringVar(value="首次账号导入")
        self.batch_import_mode_combo = ttk.Combobox(
            mode_row,
            textvariable=self.batch_import_mode_var,
            values=("首次账号导入", "已有账号更新"),
            state="readonly",
            width=16,
        )
        self.batch_import_mode_combo.pack(side="left", padx=(0, 14))
        ttk.Label(mode_row, text="五开名称").pack(side="left", padx=(0, 6))
        self.batch_proposed_group_name_var = tk.StringVar()
        ttk.Entry(
            mode_row, textvariable=self.batch_proposed_group_name_var, width=28
        ).pack(side="left", padx=(0, 14))
        ttk.Label(mode_row, text="服务器").pack(side="left", padx=(0, 6))
        self.batch_proposed_server_var = tk.StringVar()
        ttk.Entry(
            mode_row, textvariable=self.batch_proposed_server_var, width=18
        ).pack(side="left")
        ttk.Label(
            chooser,
            text=(
                "首次账号导入无需提前创建五开；名称留空时将生成“未命名五开-日期”。"
                "已有账号更新会优先使用当前选择的五开，并自动匹配角色、服务器和号位。"
            ),
            foreground="#5f6b7a",
            wraplength=1000,
        ).pack(fill="x", anchor="w", pady=(0, 7))
        self.batch_files_var = tk.StringVar(value="尚未选择文件")
        self.batch_selected_count_var = tk.StringVar(value="已选择：0个文件")
        ttk.Label(
            chooser, textvariable=self.batch_selected_count_var, foreground="#2e74b5"
        ).pack(anchor="w")
        ttk.Label(chooser, textvariable=self.batch_files_var, wraplength=1000).pack(
            fill="x", pady=(3, 6)
        )
        file_list_frame = ttk.Frame(chooser)
        file_list_frame.pack(fill="both", expand=True)
        file_columns = ("name", "format", "path")
        self.batch_file_tree = ttk.Treeview(
            file_list_frame, columns=file_columns, show="headings", height=8
        )
        for key, title, width in (
            ("name", "文件名称", 270),
            ("format", "文件格式", 90),
            ("path", "原始路径", 650),
        ):
            self.batch_file_tree.heading(key, text=title)
            self.batch_file_tree.column(key, width=width, anchor="w")
        file_y_scroll = ttk.Scrollbar(
            file_list_frame, orient="vertical", command=self.batch_file_tree.yview
        )
        file_controls = self._install_table_controls(
            file_list_frame,
            self.batch_file_tree,
            layout_key="batch_file_list",
            weights=(0.28, 0.10, 0.62),
            minimums=(170, 75, 280),
        )
        self.batch_file_tree.configure(yscrollcommand=file_y_scroll.set)
        file_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.batch_file_tree.grid(row=1, column=0, sticky="nsew")
        file_y_scroll.grid(row=1, column=1, sticky="ns")
        file_list_frame.columnconfigure(0, weight=1)
        file_list_frame.rowconfigure(1, weight=1)

        preview_frame = ttk.LabelFrame(
            self.batch_scroll_frame, text="第二步：解析与预览", padding=8
        )
        self.batch_preview_section = preview_frame
        preview_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.batch_parse_progress_var = tk.DoubleVar(value=0)
        self.batch_parse_progress_text_var = tk.StringVar(value="解析进度：尚未开始")
        self.batch_parse_success_var = tk.StringVar(value="成功：0")
        self.batch_parse_failed_var = tk.StringVar(value="失败：0")
        self.batch_match_summary_var = tk.StringVar(value="账号匹配：等待解析")
        self.batch_confidence_summary_var = tk.StringVar(value="置信度：等待解析")
        self.batch_account_review_summary_var = tk.StringVar(
            value="账号确认：解析后可逐个查看和确认"
        )
        self.batch_smart_check_var = tk.StringVar(
            value="智能检查报告：等待解析"
        )
        progress_row = ttk.Frame(preview_frame)
        progress_row.pack(fill="x", pady=(0, 6))
        ttk.Label(progress_row, textvariable=self.batch_parse_progress_text_var).pack(
            side="left", padx=(0, 8)
        )
        ttk.Progressbar(
            progress_row,
            variable=self.batch_parse_progress_var,
            maximum=100,
            length=260,
        ).pack(side="left", fill="x", expand=True, padx=(0, 12))
        ttk.Label(progress_row, textvariable=self.batch_parse_success_var).pack(
            side="left", padx=(0, 12)
        )
        ttk.Label(progress_row, textvariable=self.batch_parse_failed_var).pack(side="left")
        summary_row = ttk.Frame(preview_frame)
        summary_row.pack(fill="x", pady=(0, 6))
        ttk.Label(summary_row, textvariable=self.batch_match_summary_var).pack(
            side="left", padx=(0, 24)
        )
        ttk.Label(summary_row, textvariable=self.batch_confidence_summary_var).pack(
            side="left"
        )
        ttk.Label(
            preview_frame,
            textvariable=self.batch_account_review_summary_var,
            foreground="#2e74b5",
        ).pack(fill="x", anchor="w", pady=(0, 6))
        ttk.Label(
            preview_frame,
            textvariable=self.batch_smart_check_var,
            foreground="#705000",
        ).pack(fill="x", anchor="w", pady=(0, 6))

        columns = ("file", "segment", "account", "types", "confidence", "decision")
        preview_table_frame = ttk.Frame(preview_frame)
        preview_table_frame.pack(fill="both", expand=True)
        preview_table_frame.columnconfigure(0, weight=1)
        preview_table_frame.rowconfigure(0, weight=1)
        self.batch_preview_tree = ttk.Treeview(
            preview_table_frame,
            columns=columns,
            show="headings",
            height=12,
            selectmode="browse",
        )
        specs = (
            ("file", "文件", 230),
            ("segment", "片段", 105),
            ("account", "识别账号", 190),
            ("types", "识别内容", 310),
            ("confidence", "置信度", 70),
            ("decision", "处理状态", 90),
        )
        for key, title, width in specs:
            self.batch_preview_tree.heading(key, text=title)
            self.batch_preview_tree.column(key, width=width, anchor="w")
        preview_y_scroll = ttk.Scrollbar(
            preview_table_frame, orient="vertical", command=self.batch_preview_tree.yview
        )
        preview_controls = self._install_table_controls(
            preview_table_frame,
            self.batch_preview_tree,
            layout_key="batch_preview",
            weights=(0.20, 0.09, 0.18, 0.29, 0.09, 0.15),
            minimums=(130, 75, 120, 180, 70, 95),
        )
        self.batch_preview_tree.configure(yscrollcommand=preview_y_scroll.set)
        preview_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.batch_preview_tree.grid(row=1, column=0, sticky="nsew")
        preview_y_scroll.grid(row=1, column=1, sticky="ns")
        preview_table_frame.rowconfigure(1, weight=1)
        self.batch_preview_tree.bind("<<TreeviewSelect>>", self._on_batch_preview_select)

        detail_frame = ttk.LabelFrame(
            preview_frame, text="账号匹配、识别详情、来源与警告", padding=6
        )
        detail_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.batch_detail = StructuredTextTable(detail_frame, height=9)
        self.batch_detail.pack(fill="both", expand=True)

        confirm_frame = ttk.LabelFrame(
            self.batch_scroll_frame, text="第三步：确认导入", padding=8
        )
        self.batch_confirm_section = confirm_frame
        confirm_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.batch_write_target_var = tk.StringVar(value="将写入账号：等待解析")
        self.batch_new_fields_var = tk.StringVar(value="新增字段：等待解析")
        self.batch_conflict_summary_var = tk.StringVar(value="发现冲突：等待解析")
        ttk.Label(
            confirm_frame, textvariable=self.batch_write_target_var, wraplength=1000
        ).pack(fill="x", anchor="w")
        ttk.Label(
            confirm_frame, textvariable=self.batch_new_fields_var, wraplength=1000
        ).pack(fill="x", anchor="w", pady=(5, 0))
        ttk.Label(
            confirm_frame,
            textvariable=self.batch_conflict_summary_var,
            wraplength=1000,
            foreground="#9a6700",
        ).pack(fill="x", anchor="w", pady=(5, 0))

        fixed_actions = ttk.LabelFrame(page, text="固定操作区（按钮始终可见）", padding=7)
        fixed_actions.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        fixed_actions.columnconfigure(1, weight=1)
        primary_actions = ttk.Frame(fixed_actions)
        primary_actions.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.batch_select_files_button = ttk.Button(
            primary_actions, text="第一步：选择文件", command=self._browse_batch_files
        )
        self.batch_select_files_button.pack(side="left")
        self.batch_select_fact_source_button = ttk.Button(
            primary_actions,
            text="选择账号属性事实库",
            command=lambda: self._run_action(self._select_account_fact_source),
        )
        self.batch_select_fact_source_button.pack(side="left", padx=(6, 0))
        self.batch_clear_files_button = ttk.Button(
            primary_actions, text="清空列表", command=self._clear_batch_files
        )
        self.batch_clear_files_button.pack(side="left", padx=6)
        self.batch_start_parse_button = ttk.Button(
            primary_actions,
            text="第二步：开始解析",
            command=lambda: self._run_action(self._create_batch_preview),
        )
        self.batch_start_parse_button.pack(side="left", padx=(10, 6))
        self.batch_view_preview_button = ttk.Button(
            primary_actions, text="查看预览", command=self._show_batch_preview_area
        )
        self.batch_view_preview_button.pack(side="left")
        self.batch_account_preview_button = ttk.Button(
            primary_actions,
            text="下一步：确认账号信息",
            command=lambda: self._run_action(self._open_batch_account_preview),
            state="disabled",
        )
        self.batch_account_preview_button.pack(side="left", padx=(6, 0))
        self.batch_confirm_snapshot_button = ttk.Button(
            primary_actions,
            text="最后一步：最终导入确认",
            command=lambda: self._run_action(self._open_final_import_confirmation),
            state="disabled",
        )
        self.batch_confirm_snapshot_button.pack(side="right")

        manual_controls = ttk.Frame(fixed_actions)
        manual_controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Label(manual_controls, text="人工指定账号").pack(side="left", padx=(0, 6))
        self.batch_target_account_var = tk.StringVar()
        self.batch_target_account_combo = ttk.Combobox(
            manual_controls,
            textvariable=self.batch_target_account_var,
            state="readonly",
            width=30,
        )
        self.batch_target_account_combo.pack(side="left", padx=(0, 8))
        ttk.Button(
            manual_controls,
            text="确认选中项归属并导入",
            command=lambda: self._run_action(self._include_batch_segment),
        ).pack(side="left")
        ttk.Button(
            manual_controls,
            text="明确跳过选中项",
            command=lambda: self._run_action(self._skip_batch_segment),
        ).pack(side="left", padx=7)

        conflict_controls = ttk.Frame(fixed_actions)
        conflict_controls.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Label(conflict_controls, text="冲突来源").pack(side="left", padx=(0, 6))
        self.batch_conflict_source_var = tk.StringVar()
        self.batch_conflict_source_combo = ttk.Combobox(
            conflict_controls,
            textvariable=self.batch_conflict_source_var,
            state="readonly",
            width=38,
        )
        self.batch_conflict_source_combo.pack(side="left", padx=(0, 8))
        self.batch_conflict_source_to_segment: dict[str, int] = {}
        ttk.Button(
            conflict_controls,
            text="冲突使用最新来源",
            command=lambda: self._run_action(self._resolve_conflict_latest),
        ).pack(side="left")
        ttk.Button(
            conflict_controls,
            text="使用指定来源",
            command=lambda: self._run_action(self._resolve_conflict_source),
        ).pack(side="left", padx=6)
        ttk.Button(
            conflict_controls,
            text="手工修改冲突值",
            command=lambda: self._run_action(self._resolve_conflict_manual),
        ).pack(side="left")
        self._refresh_batch_account_combo(
            self.repository.list_accounts(self.current_group_id)
            if self.current_group_id is not None else []
        )
        self._refresh_batch_file_list()

    def _refresh_batch_account_combo(self, accounts: list[dict[str, Any]]) -> None:
        if not hasattr(self, "batch_target_account_combo"):
            return
        self.batch_account_display_to_id = {
            f"{account['slot_no']}号 · {account['character_name']} · {account['sect'] or '未填门派'}": int(
                account["account_id"]
            )
            for account in accounts
        }
        self.batch_target_account_combo["values"] = ("", *self.batch_account_display_to_id)
        self.batch_target_account_var.set("")

    def _browse_batch_files(self) -> None:
        selected = filedialog.askopenfilenames(
            parent=self,
            title="选择多个账号资料文件",
            filetypes=(
                ("支持的账号资料", "*.txt *.md *.doc *.docx *.pdf *.xls *.xlsx"),
                ("所有文件", "*.*"),
            ),
        )
        if selected:
            self.batch_selected_files = [Path(path) for path in selected]
            self._refresh_batch_file_list()

    def _select_account_fact_source(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("账号属性事实库只能更新已有五开，请先选择五开组合")
        if not ACCOUNT_FACT_SOURCE.exists():
            raise ValidationError(f"账号属性事实库不存在：{ACCOUNT_FACT_SOURCE}")
        supported = {".txt", ".md", ".doc", ".docx", ".pdf", ".xls", ".xlsx"}
        files = sorted(
            path for path in ACCOUNT_FACT_SOURCE.rglob("*")
            if path.is_file() and path.suffix.casefold() in supported
        )
        if not files:
            raise ValidationError("账号属性事实库中没有可读取文件")
        group = self.repository.get_group(int(self.current_group_id)) or {}
        self.batch_import_mode_var.set("已有账号更新")
        self.batch_proposed_group_name_var.set(str(group.get("group_name") or ""))
        self.batch_proposed_server_var.set(str(group.get("server_name") or ""))
        self.batch_selected_files = files
        self._refresh_batch_file_list()
        self.batch_files_var.set(
            f"最高优先级事实库：{ACCOUNT_FACT_SOURCE}。确认导入后将生成新的账号属性版本。"
        )

    def _refresh_batch_file_list(self) -> None:
        if not hasattr(self, "batch_file_tree"):
            return
        for item in self.batch_file_tree.get_children():
            self.batch_file_tree.delete(item)
        formats: set[str] = set()
        for index, path in enumerate(self.batch_selected_files, start=1):
            file_format = path.suffix.lstrip(".").upper() or "未知"
            formats.add(file_format)
            self.batch_file_tree.insert(
                "",
                "end",
                iid=f"BFILE{index}",
                values=(path.name, file_format, str(path)),
            )
        count = len(self.batch_selected_files)
        self.batch_selected_count_var.set(f"已选择：{count}个文件")
        if count:
            self.batch_files_var.set(
                "文件格式：" + "、".join(sorted(formats))
                + "。完整文件清单可在下方滚动查看。"
            )
        else:
            self.batch_files_var.set("尚未选择文件")

    def _show_batch_preview_area(self) -> None:
        if not hasattr(self, "batch_content_canvas"):
            return
        self.update_idletasks()
        total_height = max(1, self.batch_scroll_frame.winfo_reqheight())
        target_y = self.batch_preview_section.winfo_y()
        self.batch_content_canvas.yview_moveto(
            max(0.0, min(1.0, target_y / total_height))
        )
        children = self.batch_preview_tree.get_children()
        if children and not self.batch_preview_tree.selection():
            self.batch_preview_tree.selection_set(children[0])
            self.batch_preview_tree.focus(children[0])
            self._on_batch_preview_select()

    def _open_batch_account_preview(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("请先选择文件并完成解析")
        if (
            self.batch_account_preview_window is not None
            and self.batch_account_preview_window.winfo_exists()
        ):
            self.batch_account_preview_window.deiconify()
            self.batch_account_preview_window.lift()
            self._refresh_batch_account_preview_window()
            return

        window = tk.Toplevel(self)
        self.batch_account_preview_window = window
        window.title("账号识别预览")
        window.geometry("1080x720")
        window.minsize(900, 620)
        window.transient(self)
        window.protocol("WM_DELETE_WINDOW", self._close_batch_account_preview)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)

        heading = ttk.Frame(window, padding=(14, 12, 14, 8))
        heading.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            heading, text="账号识别预览", font=("Microsoft YaHei UI", 16, "bold")
        ).pack(anchor="w")
        self.batch_account_group_var = tk.StringVar()
        ttk.Label(
            heading,
            textvariable=self.batch_account_group_var,
            foreground="#2e74b5",
        ).pack(anchor="w", pady=(4, 0))
        self.batch_account_pending_var = tk.StringVar()
        ttk.Label(
            heading,
            textvariable=self.batch_account_pending_var,
            foreground="#9a6700",
            wraplength=1020,
        ).pack(fill="x", anchor="w", pady=(4, 0))

        body = ttk.Panedwindow(window, orient="vertical")
        body.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 8))
        list_frame = ttk.LabelFrame(body, text="文档拆分后的账号列表", padding=7)
        detail_frame = ttk.LabelFrame(body, text="选中账号识别详情", padding=7)
        body.add(list_frame, weight=3)
        body.add(detail_frame, weight=2)

        columns = (
            "slot", "name", "level", "sect", "fields", "equipment",
            "pets", "confidence", "status",
        )
        self.batch_account_preview_tree = ttk.Treeview(
            list_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
            height=8,
        )
        for key, title, width in (
            ("slot", "账号", 65),
            ("name", "角色名称", 150),
            ("level", "等级", 60),
            ("sect", "门派", 110),
            ("fields", "识别字段", 75),
            ("equipment", "装备", 65),
            ("pets", "宝宝", 65),
            ("confidence", "置信度", 75),
            ("status", "确认状态", 105),
        ):
            self.batch_account_preview_tree.heading(key, text=title)
            self.batch_account_preview_tree.column(key, width=width, anchor="center")
        account_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.batch_account_preview_tree.yview
        )
        self.batch_account_preview_tree.configure(yscrollcommand=account_scroll.set)
        self.batch_account_preview_tree.pack(side="left", fill="both", expand=True)
        account_scroll.pack(side="right", fill="y")
        self.batch_account_preview_tree.bind(
            "<<TreeviewSelect>>", self._on_batch_account_preview_select
        )

        self.batch_account_preview_detail = StructuredTextTable(detail_frame, height=11)
        self.batch_account_preview_detail.pack(fill="both", expand=True)

        actions = ttk.LabelFrame(window, text="人工确认（完成前不会写入正式数据库）", padding=8)
        actions.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.batch_account_confirm_button = ttk.Button(
            actions,
            text="确认账号",
            command=lambda: self._run_action(self._confirm_selected_preview_account),
        )
        self.batch_account_confirm_button.pack(side="left")
        ttk.Label(actions, text="修改归属为").pack(side="left", padx=(12, 5))
        self.batch_account_reassign_var = tk.StringVar()
        self.batch_account_reassign_combo = ttk.Combobox(
            actions,
            textvariable=self.batch_account_reassign_var,
            state="readonly",
            width=31,
        )
        self.batch_account_reassign_combo.pack(side="left", padx=(0, 6))
        self.batch_account_reassign_button = ttk.Button(
            actions,
            text="修改归属",
            command=lambda: self._run_action(self._reassign_selected_preview_account),
        )
        self.batch_account_reassign_button.pack(side="left")
        self.batch_account_skip_button = ttk.Button(
            actions,
            text="跳过账号",
            command=lambda: self._run_action(self._skip_selected_preview_account),
        )
        self.batch_account_skip_button.pack(side="left", padx=8)
        self.batch_account_next_button = ttk.Button(
            actions,
            text="下一步：冲突确认",
            command=lambda: self._run_action(self._go_to_batch_conflict_confirmation),
        )
        self.batch_account_next_button.pack(side="right")
        self._refresh_batch_account_preview_window()

    def _close_batch_account_preview(self) -> None:
        if (
            self.batch_account_preview_window is not None
            and self.batch_account_preview_window.winfo_exists()
        ):
            self.batch_account_preview_window.destroy()
        self.batch_account_preview_window = None

    def _refresh_batch_account_preview_window(self) -> None:
        if self.current_batch_id is None or not hasattr(self, "batch_account_preview_tree"):
            return
        if (
            self.batch_account_preview_window is None
            or not self.batch_account_preview_window.winfo_exists()
        ):
            return
        preview = self.batch_import_service.get_account_preview(self.current_batch_id)
        batch = preview["batch"]
        self.batch_account_group_var.set(
            f"发现五开：{batch['group_label']}    服务器："
            f"{batch.get('proposed_server_name') or '未识别'}    "
            f"共发现{preview['account_count']}个账号"
        )
        pending_parts = [
            f"待确认账号 {preview['pending_accounts']} 个",
            f"未识别归属 {preview['unmatched_accounts']} 个",
            f"冲突字段 {preview['unresolved_conflicts']} 项",
            f"缺失信息 {preview['missing_information_count']} 项",
        ]
        if preview["ready_for_snapshot"]:
            pending_parts.append("全部必要确认已完成，可以生成快照")
        else:
            pending_parts.append("未完成确认，禁止生成快照")
        self.batch_account_pending_var.set("待确认：" + "；".join(pending_parts))
        self.batch_account_reassign_combo["values"] = tuple(
            self.batch_account_display_to_id
        )

        selected_key = None
        selection = self.batch_account_preview_tree.selection()
        if selection:
            old_row = self.batch_account_preview_by_item.get(selection[0])
            selected_key = old_row.get("account_key") if old_row else None
        for item in self.batch_account_preview_tree.get_children():
            self.batch_account_preview_tree.delete(item)
        self.batch_account_preview_by_item = {}
        labels = {"PENDING": "待确认", "CONFIRMED": "已确认", "SKIPPED": "已跳过"}
        select_iid = None
        for index, row in enumerate(preview["accounts"], start=1):
            iid = f"ACCOUNT_PREVIEW_{index}"
            self.batch_account_preview_by_item[iid] = row
            self.batch_account_preview_tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    f"{row['slot_no']}号" if row["slot_no"] else "未识别",
                    row["character_name"],
                    row["level"] if row["level"] is not None else "-",
                    row["sect"],
                    row["recognized_field_count"],
                    row["equipment_count"],
                    row["pet_count"],
                    row["confidence_label"],
                    labels[row["review_status"]],
                ),
            )
            if row["account_key"] == selected_key:
                select_iid = iid
        children = self.batch_account_preview_tree.get_children()
        if children:
            select_iid = select_iid or children[0]
            self.batch_account_preview_tree.selection_set(select_iid)
            self.batch_account_preview_tree.focus(select_iid)
            self._on_batch_account_preview_select()

    def _selected_preview_account(self) -> dict[str, Any]:
        selection = self.batch_account_preview_tree.selection()
        if not selection:
            raise ValidationError("请先选择一个识别出的账号")
        row = self.batch_account_preview_by_item.get(selection[0])
        if not row:
            raise ValidationError("账号预览已变化，请重新选择")
        return row

    def _on_batch_account_preview_select(self, _event=None) -> None:
        try:
            row = self._selected_preview_account()
        except ValidationError:
            return
        display = next(
            (
                text for text, account_id in self.batch_account_display_to_id.items()
                if account_id == row.get("matched_account_id")
            ),
            "",
        )
        self.batch_account_reassign_var.set(display)
        detail = (
            f"账号：{row['slot_no'] or '未识别'}号\n"
            f"角色名称：{row['character_name']}\n"
            f"等级：{row['level'] if row['level'] is not None else '未识别'}\n"
            f"门派：{row['sect']}\n"
            f"识别字段数量：{row['recognized_field_count']}\n"
            f"人物资料：{row['character_summary']}\n"
            f"装备数量：{row['equipment_count']}\n"
            f"宝宝数量：{row['pet_count']}\n"
            f"宝宝装备数量：{row['pet_equipment_count']}\n"
            f"置信度：{row['confidence_label']}（{row['confidence_score']:.0%}）\n"
            f"确认状态：{row['review_status']}\n\n"
            f"来源文件：{'、'.join(row['file_names'])}\n"
            f"资料块：{', '.join(str(item) for item in row['segment_ids'])}\n"
            f"识别内容：{'、'.join(row['content_types']) or '无'}\n"
            f"缺失信息：{'、'.join(row['missing_fields']) or '无'}\n"
            f"识别警告：{'；'.join(row['warnings']) or '无'}\n\n"
            "请确认、修改归属或跳过。未逐个处理前不能生成快照。"
        )
        self._show_text(self.batch_account_preview_detail, detail)

    def _confirm_selected_preview_account(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        row = self._selected_preview_account()
        self.batch_import_service.confirm_preview_account(
            self.current_batch_id, row["account_key"]
        )
        self._refresh_batch_preview()
        self._success(f"已确认账号：{row['character_name']}；正式数据库尚未写入")

    def _skip_selected_preview_account(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        row = self._selected_preview_account()
        self.batch_import_service.skip_preview_account(
            self.current_batch_id, row["account_key"]
        )
        self._refresh_batch_preview()
        self._success(f"已跳过账号：{row['character_name']}；正式数据库尚未写入")

    def _reassign_selected_preview_account(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        row = self._selected_preview_account()
        target_id = self.batch_account_display_to_id.get(
            self.batch_account_reassign_var.get()
        )
        if target_id is None:
            raise ValidationError("请选择要归属到的账号")
        if target_id == row.get("matched_account_id"):
            raise ValidationError("当前已经归属该账号；如无误请直接点击“确认账号”")
        self.batch_import_service.reassign_preview_account(
            self.current_batch_id, row["account_key"], target_id
        )
        self._refresh_batch_preview()
        self._success("账号归属已修改，请重新查看合并结果并点击“确认账号”")

    def _go_to_batch_conflict_confirmation(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        preview = self.batch_import_service.get_account_preview(self.current_batch_id)
        if preview["pending_accounts"] or preview["unmatched_accounts"]:
            raise ValidationError(
                f"仍有{preview['pending_accounts']}个账号待确认、"
                f"{preview['unmatched_accounts']}个账号未确定归属，请先处理"
            )
        if preview["unresolved_conflicts"]:
            self._close_batch_account_preview()
            self._show_batch_preview_area()
            for iid, row in self.batch_preview_by_item.items():
                if row.get("kind") == "conflict" and row.get("resolution_status") == "UNRESOLVED":
                    self.batch_preview_tree.selection_set(iid)
                    self.batch_preview_tree.focus(iid)
                    self._on_batch_preview_select()
                    break
            self._success("账号确认已完成，请处理列表中的冲突字段")
            return
        if not preview["ready_for_snapshot"]:
            raise ValidationError("至少需要确认一个账号，才能生成快照")
        self._close_batch_account_preview()
        self._show_batch_preview_area()
        self._success("账号与冲突确认均已完成，可以点击“最后一步：确认生成快照”")

    def _clear_batch_files(self) -> None:
        self.batch_selected_files = []
        self.current_batch_id = None
        if (
            self.batch_account_preview_window is not None
            and self.batch_account_preview_window.winfo_exists()
        ):
            self.batch_account_preview_window.destroy()
        self.batch_account_preview_window = None
        if (
            self.batch_final_confirmation_window is not None
            and self.batch_final_confirmation_window.winfo_exists()
        ):
            self.batch_final_confirmation_window.destroy()
        self.batch_final_confirmation_window = None
        self._refresh_batch_file_list()
        if hasattr(self, "batch_preview_tree"):
            for item in self.batch_preview_tree.get_children():
                self.batch_preview_tree.delete(item)
        self.batch_preview_by_item = {}
        self._show_text(self.batch_detail, "")
        self.batch_parse_progress_var.set(0)
        self.batch_parse_progress_text_var.set("解析进度：尚未开始")
        self.batch_parse_success_var.set("成功：0")
        self.batch_parse_failed_var.set("失败：0")
        self.batch_match_summary_var.set("账号匹配：等待解析")
        self.batch_confidence_summary_var.set("置信度：等待解析")
        self.batch_account_review_summary_var.set("账号确认：解析后可逐个查看和确认")
        self.batch_smart_check_var.set("智能检查报告：等待解析")
        self.batch_write_target_var.set("将写入账号：等待解析")
        self.batch_new_fields_var.set("新增字段：等待解析")
        self.batch_conflict_summary_var.set("发现冲突：等待解析")
        self.batch_account_preview_button.configure(state="disabled")
        self.batch_confirm_snapshot_button.configure(state="disabled")

    def _create_batch_preview(self) -> None:
        mode_label = self.batch_import_mode_var.get()
        import_mode = "FIRST_IMPORT" if mode_label == "首次账号导入" else "EXISTING_UPDATE"
        group_id = self.current_group_id if import_mode == "EXISTING_UPDATE" else None
        selected_count = len(self.batch_selected_files)
        self.batch_parse_progress_var.set(5)
        self.batch_parse_progress_text_var.set(
            f"解析进度：正在处理0/{selected_count}个文件，请稍候……"
        )
        self.update_idletasks()
        try:
            result = self.batch_import_service.create_preview(
                self.batch_selected_files,
                group_id,
                import_mode=import_mode,
                proposed_group_name=self.batch_proposed_group_name_var.get(),
                proposed_server_name=self.batch_proposed_server_var.get(),
            )
        except Exception:
            self.batch_parse_progress_var.set(0)
            self.batch_parse_progress_text_var.set("解析进度：解析未完成，请检查提示")
            raise
        self.current_batch_id = result.batch_id
        self.batch_parse_progress_var.set(100)
        self.batch_parse_progress_text_var.set(
            f"解析进度：100%（{result.selected_files}/{result.selected_files}）"
        )
        self._refresh_batch_preview()
        self.batch_account_preview_button.configure(state="normal")
        self._success(
            f"批次#{result.batch_id}预览完成：{result.parsed_files}/{result.selected_files}个文件解析成功，"
            f"生成{result.segments}个片段，{result.pending_segments}个归属待确认，"
            f"{result.unresolved_conflicts}项数据冲突待处理。请点击“下一步：确认账号信息”逐个核对。"
        )

    def _refresh_batch_preview(self) -> None:
        if self.current_batch_id is None:
            return
        preview = self.batch_import_service.get_preview(self.current_batch_id)
        smart_report = self.batch_import_service.get_smart_check_report(
            self.current_batch_id
        )
        account_preview = self.batch_import_service.get_account_preview(
            self.current_batch_id
        )
        batch = preview["batch"]
        if batch.get("import_mode") == "FIRST_IMPORT":
            if not self.batch_proposed_group_name_var.get().strip():
                self.batch_proposed_group_name_var.set(batch["group_label"])
            if not self.batch_proposed_server_var.get().strip():
                self.batch_proposed_server_var.set(batch.get("proposed_server_name") or "")
            draft_targets: dict[str, int] = {}
            for segment in preview["segments"]:
                matched_id = segment.get("matched_account_id")
                label = segment.get("matched_account_label")
                if matched_id is not None and int(matched_id) < 0 and label:
                    draft_targets[label] = int(matched_id)
            self.batch_account_display_to_id = dict(
                sorted(draft_targets.items(), key=lambda item: item[1], reverse=True)
            )
            self.batch_target_account_combo["values"] = (
                "", *self.batch_account_display_to_id
            )
        else:
            self._refresh_batch_account_combo(
                self.repository.list_accounts(int(batch["group_id"]))
            )
        successful_files = sum(
            1 for row in preview["files"] if row["parse_status"] == "SUCCESS"
        )
        failed_files = len(preview["files"]) - successful_files
        decisions = {"INCLUDE": 0, "PENDING": 0, "SKIP": 0}
        confidence_counts = {"高": 0, "中": 0, "低": 0}
        target_accounts: set[str] = set()
        content_types: set[str] = set()
        for row in preview["segments"]:
            decisions[row["decision"]] = decisions.get(row["decision"], 0) + 1
            confidence_counts[row["confidence_label"]] = (
                confidence_counts.get(row["confidence_label"], 0) + 1
            )
            if row["decision"] == "INCLUDE" and row["matched_account_label"]:
                target_accounts.add(row["matched_account_label"])
            content_types.update(row["content_types"])
        unresolved_conflicts = sum(
            1
            for row in preview["conflicts"]
            if row["resolution_status"] == "UNRESOLVED"
        )
        self.batch_parse_success_var.set(f"成功：{successful_files}")
        self.batch_parse_failed_var.set(f"失败：{failed_files}")
        self.batch_match_summary_var.set(
            "账号匹配：准备导入"
            f"{decisions['INCLUDE']}，待确认{decisions['PENDING']}，跳过{decisions['SKIP']}"
        )
        self.batch_confidence_summary_var.set(
            "置信度：高"
            f"{confidence_counts['高']}，中{confidence_counts['中']}，低{confidence_counts['低']}"
        )
        self.batch_account_review_summary_var.set(
            f"账号确认：发现{account_preview['account_count']}个账号，"
            f"已确认{account_preview['confirmed_accounts']}，"
            f"待确认{account_preview['pending_accounts']}，"
            f"已跳过{account_preview['skipped_accounts']}；"
            f"未确定归属{account_preview['unmatched_accounts']}，"
            f"冲突待处理{account_preview['unresolved_conflicts']}"
        )
        smart = smart_report["counts"]
        self.batch_smart_check_var.set(
            "智能检查报告："
            f"重复内容 {smart['duplicate']} 条｜合并 {smart['merged']} 条｜"
            f"历史版本 {smart['version']} 条｜冲突 {smart['conflict']} 条"
            + (
                f"（其中 {smart_report['waiting_confirmation']} 项等待人工确认）"
                if smart_report["waiting_confirmation"] else ""
            )
        )
        self.batch_account_preview_button.configure(state="normal")
        # The final review page is intentionally available before every
        # conflict is resolved.  Its write button remains gated, while the
        # user can inspect the complete plan at any time after parsing.
        self.batch_confirm_snapshot_button.configure(state="normal")
        target_text = "、".join(sorted(target_accounts)) or "尚未确认账号"
        mode_text = (
            f"首次导入，将创建五开“{batch['group_label']}”"
            if batch.get("import_mode") == "FIRST_IMPORT"
            else f"已有账号更新，五开“{batch['group_label']}”"
        )
        self.batch_write_target_var.set(
            f"{mode_text}；将写入账号：{target_text}"
        )
        fields_text = "、".join(sorted(content_types)) or "尚未识别可写入字段"
        self.batch_new_fields_var.set(
            f"新增或更新字段：{fields_text}（确认后更新当前账号状态，后台保留更新记录）"
        )
        self.batch_conflict_summary_var.set(
            f"发现冲突：共{len(preview['conflicts'])}项，"
            f"其中{unresolved_conflicts}项待人工处理"
        )
        self.batch_preview_by_item = {}
        for item in self.batch_preview_tree.get_children():
            self.batch_preview_tree.delete(item)
        item_index = 0
        for file_row in preview["files"]:
            if file_row["parse_status"] == "SUCCESS":
                continue
            item_index += 1
            iid = f"BF{item_index}"
            failure = {"kind": "file_error", **file_row}
            self.batch_preview_by_item[iid] = failure
            self.batch_preview_tree.insert(
                "", "end", iid=iid,
                values=(
                    file_row["file_name"], "解析失败", "-", file_row["parse_error"],
                    "低", "不会写入",
                ),
            )
        labels = {"INCLUDE": "准备导入", "PENDING": "待人工确认", "SKIP": "明确跳过"}
        for row in preview["segments"]:
            item_index += 1
            iid = f"BS{item_index}"
            self.batch_preview_by_item[iid] = {"kind": "segment", **row}
            self.batch_preview_tree.insert(
                "", "end", iid=iid,
                values=(
                    row["file_name"], f"片段{row['segment_order']}",
                    row["matched_account_label"] or row["detected_account_label"] or "未确定",
                    "、".join(row["content_types"]), row["confidence_label"],
                    (
                        "账号已确认" if row.get("review_status") == "CONFIRMED"
                        else "账号待确认" if row.get("review_status") == "PENDING"
                        else "明确跳过" if row.get("review_status") == "SKIPPED"
                        else labels[row["decision"]]
                    ),
                ),
            )
        conflict_labels = {
            "UNRESOLVED": "冲突待解决",
            "USE_LATEST": "已选最新",
            "USE_SOURCE": "已选来源",
            "MANUAL": "已手工修改",
        }
        for row in preview["conflicts"]:
            item_index += 1
            iid = f"BC{item_index}"
            self.batch_preview_by_item[iid] = {"kind": "conflict", **row}
            entity = row["entity_key"] or "单值字段"
            self.batch_preview_tree.insert(
                "", "end", iid=iid,
                values=(
                    "数据冲突",
                    f"{row['section_name']}.{row['field_name']}",
                    row["account_label"],
                    entity,
                    "低" if row["resolution_status"] == "UNRESOLVED" else "高",
                    conflict_labels[row["resolution_status"]],
                ),
            )
        children = self.batch_preview_tree.get_children()
        if children:
            self.batch_preview_tree.selection_set(children[0])
            self.batch_preview_tree.focus(children[0])
            self._on_batch_preview_select()
        if (
            self.batch_account_preview_window is not None
            and self.batch_account_preview_window.winfo_exists()
        ):
            self._refresh_batch_account_preview_window()

    def _selected_batch_segment(self) -> dict[str, Any]:
        selection = self.batch_preview_tree.selection()
        if not selection:
            raise ValidationError("请先选择一个预览项目")
        row = self.batch_preview_by_item.get(selection[0])
        if not row or row.get("kind") != "segment":
            raise ValidationError("解析失败的文件不能写入，请选择一个识别片段")
        return row

    def _on_batch_preview_select(self, _event=None) -> None:
        selection = self.batch_preview_tree.selection()
        if not selection:
            return
        row = self.batch_preview_by_item.get(selection[0])
        if not row:
            return
        if row.get("kind") == "file_error":
            self.batch_target_account_var.set("")
            detail = (
                f"文件：{row['file_name']}\n原始路径：{row['file_path']}\n"
                f"解析状态：{row['parse_status']}\n错误：{row['parse_error']}\n\n"
                "该文件不会进入正式账号数据库。"
            )
            self._show_text(self.batch_detail, detail)
            return
        if row.get("kind") == "conflict":
            source_a = (
                f"来源A｜{row['source_a_file_name']}｜{row['source_a_modified_time'] or '时间未知'}"
            )
            source_b = (
                f"来源B｜{row['source_b_file_name']}｜{row['source_b_modified_time'] or '时间未知'}"
            )
            self.batch_conflict_source_to_segment = {
                source_a: int(row["source_a_segment_id"]),
                source_b: int(row["source_b_segment_id"]),
            }
            self.batch_conflict_source_combo["values"] = tuple(
                self.batch_conflict_source_to_segment
            )
            self.batch_conflict_source_var.set(source_a)
            self.batch_target_account_var.set("")
            resolved = (
                json.dumps(row["resolved_value"], ensure_ascii=False)
                if row["resolved_value"] is not None else "尚未处理"
            )
            detail = (
                f"发现冲突：{row['section_name']}.{row['field_name']}\n"
                f"识别账号：{row['account_label']}\n对象：{row['entity_key'] or '账号单值字段'}\n\n"
                f"来源A：\n文件：{row['source_a_file_name']}\n时间：{row['source_a_modified_time'] or '未知'}\n"
                f"值：{json.dumps(row['source_a_value'], ensure_ascii=False)}\n\n"
                f"来源B：\n文件：{row['source_b_file_name']}\n时间：{row['source_b_modified_time'] or '未知'}\n"
                f"值：{json.dumps(row['source_b_value'], ensure_ascii=False)}\n\n"
                f"处理状态：{row['resolution_status']}\n最终采用值：{resolved}\n\n"
                "必须选择最新、指定来源或手工修改；未处理前禁止写入正式账号库。"
            )
            self._show_text(self.batch_detail, detail)
            return
        matched_id = row.get("matched_account_id")
        display = next(
            (text for text, account_id in self.batch_account_display_to_id.items()
             if account_id == matched_id),
            "",
        )
        self.batch_target_account_var.set(display)
        payload = row["parsed_payload"]
        history_note = (
            "\n历史AI规则：仅导入个人资料库作为参考，不生成账号事实快照。"
            if CONTENT_AI_HISTORY in row["content_types"] else ""
        )
        detail = (
            f"文件：{row['file_name']}\n原始路径：{row['file_path']}\n"
            f"识别账号：{row['matched_account_label'] or '未确定'}\n"
            f"匹配方式：{row['match_method']}\n置信度：{row['confidence_label']} "
            f"({row['confidence_score']:.0%})\n"
            f"识别内容：{'、'.join(row['content_types'])}\n"
            f"处理状态：{row['decision']}\n"
            f"警告：{'；'.join(row['warnings']) or '无'}\n{history_note}\n\n"
            "结构化预览：\n" + json.dumps(payload, ensure_ascii=False, indent=2)
        )
        self._show_text(self.batch_detail, detail)

    def _selected_batch_conflict(self) -> dict[str, Any]:
        selection = self.batch_preview_tree.selection()
        if not selection:
            raise ValidationError("请先选择一条数据冲突")
        row = self.batch_preview_by_item.get(selection[0])
        if not row or row.get("kind") != "conflict":
            raise ValidationError("请在预览列表中选择一条数据冲突")
        return row

    def _resolve_conflict_latest(self) -> None:
        row = self._selected_batch_conflict()
        self.batch_import_service.resolve_conflict(
            int(row["conflict_id"]), resolution="USE_LATEST",
            note="用户选择使用最新来源",
        )
        self._refresh_batch_preview()
        self._success("冲突已按最新来源处理；尚未修改正式账号数据")

    def _resolve_conflict_source(self) -> None:
        row = self._selected_batch_conflict()
        segment_id = self.batch_conflict_source_to_segment.get(
            self.batch_conflict_source_var.get()
        )
        self.batch_import_service.resolve_conflict(
            int(row["conflict_id"]), resolution="USE_SOURCE",
            selected_source_segment_id=segment_id,
            note="用户选择指定来源",
        )
        self._refresh_batch_preview()
        self._success("冲突已按指定来源处理；尚未修改正式账号数据")

    def _resolve_conflict_manual(self) -> None:
        row = self._selected_batch_conflict()
        value = simpledialog.askstring(
            "手工修改冲突值",
            f"请输入 {row['section_name']}.{row['field_name']} 的确认值：",
            parent=self,
        )
        if value is None:
            return
        manual_value: Any = value.strip()
        if isinstance(row["source_a_value"], (int, float)):
            try:
                manual_value = float(manual_value)
                if isinstance(row["source_a_value"], int) and manual_value.is_integer():
                    manual_value = int(manual_value)
            except ValueError as exc:
                raise ValidationError("该字段原本是数字，请输入有效数字") from exc
        self.batch_import_service.resolve_conflict(
            int(row["conflict_id"]), resolution="MANUAL",
            manual_value=manual_value,
            note="用户在预览页手工修改冲突值",
        )
        self._refresh_batch_preview()
        self._success("冲突值已手工确认；尚未修改正式账号数据")

    def _include_batch_segment(self) -> None:
        row = self._selected_batch_segment()
        display = self.batch_target_account_var.get()
        account_id = self.batch_account_display_to_id.get(display)
        self.batch_import_service.set_segment_decision(
            int(row["import_segment_id"]), decision="INCLUDE", account_id=account_id,
            note="用户在预览页确认账号归属",
        )
        self._refresh_batch_preview()
        self._success("已记录预览确认；尚未修改正式账号数据")

    def _skip_batch_segment(self) -> None:
        row = self._selected_batch_segment()
        self.batch_import_service.set_segment_decision(
            int(row["import_segment_id"]), decision="SKIP",
            note="用户在预览页明确跳过",
        )
        self._refresh_batch_preview()
        self._success("已将该预览项目标记为跳过；尚未修改正式账号数据")

    def _build_final_preview_tree(
        self,
        parent: ttk.Widget,
        specs: tuple[tuple[str, str, int], ...],
        *,
        height: int,
    ) -> ttk.Treeview:
        host = ttk.Frame(parent)
        host.pack(fill="both", expand=True)
        host.columnconfigure(0, weight=1)
        host.rowconfigure(1, weight=1)
        columns = tuple(key for key, _title, _width in specs)
        tree = ttk.Treeview(
            host, columns=columns, show="headings", height=height, selectmode="browse"
        )
        for key, title, width in specs:
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor="w")
        y_scroll = ttk.Scrollbar(host, orient="vertical", command=tree.yview)
        widths = tuple(max(1.0, float(width)) for _key, _title, width in specs)
        minimums = tuple(max(65, min(180, int(width * 0.45))) for width in widths)
        controls = self._install_table_controls(
            host,
            tree,
            layout_key="final_preview:" + ":".join(columns),
            weights=widths,
            minimums=minimums,
        )
        tree.configure(yscrollcommand=y_scroll.set)
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        tree.grid(row=1, column=0, sticky="nsew")
        y_scroll.grid(row=1, column=1, sticky="ns")
        host.rowconfigure(1, weight=1)
        return tree

    def _open_final_import_confirmation(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("请先完成文件解析，才能查看最终导入确认")
        if (
            self.batch_final_confirmation_window is not None
            and self.batch_final_confirmation_window.winfo_exists()
        ):
            self.batch_final_confirmation_window.deiconify()
            self.batch_final_confirmation_window.lift()
            self._refresh_final_import_confirmation()
            return

        window = tk.Toplevel(self)
        self.batch_final_confirmation_window = window
        window.title("最终导入确认（尚未写入正式数据库）")
        window.geometry("1180x800")
        window.minsize(980, 680)
        window.transient(self)
        window.protocol("WM_DELETE_WINDOW", self._close_final_import_confirmation)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)

        heading = ttk.Frame(window, padding=(14, 12, 14, 8))
        heading.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            heading,
            text="最终导入确认",
            font=("Microsoft YaHei UI", 17, "bold"),
        ).pack(anchor="w")
        self.final_confirmation_heading_var = tk.StringVar()
        ttk.Label(
            heading,
            textvariable=self.final_confirmation_heading_var,
            foreground="#2e74b5",
        ).pack(fill="x", anchor="w", pady=(4, 0))
        ttk.Label(
            heading,
            text="本页面只汇总即将写入的内容。只有点击底部确认按钮并再次确认后，才允许正式写入；本页面不会运行AI分析。",
            foreground="#9a6700",
            wraplength=1120,
        ).pack(fill="x", anchor="w", pady=(4, 0))

        body_host = ttk.Frame(window)
        body_host.grid(row=1, column=0, sticky="nsew", padx=14)
        body_host.columnconfigure(0, weight=1)
        body_host.rowconfigure(0, weight=1)
        self.final_confirmation_canvas = tk.Canvas(body_host, highlightthickness=0)
        body_scroll = ttk.Scrollbar(
            body_host, orient="vertical", command=self.final_confirmation_canvas.yview
        )
        self.final_confirmation_canvas.configure(yscrollcommand=body_scroll.set)
        self._bind_canvas_vertical_mousewheel(self.final_confirmation_canvas)
        self.final_confirmation_canvas.grid(row=0, column=0, sticky="nsew")
        body_scroll.grid(row=0, column=1, sticky="ns")
        self.final_confirmation_content = ttk.Frame(
            self.final_confirmation_canvas, padding=(0, 0, 6, 10)
        )
        self.final_confirmation_canvas_window = self.final_confirmation_canvas.create_window(
            (0, 0), window=self.final_confirmation_content, anchor="nw"
        )
        self.final_confirmation_content.bind(
            "<Configure>",
            lambda _event: self.final_confirmation_canvas.configure(
                scrollregion=self.final_confirmation_canvas.bbox("all")
            ),
        )
        self.final_confirmation_canvas.bind(
            "<Configure>",
            lambda event: self.final_confirmation_canvas.itemconfigure(
                self.final_confirmation_canvas_window, width=event.width
            ),
        )

        structure = ttk.LabelFrame(
            self.final_confirmation_content, text="一、账号结构与账号创建预览", padding=8
        )
        structure.pack(fill="x")
        self.final_account_structure_var = tk.StringVar()
        ttk.Label(
            structure, textvariable=self.final_account_structure_var, wraplength=1100
        ).pack(fill="x", anchor="w", pady=(0, 6))
        self.final_account_tree = self._build_final_preview_tree(
            structure,
            (
                ("slot", "号位", 65), ("type", "账号类型", 95),
                ("name", "角色", 150), ("level", "等级", 60),
                ("sect", "门派", 90), ("role", "定位", 220),
                ("complete", "完整度", 80), ("sources", "来源文件", 360),
            ),
            height=8,
        )
        self.final_confirm_accounts_button = ttk.Button(
            structure,
            text="确认6个账号结构（仅记录预览确认）",
            command=lambda: self._run_action(self._confirm_all_final_accounts),
        )
        self.final_confirm_accounts_button.pack(anchor="w", pady=(6, 0))

        conflict = ttk.LabelFrame(
            self.final_confirmation_content, text="二、冲突确认", padding=8
        )
        conflict.pack(fill="x", pady=(9, 0))
        self.final_conflict_summary_var = tk.StringVar()
        ttk.Label(
            conflict,
            textvariable=self.final_conflict_summary_var,
            wraplength=1100,
            foreground="#9a6700",
        ).pack(fill="x", anchor="w", pady=(0, 6))
        self.final_conflict_tree = self._build_final_preview_tree(
            conflict,
            (
                ("category", "分类", 100), ("account", "账号", 165),
                ("field", "事项", 205), ("source_a", "来源A", 245),
                ("source_b", "来源B", 245), ("action", "处理", 160),
            ),
            height=6,
        )
        conflict_actions = ttk.Frame(conflict)
        conflict_actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            conflict_actions,
            text="A类：使用来源A",
            command=lambda: self._run_action(lambda: self._resolve_final_conflict_source("A")),
        ).pack(side="left")
        ttk.Button(
            conflict_actions,
            text="A类：使用来源B",
            command=lambda: self._run_action(lambda: self._resolve_final_conflict_source("B")),
        ).pack(side="left", padx=6)
        ttk.Button(
            conflict_actions,
            text="A类：手工填写",
            command=lambda: self._run_action(self._resolve_final_conflict_manual),
        ).pack(side="left")
        ttk.Label(
            conflict_actions,
            text="必须由你选择；程序不会替你判断当前事实。",
            foreground="#9a6700",
        ).pack(side="left", padx=12)

        prices = ttk.LabelFrame(
            self.final_confirmation_content, text="三、价格导入预览", padding=8
        )
        prices.pack(fill="x", pady=(9, 0))
        self.final_price_summary_var = tk.StringVar()
        ttk.Label(
            prices, textvariable=self.final_price_summary_var, wraplength=1100
        ).pack(fill="x", anchor="w", pady=(0, 6))
        self.final_price_tree = self._build_final_preview_tree(
            prices,
            (
                ("category", "分类", 95), ("item", "物品", 230),
                ("attrs", "属性", 300), ("price", "游戏币价格", 110),
                ("date", "时间", 100), ("source", "来源文件", 280),
            ),
            height=8,
        )

        ai_frame = ttk.LabelFrame(
            self.final_confirmation_content, text="四、DeepSeek历史方案导入预览", padding=8
        )
        ai_frame.pack(fill="x", pady=(9, 0))
        self.final_ai_summary_var = tk.StringVar()
        ttk.Label(
            ai_frame, textvariable=self.final_ai_summary_var, wraplength=1100
        ).pack(fill="x", anchor="w", pady=(0, 6))
        self.final_ai_tree = self._build_final_preview_tree(
            ai_frame,
            (
                ("file", "文件", 360), ("time", "分析时间", 110),
                ("categories", "内容分类", 360), ("source_type", "source_type", 130),
                ("reference", "事实权限", 150),
            ),
            height=4,
        )

        plan = ttk.LabelFrame(
            self.final_confirmation_content, text="五、最终将创建或写入", padding=8
        )
        plan.pack(fill="x", pady=(9, 0))
        self.final_write_plan_var = tk.StringVar()
        ttk.Label(
            plan, textvariable=self.final_write_plan_var, wraplength=1100
        ).pack(fill="x", anchor="w")

        actions = ttk.LabelFrame(window, text="六、最终确认", padding=8)
        self.final_confirmation_actions = actions
        actions.grid(row=2, column=0, sticky="ew", padx=14, pady=(8, 12))
        actions.columnconfigure(0, weight=1)
        self.final_confirmation_gate_var = tk.StringVar()
        ttk.Label(
            actions,
            textvariable=self.final_confirmation_gate_var,
            wraplength=800,
            foreground="#9a6700",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ttk.Button(
            actions,
            text="刷新确认页",
            command=lambda: self._run_action(self._refresh_final_import_confirmation),
        ).grid(row=0, column=1, padx=(0, 6))
        ttk.Button(
            actions, text="返回继续修改", command=self._close_final_import_confirmation
        ).grid(row=0, column=2, padx=(0, 6))
        self.final_confirm_write_button = ttk.Button(
            actions,
            text="我已核对，确认正式写入",
            command=lambda: self._run_action(self._confirm_from_final_import_page),
            state="disabled",
        )
        self.final_confirm_write_button.grid(row=0, column=3)
        self._refresh_final_import_confirmation()

    def _confirm_all_final_accounts(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        preview = self.batch_import_service.get_account_preview(self.current_batch_id)
        accounts = preview["accounts"]
        if not accounts:
            raise ValidationError("没有识别到账号")
        lines = "\n".join(
            f"{row['slot_no']}号 {row['character_name']}：{row['account_type']}"
            for row in accounts
        )
        if not messagebox.askyesno(
            "确认账号结构（尚不写正式库）",
            f"请核对以下账号归属：\n\n{lines}\n\n"
            "确认后只解除预览门禁，不会写入正式数据库。",
            parent=self.batch_final_confirmation_window or self,
        ):
            return
        for row in accounts:
            if row["review_status"] == "PENDING":
                self.batch_import_service.confirm_preview_account(
                    self.current_batch_id, row["account_key"]
                )
        self._refresh_batch_preview()
        self._refresh_final_import_confirmation()
        self._success("6个账号结构已在预览中确认；正式数据库仍未写入")

    def _selected_final_conflict(self) -> dict[str, Any]:
        selection = self.final_conflict_tree.selection()
        if not selection:
            raise ValidationError("请先在冲突列表中选择一项A类冲突")
        conflict_id = int(selection[0])
        final = self.batch_import_service.get_final_confirmation_preview(
            self.current_batch_id
        )
        for row in final["conflicts"].get("A", []):
            if int(row["conflict_id"]) == conflict_id:
                return row
        raise ValidationError("只能在这里处理A类当前事实冲突")

    def _resolve_final_conflict_source(self, source: str) -> None:
        row = self._selected_final_conflict()
        segment_id = int(
            row["source_a_segment_id"] if source == "A" else row["source_b_segment_id"]
        )
        self.batch_import_service.resolve_conflict(
            int(row["conflict_id"]),
            resolution="USE_SOURCE",
            selected_source_segment_id=segment_id,
            note=f"用户在最终确认页选择来源{source}",
        )
        self._refresh_batch_preview()
        self._refresh_final_import_confirmation()
        self._success(f"A类冲突已选择来源{source}；正式数据库仍未写入")

    def _resolve_final_conflict_manual(self) -> None:
        row = self._selected_final_conflict()
        value = simpledialog.askstring(
            "手工确认当前事实",
            f"请输入 {row['account_label']} 的 {row['section_name']}.{row['field_name']}：",
            parent=self.batch_final_confirmation_window or self,
        )
        if value is None:
            return
        self.batch_import_service.resolve_conflict(
            int(row["conflict_id"]),
            resolution="MANUAL",
            manual_value=value.strip(),
            note="用户在最终确认页手工填写当前事实",
        )
        self._refresh_batch_preview()
        self._refresh_final_import_confirmation()
        self._success("A类冲突已手工确认；正式数据库仍未写入")

    def _close_final_import_confirmation(self) -> None:
        if (
            self.batch_final_confirmation_window is not None
            and self.batch_final_confirmation_window.winfo_exists()
        ):
            self.batch_final_confirmation_window.destroy()
        self.batch_final_confirmation_window = None

    def _refresh_final_import_confirmation(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可查看的导入批次")
        if (
            self.batch_final_confirmation_window is None
            or not self.batch_final_confirmation_window.winfo_exists()
        ):
            return
        final = self.batch_import_service.get_final_confirmation_preview(
            self.current_batch_id
        )
        self.final_confirmation_heading_var.set(
            f"五开：{final['group_name']}    服务器：{final['server_name'] or '未识别'}    "
            f"批次：#{final['batch']['batch_id']}    当前状态：只读预览"
            + (
                f"    事实版本：{final['account_fact_version_label']}（优先级100）"
                if final.get("account_fact_source") else ""
            )
        )
        self.final_confirm_accounts_button.configure(
            text=f"确认{final['account_count']}个账号结构（仅记录预览确认）"
        )
        combat_text = "、".join(
            f"{row['slot_no']}号" for row in final["combat_accounts"]
        ) or "无"
        auxiliary_text = "、".join(
            f"{row['slot_no']}号{row['character_name']}" for row in final["auxiliary_accounts"]
        ) or "无"
        self.final_account_structure_var.set(
            f"参战账号：{combat_text}    辅助账号：{auxiliary_text}。"
            "辅助账号保留在预览中，保存方式未确认前不会被跳过或丢失。"
        )
        for item in self.final_account_tree.get_children():
            self.final_account_tree.delete(item)
        for row in final["accounts"]:
            self.final_account_tree.insert(
                "", "end",
                values=(
                    f"{row['slot_no']}号" if row.get("slot_no") else "未识别",
                    row["account_type"], row["character_name"],
                    row["level"] if row["level"] is not None else "-", row["sect"],
                    row["role_position"], f"{row['completeness']['overall']}%",
                    "、".join(row["file_names"]),
                ),
            )

        counts = final["conflict_category_counts"]
        self.final_conflict_summary_var.set(
            f"必须确认 A类：{counts.get('A', 0)}项；历史版本 B类：{counts.get('B', 0)}项；"
            f"补充资料 C类：{counts.get('C', 0)}项。"
            "A类未处理时禁止正式写入；C类允许合并；历史AI方案始终单独保存。"
        )
        for item in self.final_conflict_tree.get_children():
            self.final_conflict_tree.delete(item)
        category_labels = {"A": "A 必须确认", "B": "B 历史版本", "C": "C 补充资料"}
        action_labels = {
            "A": "人工选择/修正", "B": "保留时间线", "C": "合并非空值",
        }
        for category in ("A", "B", "C"):
            for row in final["conflicts"].get(category, []):
                self.final_conflict_tree.insert(
                    "", "end", iid=str(row["conflict_id"]),
                    values=(
                        category_labels[category], row["account_label"],
                        f"{row['section_name']}.{row['field_name']}",
                        f"{row['source_a_file_name']}：{row['source_a_value']}",
                        f"{row['source_b_file_name']}：{row['source_b_value']}",
                        action_labels[category],
                    ),
                )

        price_counts = final["price_category_counts"]
        self.final_price_summary_var.set(
            f"共{final['price_count']}条历史价格样本；摆摊记录{price_counts.get('摆摊记录', 0)}、"
            f"估值记录{price_counts.get('估值记录', 0)}、历史价格{price_counts.get('历史价格', 0)}、"
            f"预算记录{price_counts.get('预算记录', 0)}。用户最终确认后目标表：price_records。"
        )
        for item in self.final_price_tree.get_children():
            self.final_price_tree.delete(item)
        for row in final["prices"]:
            amount = row.get("game_coin_wan")
            price_text = f"{amount:g}万" if isinstance(amount, (int, float)) else row.get("price_text")
            self.final_price_tree.insert(
                "", "end",
                values=(
                    row.get("source_kind") or "历史价格", row.get("item_name") or "",
                    row.get("attributes") or "", price_text or "", row.get("observed_at") or "",
                    row.get("source_file") or "",
                ),
            )

        self.final_ai_summary_var.set(
            f"共{final['historical_ai_plan_count']}份历史AI方案；source_type="
            f"{final['historical_ai_source_type']}；reference_only=true。"
            "这些方案只供参考，不能覆盖当前账号事实。"
        )
        for item in self.final_ai_tree.get_children():
            self.final_ai_tree.delete(item)
        for row in final["historical_ai_plans"]:
            self.final_ai_tree.insert(
                "", "end",
                values=(
                    row["file_name"], row.get("analysis_time") or "未识别",
                    "、".join(row.get("categories") or []), row["source_type"],
                    "仅供参考" if row.get("reference_only") else "未限制",
                ),
            )

        planned = final["will_create"]
        group_action = "创建1个五开组合" if planned["group_count"] else "更新现有五开组合"
        self.final_write_plan_var.set(
            f"将{group_action}；创建/更新{planned['account_count']}个账号；"
            f"生成{planned['initial_snapshot_count']}个初始或新快照；"
            f"准备写入{planned['price_record_count']}条历史价格；"
            f"保存{planned['historical_ai_plan_count']}份AI历史方案。"
            + (
                f" 本批将确认为{final['account_fact_version_label']}，旧版本继续保留，"
                "AI只读取最新确认事实版本。"
                if final.get("account_fact_source") else ""
            )
            + "任何一项都必须在用户最终确认后才能执行。"
        )
        if final["blocking_reasons"]:
            gate_text = "当前不能正式写入：" + "；".join(final["blocking_reasons"])
        else:
            gate_text = "所有确认门禁已通过。点击右侧按钮后还会再次询问，未确认不会写入。"
        self.final_confirmation_gate_var.set(gate_text)
        self.final_confirm_write_button.configure(
            state="normal" if final["confirmation_allowed"] else "disabled"
        )

    def _confirm_from_final_import_page(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("当前没有可确认的导入批次")
        final = self.batch_import_service.get_final_confirmation_preview(
            self.current_batch_id
        )
        if not final["confirmation_allowed"]:
            raise ValidationError(
                "最终导入门禁尚未通过：" + "；".join(final["blocking_reasons"])
            )
        if not messagebox.askyesno(
            "最后一次确认：正式写入",
            (
                "最终摘要：\n\n"
                f"创建账号：{final['account_count']}个\n"
                f"历史价格：{final['price_count']}条（非实时行情）\n"
                f"AI历史方案：{final['historical_ai_plan_count']}份（仅供参考）\n\n"
                "将建立当前账号状态并保留全部来源及后台更新记录；不会运行AI分析。\n"
                "确认现在正式写入吗？"
            ),
            parent=self.batch_final_confirmation_window or self,
        ):
            self._success("用户取消正式写入，正式数据库未修改")
            return
        result = self.batch_import_service.confirm_final_import(
            self.current_batch_id,
            expected_account_count=final["account_count"],
            expected_price_count=final["price_count"],
            expected_ai_plan_count=final["historical_ai_plan_count"],
            proposed_group_name=self.batch_proposed_group_name_var.get(),
            proposed_server_name=self.batch_proposed_server_var.get(),
        )
        confirmation = result.confirmation
        diagnostic = self.account_diagnostic_service.diagnose_group(confirmation.group_id)
        report_path = self._write_formal_import_report(result)
        self._refresh_groups(confirmation.group_id)
        first_account_id = confirmation.account_ids[0] if confirmation.account_ids else None
        self._refresh_accounts(first_account_id)
        self._refresh_knowledge_counts()
        if hasattr(self, "third_stage_ui"):
            self.third_stage_ui.refresh_context()
        self._refresh_batch_preview()
        self._close_final_import_confirmation()
        messagebox.showinfo(
            "正式导入完成",
            f"已创建/更新账号{len(confirmation.account_ids)}个，"
            f"更新当前账号状态{len(confirmation.snapshot_ids)}个，"
            f"写入历史价格{len(result.price_record_ids)}条，"
            f"保存AI历史方案{result.historical_ai_plan_count}份。\n\n"
            f"账号数据诊断：{diagnostic['success_count']}/{diagnostic['account_count']}个账号读取成功，"
            f"平均AI可读取{diagnostic['average_readable_percent']}%。\n\n"
            f"正式导入报告：{report_path}\n\n未运行AI分析。",
            parent=self,
        )

    def _write_formal_import_report(self, result: Any) -> Path:
        desktop = Path.home() / "Desktop"
        desktop.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = desktop / f"梦幻账号成长投资助手_正式导入报告_{timestamp}.txt"
        confirmation = result.confirmation
        group = self.repository.get_group(confirmation.group_id) or {}
        accounts = self.repository.list_accounts(confirmation.group_id)
        lines = [
            "梦幻账号成长投资助手 正式导入报告",
            "=" * 42,
            f"导入时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
            f"五开组合：{group.get('group_name', '')}",
            f"服务器：{group.get('server_name', '')}",
            "",
            "账号结构：",
        ]
        lines.extend(
            f"- {row['slot_no']}号 {row['character_name']} / {row['sect']} / {row['account_type']}"
            for row in accounts
        )
        lines.extend(
            [
                "",
                f"账号档案：{len(confirmation.account_ids)}个",
                f"本次新快照：{len(confirmation.snapshot_ids)}个",
                f"来源资料关联：{len(confirmation.personal_document_ids)}份",
                f"历史价格：{len(result.price_record_ids)}条（is_realtime=0，非实时行情）",
                f"AI历史方案：{result.historical_ai_plan_count}份（reference_only=true）",
                "旧账号资料与旧快照：全部保留",
                "AI分析：未运行",
            ]
        )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def _confirm_batch_import(self) -> None:
        if self.current_batch_id is None:
            raise ValidationError("请先批量解析并生成导入预览")
        account_preview = self.batch_import_service.get_account_preview(
            self.current_batch_id
        )
        if not account_preview["ready_for_snapshot"]:
            raise ValidationError(
                "账号信息或冲突尚未确认完成。请先点击“下一步：确认账号信息”逐个处理。"
            )
        confirmed = messagebox.askyesno(
            "确认写入正式账号库",
            (
                f"即将确认导入批次#{self.current_batch_id}。\n\n"
                "首次导入会创建五开组合、账号档案和当前状态；"
                "已有账号会更新当前状态，后台保留更新记录；"
                "历史AI方案只保存为参考。是否继续？"
            ),
            parent=self,
        )
        if not confirmed:
            self._success("用户取消写入，正式账号数据未修改")
            return
        result = self.batch_import_service.confirm_batch(
            self.current_batch_id,
            proposed_group_name=self.batch_proposed_group_name_var.get(),
            proposed_server_name=self.batch_proposed_server_var.get(),
        )
        diagnostic = self.account_diagnostic_service.diagnose_group(result.group_id)
        self._refresh_groups(result.group_id)
        first_account_id = result.account_ids[0] if result.account_ids else None
        self._refresh_accounts(first_account_id)
        self._refresh_knowledge_counts()
        self._refresh_batch_preview()
        self.batch_account_preview_button.configure(state="disabled")
        self.batch_confirm_snapshot_button.configure(state="disabled")
        self._close_batch_account_preview()
        accounts = self.repository.list_accounts(result.group_id)
        created_lines = "\n".join(
            f"账号{row['slot_no']}：{row['character_name']}（{row['sect'] or '门派未填'}）"
            for row in accounts
        )
        open_panorama = messagebox.askyesno(
            "导入成功",
            (
                f"已创建/更新五开组合：{account_preview['batch']['group_label']}\n\n"
                f"{created_lines or '本次没有创建账号'}\n\n"
                f"生成{len(result.snapshot_ids)}个新快照，保存"
                f"{len(result.personal_document_ids)}份来源资料。\n\n"
                f"自动读取诊断：{diagnostic['success_count']}/{diagnostic['account_count']}个账号成功，"
                f"平均AI可读取{diagnostic['average_readable_percent']}%。\n\n"
                "是否立即进入账号全景档案查看？"
            ),
            parent=self,
        )
        self.status_var.set(
            f"导入完成：五开#{result.group_id}，账号{len(result.account_ids)}个，"
            f"新快照{len(result.snapshot_ids)}个"
        )
        if open_panorama and first_account_id is not None:
            self._navigate_to_page(self.panorama_tab, self._refresh_panorama_versions)

    # ----- daily home dashboard -----

    def _build_home_tab_v07_legacy(self) -> None:
        self.home_tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(self.home_tab, text="首页总览")
        heading = ttk.Frame(self.home_tab)
        heading.pack(fill="x")
        ttk.Label(
            heading, text="今日账号总览", font=("Microsoft YaHei UI", 16, "bold")
        ).pack(side="left")
        ttk.Button(heading, text="刷新", command=self._refresh_home).pack(side="right")
        ttk.Button(
            heading,
            text="快速更新账号",
            command=lambda: self._navigate_to_page(self.realtime_update_ui.tab),
        ).pack(side="right", padx=8)
        ttk.Button(
            heading,
            text="导入账号资料",
            command=self._open_first_account_import,
        ).pack(side="right")

        cards = ttk.Frame(self.home_tab)
        cards.pack(fill="x", pady=(12, 10))
        self.home_status_var = tk.StringVar(value="尚未选择五开")
        self.home_value_var = tk.StringVar(value="未填写")
        self.home_shortfall_var = tk.StringVar(value="等待检查")
        self.home_recent_var = tk.StringVar(value="尚无变化记录")
        self.home_ai_var = tk.StringVar(value="尚无正式AI建议")
        for index, (title, variable) in enumerate(
            (
                ("五开状态", self.home_status_var),
                ("当前价值", self.home_value_var),
                ("最大短板", self.home_shortfall_var),
                ("最近变化", self.home_recent_var),
                ("AI建议", self.home_ai_var),
            )
        ):
            card = ttk.LabelFrame(cards, text=title, padding=10)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 8 if index < 4 else 0))
            ttk.Label(
                card,
                textvariable=variable,
                wraplength=175,
                justify="left",
                font=("Microsoft YaHei UI", 10, "bold"),
            ).pack(fill="both", expand=True)
            cards.columnconfigure(index, weight=1, uniform="home")

        detail_frame = ttk.LabelFrame(
            self.home_tab, text="五个账号最新确认状态", padding=8
        )
        detail_frame.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(detail_frame, orient="vertical")
        scroll.pack(side="right", fill="y")
        self.home_detail_text = tk.Text(
            detail_frame,
            wrap="word",
            font=("Microsoft YaHei UI", 10),
            yscrollcommand=scroll.set,
        )
        self.home_detail_text.pack(side="left", fill="both", expand=True)
        scroll.configure(command=self.home_detail_text.yview)
        self.home_detail_text.configure(state="disabled")

    def _refresh_home_v07_legacy(self) -> None:
        if not hasattr(self, "home_detail_text"):
            return
        if self.current_group_id is None:
            self.home_status_var.set("尚未选择五开")
            self.home_value_var.set("未填写")
            self.home_shortfall_var.set("先建立账号档案")
            self.home_recent_var.set("等待首次导入")
            self.home_ai_var.set("尚无正式AI建议")
            self._show_text(
                self.home_detail_text,
                "还没有账号档案。请点击上方“导入账号资料”，按“导入资料 → 自动识别账号 → 确认 → 创建账号档案”完成首次使用。",
            )
            return
        group = self.repository.get_group(int(self.current_group_id))
        strategy_code = str((group or {}).get("strategic_goal") or "SELL_GROWTH")
        self.home_strategy_var.set(STRATEGIC_GOAL_LABELS.get(strategy_code, "养号出售"))
        accounts = self.repository.list_accounts(int(self.current_group_id))
        self._refresh_home_account_cards(accounts)
        self._refresh_home_market()
        self.home_growth_payload = self.daily_decision_service.build(
            int(self.current_group_id)
        )
        inspection = self.home_growth_payload.get("daily_inspection") or {}
        yesterday = inspection.get("yesterday_changes") or {}
        issue = inspection.get("current_max_issue") or {}
        market_inspection = inspection.get("market_opportunity") or {}
        pending_inspection = inspection.get("pending_items") or {}
        risks = inspection.get("risk_reminders") or []
        self.home_inspection_var.set(
            "昨日：" + str(yesterday.get("summary") or "未记录变化")
            + "\n当前问题：" + str(issue.get("task") or "待确认")
            + "\n市场：" + str(market_inspection.get("summary") or "暂无机会")
            + "\n风险：" + str(risks[0] if risks else "暂无数据触发风险")
            + "\n待确认：" + str(pending_inspection.get("summary") or "无")
        )
        self.home_stage_var.set(self.home_growth_payload["stage"])
        group_display = self.panorama_service.build_group_display(int(self.current_group_id))
        display_group_name = group_display["display_group_name"]
        active_count = sum(row["status"] == "ACTIVE" for row in accounts)
        snapshots: dict[int, dict[str, Any] | None] = {
            int(row["account_id"]): self.repository.get_latest_snapshot(int(row["account_id"]))
            for row in accounts
        }
        snapshot_count = sum(snapshot is not None for snapshot in snapshots.values())
        self.home_status_var.set(
            f"{group['group_name']}\n{len(accounts)}/5个账号，{active_count}个正常，"
            f"{snapshot_count}个有确认快照"
        )

        total_yuan = 0.0
        known_values = 0
        lines = [
            f"五开组合：{group['group_name']}｜服务器：{group['server_name'] or '未填写'}",
            "",
        ]
        shortfall_candidates: list[str] = []
        for account in accounts:
            account_id = int(account["account_id"])
            snapshot = snapshots[account_id]
            value_rows = self.repository.list_account_values(account_id)
            value = (
                value_rows[0]["total_value_yuan"]
                if value_rows else account.get("current_estimated_value_yuan")
            )
            if value is not None:
                total_yuan += float(value)
                known_values += 1
            if snapshot is None:
                shortfall_candidates.append(f"{account['slot_no']}号尚无确认快照")
                snapshot_label = "无快照"
                equipment_count = 0
                pet_count = 0
            else:
                snapshot_label = f"V{snapshot['version_no']} / snapshot_id:{snapshot['snapshot_id']}"
                equipment_count = len(snapshot.get("equipment") or [])
                pet_count = len(snapshot.get("pets") or [])
                character = snapshot.get("character") or {}
                missing_core = sum(
                    character.get(field) in (None, "")
                    for field in ("hp", "mp", "damage", "spell_damage", "defense", "speed")
                )
                if missing_core:
                    shortfall_candidates.append(
                        f"{account['slot_no']}号缺{missing_core}项核心人物属性"
                    )
                elif equipment_count == 0:
                    shortfall_candidates.append(f"{account['slot_no']}号尚无装备摘要")
                elif pet_count == 0:
                    shortfall_candidates.append(f"{account['slot_no']}号尚无宝宝摘要")
            lines.append(
                f"{account['slot_no']}号｜{account['character_name']}｜{account['sect'] or '门派未填'}｜"
                f"{snapshot_label}｜装备{equipment_count}件｜宝宝{pet_count}只｜"
                f"价值{self._dual_from_yuan(value)}"
            )

        self.home_value_var.set(
            self._dual_from_yuan(total_yuan) + f"\n已记录{known_values}/{len(accounts)}个账号"
            if known_values else "尚无人工价值记录"
        )
        self.home_shortfall_var.set(
            shortfall_candidates[0] if shortfall_candidates else "档案基础项已齐，等待正式分析"
        )
        investments = self.repository.list_investments(int(self.current_group_id))
        if investments:
            latest_investment = investments[0]
            self.home_recent_var.set(
                f"{latest_investment['investment_date']}\n"
                f"{latest_investment['target_name']}\n"
                f"{self._investment_display(latest_investment)}"
            )
        elif snapshot_count:
            latest_account = max(
                (
                    (
                        (snapshots[int(account["account_id"])] or {}).get(
                            "snapshot_id", 0
                        ),
                        account,
                    )
                    for account in accounts
                    if snapshots[int(account["account_id"])] is not None
                ),
                key=lambda item: item[0],
            )
            self.home_recent_var.set(
                f"最新快照 snapshot_id:{latest_account[0]}\n"
                f"{latest_account[1]['slot_no']}号·{latest_account[1]['character_name']}"
            )
        else:
            self.home_recent_var.set("尚无投资或快照变化")

        latest_ai = None
        for run in self.analysis_repository.list_analysis_runs(
            int(self.current_group_id), limit=50
        ):
            if run["status"] == "COMPLETED":
                latest_ai = self.analysis_repository.get_analysis_run(
                    int(run["analysis_run_id"])
                )
                break
        ai_advice = "尚无正式AI建议；可进入AI助手完成分析"
        if latest_ai:
            output = latest_ai.get("final_output") or {}
            plans = output.get("plans") or []
            plan_a = next((item for item in plans if item.get("plan_code") == "A"), None)
            if plan_a:
                steps = plan_a.get("steps") or []
                ai_advice = str(
                    (steps[0].get("action") if steps else None)
                    or plan_a.get("summary")
                    or ai_advice
                )
                lines.extend(
                    ("", f"最近正式分析：analysis_run_id:{latest_ai['analysis_run_id']}", f"建议：{ai_advice}")
                )
        self.home_ai_var.set(ai_advice)
        if len(accounts) < 5:
            lines.extend(("", f"提示：当前只录入{len(accounts)}个账号，正式五开AI分析会被完整性规则拦截。"))
        self._show_text(self.home_detail_text, "\n".join(lines))

    # ----- V0.8 daily decision center -----

    def _build_home_tab(self) -> None:
        self.home_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.home_tab, text="首页·五开驾驶舱")

        frame_background = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
        self.home_canvas = tk.Canvas(
            self.home_tab,
            highlightthickness=0,
            borderwidth=0,
            background=frame_background,
        )
        self.home_page_scrollbar = ttk.Scrollbar(
            self.home_tab, orient="vertical", command=self.home_canvas.yview
        )
        self.home_canvas.configure(yscrollcommand=self.home_page_scrollbar.set)
        self.home_canvas.pack(side="left", fill="both", expand=True)
        self.home_page_scrollbar.pack(side="right", fill="y")
        self.home_content = ttk.Frame(self.home_canvas, padding=8)
        self.home_content_window = self.home_canvas.create_window(
            (0, 0), window=self.home_content, anchor="nw"
        )

        def resize_home_content(event: tk.Event) -> None:
            self.home_canvas.itemconfigure(self.home_content_window, width=event.width)

        def refresh_home_scrollregion(_event: tk.Event | None = None) -> None:
            bounds = self.home_canvas.bbox("all")
            if bounds is not None:
                self.home_canvas.configure(scrollregion=bounds)

        self.home_canvas.bind("<Configure>", resize_home_content)
        self.home_content.bind("<Configure>", refresh_home_scrollregion)

        heading = ttk.Frame(self.home_content)
        self.home_header_frame = heading
        heading.pack(fill="x")
        title_box = ttk.Frame(heading)
        title_box.grid(row=0, column=0, columnspan=2, sticky="ew")
        heading.columnconfigure(0, weight=1)
        heading.columnconfigure(1, weight=0)
        ttk.Label(
            title_box,
            text="五开驾驶舱",
            font=("Microsoft YaHei UI", 15, "bold"),
        ).pack(anchor="w")
        self.home_ai_hint_label = ttk.Label(
            title_box,
            text="集中查看五开阶段、最大短板、培养优先级、数据完整度和账号状态。",
            foreground="#5b6570",
            wraplength=650,
            justify="left",
        )
        self.home_ai_hint_label.pack(fill="x", anchor="w")
        self.home_data_update_var = tk.StringVar(value="最近数据更新时间：正在读取")
        self.home_ai_read_state_var = tk.StringVar(value="AI读取状态：等待分析")
        self.home_account_data_state_var = tk.StringVar(value="账号数据状态：正在检查")
        home_data_state = ttk.Frame(title_box)
        home_data_state.pack(fill="x", pady=(3, 0))
        self.home_data_state_labels = []
        for column, (variable, color) in enumerate(
            (
                (self.home_data_update_var, "#5b6570"),
                (self.home_ai_read_state_var, "#1f4e79"),
                (self.home_account_data_state_var, "#1f6d42"),
            )
        ):
            label = ttk.Label(
                home_data_state,
                textvariable=variable,
                foreground=color,
                wraplength=260,
                justify="left",
            )
            label.grid(
                row=0,
                column=column,
                sticky="nw",
                padx=(0, 12 if column < 2 else 0),
            )
            home_data_state.columnconfigure(column, weight=1, uniform="home_data_state")
            self.home_data_state_labels.append(label)
        goal_box = ttk.Frame(heading)
        goal_box.grid(row=1, column=0, sticky="w", pady=(7, 0))
        ttk.Label(goal_box, text="战略目标").pack(side="left")
        self.home_strategy_var = tk.StringVar(value="养号出售")
        self.home_strategy_combo = ttk.Combobox(
            goal_box,
            textvariable=self.home_strategy_var,
            values=tuple(STRATEGIC_GOAL_CODES),
            state="readonly",
            width=14,
        )
        self.home_strategy_combo.pack(side="left", padx=(5, 4))
        ttk.Button(
            goal_box,
            text="保存",
            command=lambda: self._run_action(self._save_home_strategic_goal),
        ).pack(side="left")
        self.home_full_refresh_button = ttk.Button(
            goal_box,
            text="全量分析更新",
            command=self._start_full_analysis_refresh,
        )
        self.home_full_refresh_button.pack(side="left", padx=(8, 0))
        home_heading_actions = ttk.Frame(heading)
        self.home_heading_actions = home_heading_actions
        home_heading_actions.grid(
            row=1, column=1, sticky="e", pady=(7, 0)
        )
        for label, target in (
            ("正式分析", self.third_stage_ui.ai_tab),
            ("活动推荐", self.third_stage_ui.activity_tab),
            ("分析历史", self.third_stage_ui.history_tab),
        ):
            ttk.Button(
                home_heading_actions,
                text=label,
                command=lambda frame=target: self._navigate_to_page(frame),
            ).pack(side="left", padx=(6, 0))
        heading.bind(
            "<Configure>",
            lambda event: (
                self.home_ai_hint_label.configure(
                    wraplength=max(360, int(event.width) - 360)
                ),
                [
                    label.configure(wraplength=max(180, int(event.width / 3) - 35))
                    for label in self.home_data_state_labels
                ],
            ),
            add="+",
        )

        advisor_daily_card = ttk.LabelFrame(
            self.home_content, text="每日AI顾问摘要", padding=(10, 8)
        )
        advisor_daily_card.pack(fill="x", pady=(9, 4))
        advisor_daily_toolbar = ttk.Frame(advisor_daily_card)
        advisor_daily_toolbar.pack(fill="x")
        self.home_daily_advisor_status_var = tk.StringVar(
            value="等待读取最新确认事实与已确认用户偏好"
        )
        ttk.Label(
            advisor_daily_toolbar,
            textvariable=self.home_daily_advisor_status_var,
            foreground="#5b6570",
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            advisor_daily_toolbar,
            text="继续问AI",
            command=lambda: self._open_ai_chat_window(),
        ).pack(side="right")
        ttk.Button(
            advisor_daily_toolbar,
            text="重新分析",
            command=lambda: self._refresh_home(force=True),
        ).pack(side="right", padx=(0, 6))
        self.home_daily_advisor_var = tk.StringVar(
            value="正在准备今日账号状态、最大问题和前三项建议……"
        )
        advisor_table_wrap = ttk.Frame(advisor_daily_card)
        advisor_table_wrap.pack(fill="x", pady=(5, 0))
        self.home_daily_advisor_tree = ttk.Treeview(
            advisor_table_wrap,
            columns=("category", "project", "detail"),
            show="headings",
            height=8,
        )
        self.home_daily_advisor_tree.heading("category", text="项目")
        self.home_daily_advisor_tree.heading("project", text="当前判断 / 建议")
        self.home_daily_advisor_tree.heading("detail", text="原因 / 风险 / 依据")
        self.home_daily_advisor_tree.column(
            "category", width=120, minwidth=90, stretch=False, anchor="center"
        )
        self.home_daily_advisor_tree.column(
            "project", width=420, minwidth=260, stretch=True, anchor="w"
        )
        self.home_daily_advisor_tree.column(
            "detail", width=510, minwidth=280, stretch=True, anchor="w"
        )
        advisor_table_scroll = ttk.Scrollbar(
            advisor_table_wrap,
            orient="vertical",
            command=self.home_daily_advisor_tree.yview,
        )
        advisor_controls = self._install_table_controls(
            advisor_table_wrap,
            self.home_daily_advisor_tree,
            layout_key="home_daily_advisor",
            weights=(0.14, 0.39, 0.47),
            minimums=(90, 210, 240),
        )
        advisor_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.home_daily_advisor_tree.configure(yscrollcommand=advisor_table_scroll.set)
        self.home_daily_advisor_tree.grid(row=1, column=0, sticky="nsew")
        advisor_table_scroll.grid(row=1, column=1, sticky="ns")
        advisor_table_wrap.columnconfigure(0, weight=1)
        advisor_table_wrap.rowconfigure(1, weight=1)
        self.home_daily_advisor_var.trace_add(
            "write", lambda *_args: self._refresh_home_daily_advisor_table()
        )
        self._refresh_home_daily_advisor_table()

        v6_center = ttk.LabelFrame(
            self.home_content, text="V8 智能经营中心", padding=(10, 8)
        )
        v6_center.pack(fill="x", pady=(5, 4))
        for column in range(3):
            v6_center.columnconfigure(column, weight=1, uniform="v6_boss")

        plan_card = ttk.LabelFrame(v6_center, text="AI执行计划", padding=7)
        plan_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.home_v6_execution_var = tk.StringVar(value="正在生成今日执行计划……")
        self.home_v6_execution_tree = self._create_structured_text_table(
            plan_card, self.home_v6_execution_var, height=8,
            item_heading="执行项目", content_heading="当前安排",
            item_width=88, content_width=215, content_chars=18,
        )
        ttk.Button(
            plan_card, text="打开执行计划", command=self._open_v6_execution_center
        ).pack(anchor="e", pady=(6, 0))
        ttk.Button(
            plan_card, text="今日经营汇报", command=self._open_v7_operating_report
        ).pack(anchor="e", pady=(4, 0))

        asset_card = ttk.LabelFrame(v6_center, text="资产与资料", padding=7)
        asset_card.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        self.home_v6_asset_var = tk.StringVar(value="正在检查闲置资产与资料缺口……")
        self.home_v6_asset_tree = self._create_structured_text_table(
            asset_card, self.home_v6_asset_var, height=8,
            item_heading="资产项目", content_heading="当前状态",
            item_width=88, content_width=215, content_chars=18,
        )
        asset_actions = ttk.Frame(asset_card)
        asset_actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            asset_actions, text="资产调配", command=self._open_v6_asset_center
        ).pack(side="left")
        ttk.Button(
            asset_actions, text="资料提醒", command=self._open_v6_completeness
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            asset_actions, text="投资模拟", command=self._open_v7_investment_simulator
        ).pack(side="left", padx=(6, 0))

        report_card = ttk.LabelFrame(v6_center, text="成长与系统", padding=7)
        report_card.grid(row=0, column=2, sticky="nsew")
        self.home_v6_report_var = tk.StringVar(value="正在生成周报、月报和系统状态……")
        self.home_v6_report_tree = self._create_structured_text_table(
            report_card, self.home_v6_report_var, height=8,
            item_heading="成长项目", content_heading="当前结果",
            item_width=88, content_width=215, content_chars=18,
        )
        report_actions = ttk.Frame(report_card)
        report_actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            report_actions, text="周报/月报", command=self._open_v6_growth_reports
        ).pack(side="left")
        ttk.Button(
            report_actions, text="知识成长", command=self._open_v6_knowledge_status
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            report_actions, text="阶段路线", command=self._open_v7_team_route
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            report_actions, text="模型/项目健康", command=self._open_v7_system_health
        ).pack(side="left", padx=(6, 0))

        activity_card = ttk.LabelFrame(
            self.home_content, text="活动提醒", padding=(10, 7)
        )
        activity_card.pack(fill="x", pady=(9, 4))
        activity_toolbar = ttk.Frame(activity_card)
        activity_toolbar.pack(fill="x")
        self.home_activity_update_status_var = tk.StringVar(
            value="活动事实：等待今日首次更新"
        )
        ttk.Label(
            activity_toolbar,
            textvariable=self.home_activity_update_status_var,
            foreground="#5b6570",
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            activity_toolbar,
            text="查看每日活动",
            command=lambda: self._select_navigation_group("每日活动"),
        ).pack(side="right")
        self.home_activity_reminder_var = tk.StringVar(
            value="正在等待有来源的今日活动与明日高奖励活动。"
        )
        self.home_activity_reminder_tree = self._create_structured_text_table(
            activity_card,
            self.home_activity_reminder_var,
            height=8,
            item_heading="活动项目",
            content_heading="时间 / 奖励 / 适配说明",
            item_width=145,
            content_width=850,
            content_chars=64,
        )

        # V0.8.6：聊天是主要入口，回答区必须足够大且始终可见。
        chat_center = tk.LabelFrame(
            self.home_content,
            text="AI分析对话",
            padx=8,
            pady=6,
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.home_chat_frame = chat_center
        quick_row = ttk.Frame(chat_center)
        quick_row.pack(fill="x", pady=(0, 3))
        for label, question in (
            ("分析我的五开", "请分析我的五开整体情况，指出当前阶段和最需要处理的问题。"),
            ("查看当前短板", "请根据最新快照查看当前五开短板，不分析辅助号战斗能力。"),
            ("分析装备价格", "我想分析一件装备的适配和价格，请先告诉我需要提供哪些信息。"),
            ("制定提升方案", "请根据当前账号资料制定低成本提升方案。"),
            ("适合玩法", "请根据当前参战账号配置分析适合的日常任务和副本，不生成任务清单。"),
        ):
            ttk.Button(
                quick_row,
                text=label,
                command=lambda value=question: self._set_ai_quick_question(value),
            ).pack(side="left", padx=(0, 6))

        attachment_row = ttk.Frame(chat_center)
        attachment_row.pack(fill="x", pady=(0, 4))
        ttk.Button(
            attachment_row, text="添加文件/图片", command=self._select_ai_attachments
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            attachment_row, text="粘贴图片", command=self._paste_ai_images
        ).pack(side="left", padx=(0, 6))
        self.ai_attachment_confirm_button = ttk.Button(
            attachment_row, text="确认图片识别", command=self._confirm_ai_image_results,
            state="disabled",
        )
        self.ai_attachment_confirm_button.pack(side="left", padx=(0, 6))
        self.ai_attachment_save_button = ttk.Button(
            attachment_row, text="保存为市场观察", command=self._save_ai_image_observations,
            state="disabled",
        )
        self.ai_attachment_save_button.pack(side="left", padx=(0, 6))
        ttk.Button(
            attachment_row, text="清空附件", command=self._clear_ai_attachments
        ).pack(side="left")
        self.ai_attachment_var = tk.StringVar(
            value="未添加附件；文档和图片默认只用于当前分析。"
        )
        ttk.Label(
            chat_center, textvariable=self.ai_attachment_var, foreground="#5b6570",
            wraplength=980, justify="left",
        ).pack(fill="x", anchor="w", pady=(0, 3))

        self.ai_attachment_preview_host = ttk.Frame(chat_center)
        self.ai_attachment_preview_canvas = tk.Canvas(
            self.ai_attachment_preview_host, height=126, highlightthickness=0,
            background="#f7f9fb",
        )
        preview_scroll = ttk.Scrollbar(
            self.ai_attachment_preview_host, orient="horizontal",
            command=self.ai_attachment_preview_canvas.xview,
        )
        self.ai_attachment_preview_canvas.configure(xscrollcommand=preview_scroll.set)
        self.ai_attachment_preview_canvas.pack(fill="x", expand=True)
        preview_scroll.pack(fill="x")
        self.ai_attachment_preview_inner = ttk.Frame(self.ai_attachment_preview_canvas)
        self.ai_attachment_preview_canvas.create_window(
            (0, 0), window=self.ai_attachment_preview_inner, anchor="nw"
        )

        self.ai_stream_enabled_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            attachment_row,
            text="逐字显示回答",
            variable=self.ai_stream_enabled_var,
        ).pack(side="right")
        self.ai_model_route_combo = ttk.Combobox(
            attachment_row,
            state="readonly",
            width=27,
        )
        self.ai_model_route_combo.pack(side="right", padx=(4, 10))
        ttk.Label(attachment_row, text="模型").pack(side="right")
        self._ai_model_route_choices: dict[str, str] = {}
        self._refresh_ai_model_route_choices()

        copy_row = ttk.Frame(chat_center)
        copy_row.pack(fill="x", pady=(0, 4))
        self.ai_output_mode_var = tk.StringVar(
            value=OUTPUT_MODE_LABELS.get(
                self._ai_output_mode, OUTPUT_MODE_LABELS[OUTPUT_MODE_BOSS]
            )
        )
        ttk.Label(copy_row, text="回答模式").pack(side="left", padx=(0, 4))
        self.ai_output_mode_combo = ttk.Combobox(
            copy_row,
            textvariable=self.ai_output_mode_var,
            values=(
                OUTPUT_MODE_LABELS[OUTPUT_MODE_BOSS],
                OUTPUT_MODE_LABELS[OUTPUT_MODE_DETAILED],
                OUTPUT_MODE_LABELS[OUTPUT_MODE_EXPERT],
            ),
            state="readonly",
            width=15,
        )
        self.ai_output_mode_combo.pack(side="left", padx=(0, 8))
        self.ai_output_mode_combo.bind("<<ComboboxSelected>>", self._save_ai_output_mode)
        self.ai_solution_details_button = ttk.Button(
            copy_row,
            text="查看详细资料",
            command=self._show_ai_solution_details,
            state="disabled",
        )
        self.ai_solution_details_button.pack(side="left", padx=(0, 8))
        ttk.Button(copy_row, text="复制全部", command=self._copy_ai_response_markdown).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(copy_row, text="复制Markdown", command=self._copy_ai_response_markdown).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(copy_row, text="复制纯文本", command=self._copy_ai_response_plain).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(copy_row, text="复制选中内容", command=self._copy_ai_selected).pack(
            side="left"
        )
        self.ai_copy_status_var = tk.StringVar(value="")
        ttk.Label(copy_row, textvariable=self.ai_copy_status_var, foreground="#1f6d42").pack(
            side="right"
        )

        transcript_host = ttk.Frame(chat_center)
        transcript_host.pack(fill="both", expand=True)
        self.ai_chat_transcript_host = transcript_host
        self._ai_chat_display_entries: list[dict[str, str]] = []
        self._ai_chat_streaming = False
        self._ai_chat_selected_question_entry: int | None = None
        self._ai_chat_question_entry_indexes: list[int] = []
        self._ai_chat_question_list_refreshing = False
        transcript_panes = ttk.Panedwindow(transcript_host, orient="horizontal")
        transcript_panes.pack(fill="both", expand=True)
        question_panel = ttk.LabelFrame(
            transcript_panes, text="我的问题（点击定位回答）", padding=6
        )
        answer_panel = ttk.Frame(transcript_panes)
        transcript_panes.add(question_panel, weight=1)
        transcript_panes.add(answer_panel, weight=4)
        question_list_wrap = ttk.Frame(question_panel)
        question_list_wrap.pack(fill="both", expand=True)
        self.ai_chat_question_list = tk.Listbox(
            question_list_wrap,
            height=8,
            width=28,
            exportselection=False,
            activestyle="dotbox",
            foreground="#115e59",
            selectforeground="#ffffff",
            selectbackground="#0f766e",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        question_scroll = ttk.Scrollbar(
            question_list_wrap,
            orient="vertical",
            command=self.ai_chat_question_list.yview,
        )
        self.ai_chat_question_list.configure(yscrollcommand=question_scroll.set)
        self.ai_chat_question_list.pack(side="left", fill="both", expand=True)
        question_scroll.pack(side="right", fill="y")
        self.ai_chat_question_preview_var = tk.StringVar(value="点击左侧问题，可查看对应回答。")
        ttk.Label(
            question_panel,
            textvariable=self.ai_chat_question_preview_var,
            foreground="#1f6d42",
            wraplength=235,
            justify="left",
        ).pack(fill="x", pady=(5, 0))
        self.ai_chat_question_list.bind(
            "<<ListboxSelect>>", self._on_ai_chat_question_select, add="+"
        )
        self.ai_chat_question_list.bind(
            "<Motion>", self._on_ai_chat_question_hover, add="+"
        )
        self.ai_chat_answer_table = StructuredTextTable(answer_panel, height=10)
        self.ai_chat_answer_table.pack(fill="both", expand=True)
        self.ai_chat_transcript = tk.Text(
            answer_panel,
            height=9,
            wrap="word",
            font=("Microsoft YaHei UI", 10),
            relief="solid",
            borderwidth=1,
            background="#fbfcfd",
            padx=8,
            pady=6,
        )
        # Retain the former Text target only as a non-visual compatibility and
        # export buffer.  Users see the structured table above.
        self.ai_chat_transcript.tag_configure(
            "assistant", foreground="#1f4e79", font=("Microsoft YaHei UI", 10)
        )
        self.ai_chat_transcript.tag_configure(
            "user", foreground="#1f6d42", font=("Microsoft YaHei UI", 10, "bold")
        )
        self.ai_chat_transcript.tag_configure(
            "status", foreground="#7a5a00", font=("Microsoft YaHei UI", 9, "italic")
        )
        self.ai_chat_transcript.insert(
            "end",
            "AI顾问：请直接输入账号、装备、价格或培养问题。资料不足时我会明确说明。\n",
            "assistant",
        )
        self.ai_chat_transcript.configure(state="disabled")
        self.ai_chat_transcript.bind("<Control-c>", self._copy_ai_selected, add="+")
        self.ai_chat_transcript.bind("<Control-C>", self._copy_ai_selected, add="+")
        self.ai_chat_transcript.bind(
            "<Control-Shift-c>", self._copy_ai_complete_response_shortcut, add="+"
        )
        self.ai_chat_transcript.bind(
            "<Control-Shift-C>", self._copy_ai_complete_response_shortcut, add="+"
        )
        self.ai_chat_history: list[dict[str, str]] = []
        self._sync_ai_chat_display()

        self.ai_market_observation_frame = ttk.LabelFrame(
            chat_center, text="检测到市场价格样本（尚未写入）", padding=6
        )
        self.ai_market_observation_text = StructuredTextTable(
            self.ai_market_observation_frame, height=8
        )
        self.ai_market_observation_text.pack(fill="x")
        self.ai_market_observation_text.configure(state="disabled")
        market_actions = ttk.Frame(self.ai_market_observation_frame)
        market_actions.pack(fill="x", pady=(4, 0))
        ttk.Label(
            market_actions,
            text="只记录个人行情；不会自动购买，也不会修改账号事实。",
            foreground="#5b6570",
        ).pack(side="left")
        ttk.Button(
            market_actions, text="取消", command=self._cancel_chat_market_observation
        ).pack(side="right")
        ttk.Button(
            market_actions, text="修改", command=self._modify_chat_market_observation
        ).pack(side="right", padx=(0, 5))
        self.ai_market_confirm_button = ttk.Button(
            market_actions, text="记录并分析",
            command=self._confirm_chat_market_observation,
        )
        self.ai_market_confirm_button.pack(side="right", padx=(0, 5))

        self.ai_knowledge_capture_frame = ttk.LabelFrame(
            chat_center, text="知识采集预览（尚未保存）", padding=6
        )
        self.ai_knowledge_capture_text = StructuredTextTable(
            self.ai_knowledge_capture_frame, height=8
        )
        self.ai_knowledge_capture_text.pack(fill="x")
        self.ai_knowledge_capture_text.configure(state="disabled")
        knowledge_actions = ttk.Frame(self.ai_knowledge_capture_frame)
        knowledge_actions.pack(fill="x", pady=(4, 0))
        ttk.Label(
            knowledge_actions,
            text="重复只合并证据；冲突保留待审核；不会修改账号事实。",
            foreground="#5b6570",
        ).pack(side="left")
        ttk.Button(
            knowledge_actions, text="取消", command=self._cancel_chat_knowledge_capture
        ).pack(side="right")
        self.ai_knowledge_open_button = ttk.Button(
            knowledge_actions, text="仅临时阅读",
            command=lambda: self._cancel_chat_knowledge_capture(temporary=True),
        )
        self.ai_knowledge_open_button.pack(side="right", padx=(0, 5))
        self.ai_knowledge_modify_button = ttk.Button(
            knowledge_actions, text="修改", command=self._modify_chat_knowledge_capture
        )
        self.ai_knowledge_modify_button.pack(side="right", padx=(0, 5))
        self.ai_knowledge_confirm_button = ttk.Button(
            knowledge_actions, text="保存到知识库",
            command=self._confirm_chat_knowledge_capture,
        )
        self.ai_knowledge_confirm_button.pack(side="right", padx=(0, 5))

        self.ai_fact_update_frame = ttk.LabelFrame(
            chat_center, text="检测到账号资料变化（尚未写入）", padding=6
        )
        fact_selectors = ttk.Frame(self.ai_fact_update_frame)
        fact_selectors.pack(fill="x")
        ttk.Label(fact_selectors, text="账号").pack(side="left")
        self.ai_fact_account_var = tk.StringVar()
        self.ai_fact_account_combo = ttk.Combobox(
            fact_selectors, textvariable=self.ai_fact_account_var,
            state="readonly", width=28,
        )
        self.ai_fact_account_combo.pack(side="left", padx=(4, 10))
        self.ai_fact_account_combo.bind("<<ComboboxSelected>>", self._chat_fact_account_selected)
        ttk.Label(fact_selectors, text="宝宝目标（需要时）").pack(side="left")
        self.ai_fact_target_var = tk.StringVar()
        self.ai_fact_target_combo = ttk.Combobox(
            fact_selectors, textvariable=self.ai_fact_target_var,
            state="disabled", width=24,
        )
        self.ai_fact_target_combo.pack(side="left", padx=(4, 8))
        self.ai_fact_target_combo.bind("<<ComboboxSelected>>", self._chat_fact_target_selected)
        self.ai_fact_update_text = StructuredTextTable(
            self.ai_fact_update_frame, height=8
        )
        self.ai_fact_update_text.pack(fill="x", pady=(5, 4))
        self.ai_fact_update_text.configure(state="disabled")
        fact_actions = ttk.Frame(self.ai_fact_update_frame)
        fact_actions.pack(fill="x")
        self.ai_fact_patch_button = ttk.Button(
            fact_actions, text="这是补充", command=lambda: self._set_chat_fact_mode("PATCH"),
            state="disabled",
        )
        self.ai_fact_patch_button.pack(side="left")
        self.ai_fact_replace_button = ttk.Button(
            fact_actions, text="这是替换", command=lambda: self._set_chat_fact_mode("REPLACE"),
            state="disabled",
        )
        self.ai_fact_replace_button.pack(side="left", padx=(5, 0))
        self.ai_fact_cancel_button = ttk.Button(
            fact_actions, text="取消", command=self._cancel_chat_fact_update
        )
        self.ai_fact_cancel_button.pack(side="right")
        self.ai_fact_modify_button = ttk.Button(
            fact_actions, text="修改", command=self._modify_chat_fact_update
        )
        self.ai_fact_modify_button.pack(side="right", padx=(0, 5))
        self.ai_fact_confirm_button = ttk.Button(
            fact_actions, text="确认更新", command=self._confirm_chat_fact_update,
            state="disabled",
        )
        self.ai_fact_confirm_button.pack(side="right", padx=(0, 5))

        self.ai_knowledge_gap_frame = ttk.LabelFrame(
            chat_center, text="知识缺口搜索（等待确认）", padding=6
        )
        self.ai_knowledge_gap_text = StructuredTextTable(
            self.ai_knowledge_gap_frame, height=8
        )
        self.ai_knowledge_gap_text.pack(fill="x")
        self.ai_knowledge_gap_text.configure(state="disabled")
        gap_actions = ttk.Frame(self.ai_knowledge_gap_frame)
        gap_actions.pack(fill="x", pady=(4, 0))
        self.ai_knowledge_gap_buttons = []
        for label, scope in (
            ("搜索官方资料", "OFFICIAL"),
            ("搜索攻略经验", "GUIDE"),
            ("全部搜索", "ALL"),
        ):
            button = ttk.Button(
                gap_actions, text=label,
                command=lambda value=scope: self._start_knowledge_gap_search(value),
            )
            button.pack(side="left", padx=(0, 5))
            self.ai_knowledge_gap_buttons.append(button)
        self.ai_knowledge_gap_open_button = ttk.Button(
            gap_actions, text="打开首条并采集",
            command=self._open_knowledge_gap_result, state="disabled",
        )
        self.ai_knowledge_gap_open_button.pack(side="left")
        ttk.Button(
            gap_actions, text="取消", command=self._cancel_knowledge_gap_search
        ).pack(side="right")

        self.ai_behavior_profile_frame = ttk.LabelFrame(
            chat_center, text="检测到长期偏好候选（尚未保存）", padding=6
        )
        self.ai_behavior_profile_text = StructuredTextTable(
            self.ai_behavior_profile_frame, height=8
        )
        self.ai_behavior_profile_text.pack(fill="x")
        self.ai_behavior_profile_text.configure(state="disabled")
        behavior_actions = ttk.Frame(self.ai_behavior_profile_frame)
        behavior_actions.pack(fill="x", pady=(4, 0))
        ttk.Label(
            behavior_actions,
            text="候选在确认前不影响任何分析或提醒。",
            foreground="#5b6570",
        ).pack(side="left")
        self.ai_behavior_reject_button = ttk.Button(
            behavior_actions, text="拒绝保存", command=self._reject_behavior_profile
        )
        self.ai_behavior_reject_button.pack(side="right")
        self.ai_behavior_confirm_button = ttk.Button(
            behavior_actions, text="确认保存", command=self._confirm_behavior_profile
        )
        self.ai_behavior_confirm_button.pack(side="right", padx=(0, 5))

        input_row = ttk.Frame(chat_center)
        self.ai_chat_input_row = input_row
        input_row.pack(fill="x", pady=(3, 0))
        self.ai_chat_input = tk.Text(
            input_row, height=2, wrap="word", font=("Microsoft YaHei UI", 9)
        )
        self.ai_chat_input.pack(side="left", fill="x", expand=True)
        self.ai_hub_input = self.ai_chat_input
        self.ai_chat_send_button = ttk.Button(
            input_row,
            text="发送",
            command=self._send_ai_chat,
        )
        self.ai_chat_send_button.pack(side="right", padx=(8, 0), fill="y")
        self._bind_ai_chat_send_shortcuts()
        self.ai_chat_input.bind("<Control-v>", self._handle_ai_paste, add="+")
        self.ai_chat_input.bind("<Control-V>", self._handle_ai_paste, add="+")
        self.ai_chat_status_var = tk.StringVar(
            value="回答前会检查本地证据；不会自动修改账号或保存投资。"
        )
        chat_status_row = ttk.Frame(chat_center)
        chat_status_row.pack(fill="x", pady=(2, 0))
        ttk.Label(
            chat_status_row,
            textvariable=self.ai_chat_status_var,
            foreground="#5b6570",
        ).pack(side="left", fill="x", expand=True, anchor="w")
        self.ai_read_debug_button = ttk.Button(
            chat_status_row,
            text="本次分析使用数据",
            command=self._show_ai_analysis_debug,
            state="disabled",
        )
        self.ai_read_debug_button.pack(side="right", padx=(8, 0))
        feedback_row = ttk.Frame(chat_center)
        feedback_row.pack(fill="x", pady=(3, 0))
        ttk.Label(
            feedback_row,
            text="这条建议的处理态度（只记忆偏好，不修改账号）：",
            foreground="#5b6570",
        ).pack(side="left")
        self.ai_feedback_reason_var = tk.StringVar()
        ttk.Entry(
            feedback_row, textvariable=self.ai_feedback_reason_var, width=34
        ).pack(side="right", padx=(6, 0))
        for label, choice in (("已执行", "EXECUTED"), ("暂缓", "DEFERRED"), ("拒绝", "REJECTED")):
            ttk.Button(
                feedback_row,
                text=label,
                command=lambda value=choice: self._record_ai_decision_feedback(value),
            ).pack(side="right", padx=(6, 0))
        quality_row = ttk.Frame(chat_center)
        quality_row.pack(fill="x", pady=(3, 0))
        ttk.Label(
            quality_row,
            text="回答质量（纠正内容只进入待确认个人经验，不修改账号事实）：",
            foreground="#5b6570",
        ).pack(side="left", fill="x", expand=True)
        for label, feedback_type in (
            ("正确", "CORRECT"),
            ("不准确", "INACCURATE"),
            ("重新分析", "REANALYZE"),
        ):
            ttk.Button(
                quality_row, text=label,
                command=lambda value=feedback_type: self._record_v6_answer_feedback(value),
            ).pack(side="right", padx=(6, 0))

        conclusion = ttk.LabelFrame(self.home_content, text="今日结论", padding=6)
        self.home_conclusion_frame = conclusion
        conclusion.pack(fill="x", pady=(5, 4))
        conclusion.columnconfigure(0, weight=1)
        self.home_conclusion_var = tk.StringVar(value="正在检查当前账号状态……")
        ttk.Label(
            conclusion,
            textvariable=self.home_conclusion_var,
            font=("Microsoft YaHei UI", 12, "bold"),
            foreground="#1f4e79",
            wraplength=850,
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            conclusion, text="查看依据", command=self._show_home_evidence
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))
        self.home_status_var = tk.StringVar(value="尚未选择五开")
        self.home_value_var = tk.StringVar(value="未填写")
        self.home_update_var = tk.StringVar(value="暂无数据")
        self.home_meta_var = tk.StringVar(value="正在读取五开状态……")
        ttk.Label(
            conclusion,
            textvariable=self.home_meta_var,
            foreground="#5b6570",
            wraplength=960,
            justify="left",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        decision_cards = ttk.Frame(self.home_content)
        self.home_decision_cards_frame = decision_cards
        decision_cards.pack(fill="x", pady=(0, 4))
        self.home_stage_var = tk.StringVar(value="资料检查阶段")
        self.home_shortfall_var = tk.StringVar(value="等待检查")
        self.home_ai_var = tk.StringVar(value="尚无正式AI建议")
        self.home_avoid_var = tk.StringVar(value="资料不完整前不做确定判断")
        for index, (label, variable, color) in enumerate(
            (
                ("当前五开阶段", self.home_stage_var, "#1f4e79"),
                ("最大短板", self.home_shortfall_var, "#9a6700"),
                ("当前建议", self.home_ai_var, "#1f6d42"),
                ("不建议事项", self.home_avoid_var, "#9b1c1c"),
            )
        ):
            card = ttk.LabelFrame(decision_cards, text=label, padding=5)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 6 if index < 3 else 0))
            ttk.Label(
                card,
                textvariable=variable,
                font=("Microsoft YaHei UI", 9, "bold"),
                foreground=color,
                wraplength=205,
                justify="left",
            ).pack(fill="both", expand=True)
            decision_cards.columnconfigure(index, weight=1, uniform="decision_card")

        advisor_strip = ttk.Frame(self.home_content)
        self.home_v12_advisor_strip = advisor_strip
        advisor_strip.pack(fill="x", pady=(0, 5))
        # The advisor text is intentionally narrow; diagnostics and the AI
        # analysis need more width to remain readable at 1080px windows.
        advisor_strip.columnconfigure(0, weight=2)
        advisor_strip.columnconfigure(1, weight=4)
        advisor_strip.columnconfigure(2, weight=4)

        team_advisor = ttk.LabelFrame(advisor_strip, text="五开投资顾问", padding=7)
        team_advisor.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.home_team_advisor_var = tk.StringVar(value="正在读取五开当前事实……")
        self.home_team_advisor_tree = self._create_structured_text_table(
            team_advisor,
            self.home_team_advisor_var,
            height=8,
            item_heading="判断项目",
            content_heading="当前结论",
            item_width=78,
            content_width=150,
            content_chars=12,
        )

        diagnosis = ttk.LabelFrame(advisor_strip, text="数据完整度诊断", padding=7)
        diagnosis.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        self.home_data_diagnosis_var = tk.StringVar(value="正在检查已知与缺失字段……")
        diagnosis_table = ttk.Frame(diagnosis)
        diagnosis_table.pack(fill="both", expand=True)
        self.home_diagnosis_tree = ttk.Treeview(
            diagnosis_table,
            columns=("account", "readable", "missing"),
            show="headings",
            height=8,
            selectmode="browse",
        )
        for column, heading_text, width, anchor in (
            ("account", "账号", 135, "w"),
            ("readable", "可读取", 68, "center"),
            ("missing", "缺失资料", 235, "w"),
        ):
            self.home_diagnosis_tree.heading(column, text=heading_text)
            self.home_diagnosis_tree.column(
                column, width=width, minwidth=55, anchor=anchor, stretch=column == "missing"
            )
        diagnosis_scroll = ttk.Scrollbar(
            diagnosis_table, orient="vertical", command=self.home_diagnosis_tree.yview
        )
        diagnosis_controls = self._install_table_controls(
            diagnosis_table,
            self.home_diagnosis_tree,
            layout_key="home_data_diagnosis",
            weights=(0.24, 0.16, 0.60),
            minimums=(115, 75, 180),
        )
        self.home_diagnosis_tree.configure(yscrollcommand=diagnosis_scroll.set)
        diagnosis_controls.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.home_diagnosis_tree.grid(row=1, column=0, sticky="nsew")
        diagnosis_scroll.grid(row=1, column=1, sticky="ns")
        diagnosis_table.columnconfigure(0, weight=1)
        diagnosis_table.rowconfigure(1, weight=1)

        scheme = ttk.LabelFrame(advisor_strip, text="AI提升分析", padding=7)
        scheme.grid(row=0, column=2, sticky="nsew")
        self.home_improvement_scheme_var = tk.StringVar(value="尚未生成AI提升分析。")
        self.home_improvement_scheme_tree = self._create_structured_text_table(
            scheme,
            self.home_improvement_scheme_var,
            height=8,
            item_heading="提升项目",
            content_heading="当前建议",
            item_width=95,
            content_width=245,
            content_chars=20,
        )
        self.home_decision_basis_var = tk.StringVar(value="AI决策依据：等待综合已审核攻略。")
        self.home_decision_basis_tree = self._create_structured_text_table(
            scheme,
            self.home_decision_basis_var,
            height=8,
            item_heading="依据项目",
            content_heading="来源说明",
            item_width=95,
            content_width=245,
            content_chars=20,
        )
        scheme_actions = ttk.Frame(scheme)
        scheme_actions.pack(fill="x", pady=(5, 0))
        ttk.Button(
            scheme_actions, text="AI全面分析", command=self._run_home_ai_upgrade_analysis
        ).pack(side="left")
        ttk.Button(
            scheme_actions, text="查看详细分析", command=self._show_home_ai_upgrade_analysis
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            scheme_actions, text="继续问AI", command=self._continue_home_ai_upgrade_chat
        ).pack(side="left", padx=(6, 0))

        work = ttk.Frame(self.home_content)
        self.home_priority_frame = work
        work.pack(fill="x", expand=False)
        work.columnconfigure(0, weight=5)
        work.columnconfigure(1, weight=2)
        work.rowconfigure(0, weight=0)

        advice_frame = ttk.LabelFrame(work, text="六账号状态与提升建议", padding=8)
        self.home_advice_frame = advice_frame
        advice_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        advice_table = ttk.Frame(advice_frame)
        advice_table.pack(fill="both", expand=True)
        advice_columns = (
            "account", "position", "data_state", "shortfall", "equipment_pet", "next_step"
        )
        self.home_account_advice_tree = ttk.Treeview(
            advice_table,
            columns=advice_columns,
            show="headings",
            height=8,
            selectmode="browse",
        )
        for column, heading_text, width in (
            ("account", "账号", 128),
            ("position", "定位", 78),
            ("data_state", "资料状态", 138),
            ("shortfall", "主要短板", 160),
            ("equipment_pet", "装备/宝宝", 205),
            ("next_step", "下一步", 185),
        ):
            self.home_account_advice_tree.heading(column, text=heading_text)
            self.home_account_advice_tree.column(
                column,
                width=width,
                minwidth=68,
                anchor="w",
                stretch=column in {"shortfall", "equipment_pet", "next_step"},
            )
        advice_y_scroll = ttk.Scrollbar(
            advice_table, orient="vertical", command=self.home_account_advice_tree.yview
        )
        advice_controls = self._install_table_controls(
            advice_table,
            self.home_account_advice_tree,
            layout_key="home_six_accounts",
            weights=(0.16, 0.10, 0.17, 0.19, 0.22, 0.20),
            minimums=(105, 70, 105, 120, 135, 125),
        )
        self.home_account_advice_tree.configure(yscrollcommand=advice_y_scroll.set)
        advice_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.home_account_advice_tree.grid(row=1, column=0, sticky="nsew")
        advice_y_scroll.grid(row=1, column=1, sticky="ns")
        advice_table.columnconfigure(0, weight=1)
        advice_table.rowconfigure(1, weight=1)
        self.home_account_advice_tree.bind(
            "<Double-1>", self._open_selected_home_advice_account, add="+"
        )
        self.home_advice_account_ids: dict[str, int] = {}
        # Retain non-visual row text for compatibility with exports/tests; the
        # visible presentation is the Treeview above, not six text cards.
        self.home_advice_card_vars = {
            slot_no: tk.StringVar(value="正在读取账号状态……")
            for slot_no in (1, 2, 3, 4, 5, 6)
        }
        self.home_advice_card_frames = {
            slot_no: advice_frame for slot_no in (1, 2, 3, 4, 5, 6)
        }
        self.home_advice_card_labels = {
            slot_no: self.home_account_advice_tree for slot_no in (1, 2, 3, 4, 5, 6)
        }

        account_frame = ttk.LabelFrame(work, text="六账号快速入口", padding=8)
        account_frame.grid(row=0, column=1, sticky="nsew")
        self.home_account_cards_frame = ttk.Frame(account_frame)
        self.home_account_cards_frame.pack(fill="both", expand=True)
        self.home_account_buttons: dict[int, ttk.Button] = {}

        # 聊天由“AI助手”入口打开成独立窗口；主页面只保留账号状态与建议。

        # 市场机会保留在六账号卡片下方，避免另占整页一行而挤压核心任务区。
        bottom = ttk.Frame(account_frame)
        bottom.pack(fill="x", pady=(4, 0))
        bottom.columnconfigure(0, weight=1)

        market = ttk.LabelFrame(bottom, text="市场机会", padding=8)
        market.grid(row=0, column=0, sticky="nsew")
        self.home_market_var = tk.StringVar(value="正在读取最近价格观察……")
        self.home_market_tree = self._create_structured_text_table(
            market,
            self.home_market_var,
            height=8,
            item_heading="市场项目",
            content_heading="当前观察",
            item_width=70,
            content_width=120,
            content_chars=10,
        )
        ttk.Button(
            market,
            text="购买分析",
            command=lambda: self._navigate_to_page(self.market_ui.analysis_tab),
        ).pack(fill="x", pady=(5, 0))

        inspection = ttk.LabelFrame(bottom, text="AI成长路线规划", padding=8)
        inspection.grid(row=1, column=0, sticky="nsew", pady=(5, 0))
        self.home_inspection_var = tk.StringVar(value="正在按当前事实计算1个月、3个月和长期成长路线……")
        self.home_inspection_tree = self._create_structured_text_table(
            inspection,
            self.home_inspection_var,
            height=8,
            item_heading="路线阶段",
            content_heading="目标与缺口",
            item_width=78,
            content_width=205,
            content_chars=16,
        )
        route_actions = ttk.Frame(inspection)
        route_actions.pack(fill="x", pady=(6, 0))
        ttk.Button(
            route_actions, text="查看详细路线", command=self._show_home_growth_route
        ).pack(side="left")
        ttk.Button(
            route_actions, text="AI重新分析", command=self._rerun_home_growth_route
        ).pack(side="left", padx=(6, 0))

        # 保留变化与资料状态数据，但不再生成或展示任务提醒。
        self.home_recent_var = tk.StringVar(value="尚无变化记录")
        self.home_pending_var = tk.StringVar(value="正在检查……")
        self.home_growth_payload: dict[str, Any] = {}
        self.home_evidence_payload: dict[str, Any] = {}

        # Use the same class -> page event chain as the other long pages.
        # Recursive per-widget bindings used to run before Treeview's class
        # binding and made nested scrolling inconsistent.
        self.bind_all("<MouseWheel>", self._on_home_mousewheel, add="+")

    def _on_home_mousewheel(self, event: tk.Event[Any]) -> str | None:
        if not hasattr(self, "home_tab") or not self.home_tab.winfo_ismapped():
            return None
        widget = getattr(event, "widget", None)
        if widget is getattr(self, "ai_chat_transcript", None):
            return None
        try:
            if widget is not None and widget.winfo_toplevel() is not self:
                return None
        except tk.TclError:
            return None
        delta = int(getattr(event, "delta", 0) or 0)
        if not delta or not self._vertical_widget_can_scroll(self.home_canvas, delta):
            return None
        self.home_canvas.yview_scroll(-3 if delta > 0 else 3, "units")
        return "break"

    def _refresh_home_v12_panels(
        self, group_id: int, latest_ai: dict[str, Any] | None = None
    ) -> None:
        diagnostic = self.improvement_scheme_service.diagnose_group(int(group_id))
        diagnosis_lines: list[str] = []
        for item_id in self.home_diagnosis_tree.get_children():
            self.home_diagnosis_tree.delete(item_id)
        for item in diagnostic["accounts"]:
            missing = (
                item["person_missing_labels"]
                + item["equipment_missing_labels"]
                + item["pet_missing_labels"]
                + item["cultivation_missing_labels"]
            )
            account_label = f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}"
            readable = f"{item.get('ai_readable_percent') or 0:g}%"
            missing_text = "、".join(missing) if missing else "无关键缺项"
            self.home_diagnosis_tree.insert(
                "", "end", values=(account_label, readable, missing_text)
            )
            diagnosis_lines.append(f"{account_label}：可读取{readable}｜缺{missing_text}")
        self.home_data_diagnosis_var.set(
            "\n".join(diagnosis_lines[:6]) or "尚无账号可诊断"
        )
        if not diagnosis_lines:
            self.home_diagnosis_tree.insert("", "end", values=("尚无账号", "0%", "等待导入"))

        expected = diagnostic["expected_benefit"]
        if latest_ai:
            output = latest_ai.get("final_output") or {}
            plans = output.get("plans") or []
            plan_a = next((item for item in plans if item.get("plan_code") == "A"), None)
            if plan_a:
                steps = plan_a.get("steps") or []
                expected = str(
                    (steps[0].get("expected_improvement") if steps else None)
                    or diagnostic["expected_benefit"]
                )
        self.home_team_advisor_var.set(
            f"当前阶段：{diagnostic['stage']}\n"
            f"最大短板：{diagnostic['largest_gap']}\n"
            f"提升优先级：{diagnostic['priority']}\n"
            f"预计收益：{expected}"
        )
        self._refresh_home_improvement_scheme(int(group_id))

    def _refresh_home_improvement_scheme(self, group_id: int | None = None) -> None:
        if not hasattr(self, "home_improvement_scheme_var"):
            return
        selected_group = group_id if group_id is not None else self.current_group_id
        if selected_group is None:
            self.home_improvement_scheme_var.set("尚未选择五开，无法生成AI提升分析。")
            self.home_decision_basis_var.set("AI决策依据：尚未选择五开。")
            return
        analysis = self.analysis_repository.latest_ai_upgrade_analysis(int(selected_group))
        if not analysis:
            self.home_improvement_scheme_var.set(
                "尚未生成AI提升分析。\n"
                "点击“AI全面分析”后，将基于参战账号、攻略、市场与现金流形成长期培养方向。"
            )
            self.home_decision_basis_var.set("AI决策依据：生成分析后显示综合攻略数量与来源编号。")
            return
        current_snapshot_ids = sorted(
            int(snapshot["snapshot_id"])
            for account in self.repository.list_accounts(int(selected_group))
            if (snapshot := self.repository.get_latest_snapshot(int(account["account_id"])))
            and snapshot.get("snapshot_id")
        )
        saved_snapshot_ids = sorted(
            int(value) for value in (analysis.get("snapshot_ids") or []) if value not in (None, "")
        )
        if saved_snapshot_ids and current_snapshot_ids != saved_snapshot_ids:
            self.home_improvement_scheme_var.set(
                "账号事实已经变化，旧分析已失效。\n正在等待重新生成最新AI提升分析……"
            )
            self.home_decision_basis_var.set("AI决策依据：账号事实已变化，旧依据不再沿用。")
            return
        priorities = list(analysis.get("priorities") or [])[:3]
        self.home_improvement_scheme_var.set(
            f"最近分析：{str(analysis.get('created_at') or '')[:19]}\n"
            f"当前阶段：{analysis.get('stage') or '等待核对'}\n"
            "前三优先提升：\n"
            + "\n".join(
                f"{index}. {str(item)[:90]}" for index, item in enumerate(priorities, 1)
            )
            + ("" if priorities else "当前资料不足以形成确定排序；请查看详细分析。")
        )
        debug = dict(analysis.get("analysis_debug") or {})
        document_ids = list(dict.fromkeys(
            str(value) for value in (debug.get("document_ids") or []) if value
        ))
        self.home_decision_basis_var.set(
            f"AI决策依据：综合{len(document_ids)}篇已审核攻略与"
            f"{len(saved_snapshot_ids or current_snapshot_ids)}个最新快照。"
            + ("\n查看依据：" + "、".join(document_ids[:5]) if document_ids else "\n当前未找到可确认的同等级攻略依据。")
        )

    def _show_home_growth_route(self) -> None:
        payload = dict(self._home_growth_route_payload or {})
        if not payload:
            messagebox.showinfo(
                "AI成长路线规划",
                "当前还没有成长路线，请先确认账号资料后点击“AI重新分析”。",
                parent=self,
            )
            return
        window = tk.Toplevel(self)
        window.title("AI成长路线规划")
        window.geometry("940x720")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        text_widget = StructuredTextTable(frame, height=20)
        text_widget.pack(fill="both", expand=True)
        lines = [
            "# AI成长路线规划", "", format_home_growth_route(payload), "",
            f"目标来源：{payload.get('goal_source') or '待确认'}",
            f"长期方向：{payload.get('long_term') or '待确认'}", "",
            "## 分账号路线",
        ]
        for route in payload.get("account_routes") or []:
            lines.extend(("", format_account_growth_route(route)))
            history = route.get("history") or []
            if history:
                lines.append("历史成长：")
                for row in history[-5:]:
                    lines.append(
                        f"- {row.get('date') or '日期未记录'}｜等级{row.get('level') or '未记录'}｜"
                        f"攻修{row.get('attack_cultivation') if row.get('attack_cultivation') is not None else '未记录'}｜"
                        f"武器伤害{row.get('weapon_damage') if row.get('weapon_damage') is not None else '未记录'}"
                    )
        if payload.get("source_documents"):
            lines.extend(("", "## 已审核依据"))
            lines.extend(
                f"- document_id:{row.get('document_id')}｜{row.get('title') or '未命名'}"
                for row in payload["source_documents"]
            )
        else:
            lines.extend(("", "## 已审核依据", "- 未找到可确认的目标规则；不自动设置跨级、装备、宝宝或修炼数字目标。"))
        text_widget.set_text("\n".join(lines))

    def _rerun_home_growth_route(self) -> None:
        if self.current_group_id is None:
            self.home_inspection_var.set("请先选择五开组合。")
            return
        self._invalidate_analysis_caches(int(self.current_group_id))
        self.home_inspection_var.set("正在重新读取当前事实与已审核攻略，计算动态成长路线……")
        self._refresh_home(force=True)

    @staticmethod
    def _extract_upgrade_priorities(report: str) -> list[str]:
        priorities: list[str] = []
        active = False
        for raw_line in str(report or "").splitlines():
            line = raw_line.strip()
            if line.startswith("##"):
                active = "优先" in line or "最大短板" in line
                continue
            if not active:
                continue
            match = re.match(r"(?:[-*•]|\d+[.、])\s*(.+)", line)
            if match and match.group(1).strip():
                priorities.append(match.group(1).strip())
            if len(priorities) >= 3:
                break
        return priorities

    def _run_home_ai_upgrade_analysis(self) -> None:
        if self.current_group_id is None or self._ai_chat_busy:
            self.home_improvement_scheme_var.set("请先选择五开组合。")
            return
        group_id = int(self.current_group_id)
        question = (
            "请生成完整的五开整体提升方案。先判断当前109阶段和前三大短板；"
            "逐号分析1、2、3、4、6号的装备、宝宝、修炼方向；"
            "5号只分析摆摊、库存和变现，禁止给战斗培养建议；"
            "最后比较游戏币用于修炼、装备、宝宝的机会成本和现金流风险。"
            "这不是任务清单，不生成每日待办。"
        )
        self._ai_chat_busy = True
        self.home_improvement_scheme_var.set("正在读取当前事实、109攻略、价格和现金流……")

        def worker() -> dict[str, Any]:
            current_snapshot_ids = sorted(
                int(snapshot["snapshot_id"])
                for account in self.repository.list_accounts(group_id)
                if (snapshot := self.repository.get_latest_snapshot(int(account["account_id"])))
                and snapshot.get("snapshot_id")
            )
            result = self.advisor_chat_service.ask(
                group_id, question,
                conversation_id=self._ai_conversation_id,
            )
            response = str(result.get("response") or "").strip()
            debug = dict(result.get("analysis_debug") or {})
            snapshot_ids = list(debug.get("snapshot_ids") or current_snapshot_ids)
            signature = "|".join(map(str, snapshot_ids))
            priorities = self._extract_upgrade_priorities(response)
            stage_match = re.search(
                r"(?:^|\n)(?:当前阶段|阶段)[：:]\s*([^\n]+)", response
            )
            stage = stage_match.group(1).strip() if stage_match else "109阶段待核对"
            analysis_id = self.analysis_repository.save_ai_upgrade_analysis(
                {
                    "group_id": group_id, "source_signature": signature,
                    "snapshot_ids": snapshot_ids, "stage": stage,
                    "priorities": priorities, "report_text": response,
                    "analysis_debug": debug,
                }
            )
            result["ai_upgrade_analysis_id"] = analysis_id
            return result

        def completed(result: dict[str, Any]) -> None:
            self._ai_chat_busy = False
            self._refresh_home_improvement_scheme(group_id)
            self.home_ai_var.set(
                f"AI全面提升分析已完成（#{result.get('ai_upgrade_analysis_id')}），可查看详细分析。"
            )

        def failed(exc: Exception) -> None:
            self._ai_chat_busy = False
            self.home_improvement_scheme_var.set(f"AI提升分析未完成：{exc}")

        self._submit_background(worker, completed, failed)

    def _show_home_ai_upgrade_analysis(self) -> None:
        if self.current_group_id is None:
            return
        analysis = self.analysis_repository.latest_ai_upgrade_analysis(int(self.current_group_id))
        if not analysis:
            messagebox.showinfo("AI提升分析", "当前还没有分析结果，请先点击AI全面分析。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("五开整体提升方案")
        window.geometry("980x720")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        text_widget = StructuredTextTable(frame, height=20)
        text_widget.pack(fill="both", expand=True)
        text_widget.set_text(str(analysis.get("report_text") or ""))

    def _continue_home_ai_upgrade_chat(self) -> None:
        self._open_ai_chat_window()
        self.ai_chat_input.delete("1.0", "end")
        self.ai_chat_input.insert("1.0", "请继续解释首页最新的五开提升分析，我想进一步比较投入顺序。")
        self.ai_chat_input.focus_set()

    def _open_improvement_scheme_editor(self) -> None:
        if self.current_group_id is None:
            messagebox.showinfo("提升方案", "请先选择五开组合。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("新建提升方案")
        window.geometry("640x610")
        window.transient(self)
        container = ttk.Frame(window, padding=12)
        container.pack(fill="both", expand=True)
        variables = {
            key: tk.StringVar() for key in (
                "account", "name", "target", "type", "budget", "benefit",
                "reason", "item_name", "item_spec", "required", "unit",
            )
        }
        variables["type"].set("符石")
        variables["required"].set("1")
        variables["unit"].set("个")
        account_map = {"五开整体": None}
        for account in self.repository.list_accounts(int(self.current_group_id)):
            label = f"{account['slot_no']}号 {account['character_name']}"
            account_map[label] = int(account["account_id"])
        variables["account"].set(next(iter(account_map)))
        type_map = {
            "装备": "EQUIPMENT", "宝宝": "PET", "修炼": "CULTIVATION",
            "符石": "RUNE", "资源": "RESOURCE", "其他": "OTHER",
        }
        fields = (
            ("关联账号", "account"), ("方案名称", "name"), ("目标", "target"),
            ("方案类型", "type"), ("预算（万游戏币）", "budget"),
            ("预计改善", "benefit"), ("顾问理由", "reason"),
            ("采购物品", "item_name"), ("目标规格", "item_spec"),
            ("需要数量", "required"), ("单位", "unit"),
        )
        for row, (label, key) in enumerate(fields):
            ttk.Label(container, text=label).grid(
                row=row, column=0, sticky="ne", padx=(0, 8), pady=5
            )
            if key == "account":
                widget = ttk.Combobox(
                    container, textvariable=variables[key],
                    values=tuple(account_map), state="readonly",
                )
            elif key == "type":
                widget = ttk.Combobox(
                    container, textvariable=variables[key],
                    values=tuple(type_map), state="readonly",
                )
            else:
                widget = ttk.Entry(container, textvariable=variables[key])
            widget.grid(row=row, column=1, sticky="ew", pady=5)
        ttk.Label(
            container,
            text="说明：这是顾问提升方案，不是每日任务；不会修改账号事实。",
            foreground="#5b6570",
        ).grid(row=len(fields), column=0, columnspan=2, sticky="w", pady=(8, 4))

        def save() -> None:
            budget_text = variables["budget"].get().strip()
            budget = None if not budget_text else self._optional_float(
                budget_text, "方案预算"
            )
            required = self._optional_float(
                variables["required"].get().strip(), "需要数量"
            )
            account_id = account_map.get(variables["account"].get())
            procurement = []
            item_name = variables["item_name"].get().strip()
            if item_name:
                procurement.append(
                    {
                        "account_id": account_id,
                        "item_type": (
                            "RUNE" if type_map[variables["type"].get()] == "RUNE"
                            else "OTHER"
                        ),
                        "item_name": item_name,
                        "target_spec": variables["item_spec"].get().strip(),
                        "required_quantity": required or 1,
                        "quantity_unit": variables["unit"].get().strip() or "个",
                        "source": "用户创建提升方案",
                    }
                )
            created = self.improvement_scheme_service.create(
                {
                    "group_id": int(self.current_group_id),
                    "account_id": account_id,
                    "scheme_name": variables["name"].get().strip(),
                    "target_text": variables["target"].get().strip(),
                    "scheme_type": type_map[variables["type"].get()],
                    "budget_game_coin_wan": budget,
                    "expected_benefit": variables["benefit"].get().strip(),
                    "advisor_reason": variables["reason"].get().strip(),
                    "source_type": "USER",
                    "status": "ACTIVE",
                },
                procurement,
            )
            self._refresh_home_improvement_scheme(int(self.current_group_id))
            window.destroy()
            messagebox.showinfo(
                "提升方案",
                f"已建立方案：{created.get('scheme_name')}。不会产生每日任务提醒。",
                parent=self,
            )

        ttk.Button(
            container, text="保存提升方案", command=lambda: self._run_action(save)
        ).grid(row=len(fields) + 1, column=1, sticky="e", pady=(10, 0))
        container.columnconfigure(1, weight=1)

    def _open_improvement_scheme_manager(self) -> None:
        if self.current_group_id is None:
            messagebox.showinfo("提升方案", "请先选择五开组合。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("提升方案管理")
        window.geometry("900x620")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            frame,
            columns=("name", "status", "progress", "budget", "updated"),
            show="headings",
            height=10,
        )
        for column, title, width in (
            ("name", "方案", 230), ("status", "状态", 90),
            ("progress", "进度", 90), ("budget", "预算(万)", 100),
            ("updated", "更新时间", 190),
        ):
            tree.heading(column, text=title)
            tree.column(column, width=width, anchor="w")
        tree.pack(fill="x")
        detail = tk.Text(frame, height=16, wrap="word", font=("Microsoft YaHei UI", 10))
        detail.pack(fill="both", expand=True, pady=(8, 0))
        schemes: dict[str, dict[str, Any]] = {}
        for scheme in self.analysis_repository.list_improvement_schemes(
            int(self.current_group_id), limit=500
        ):
            progress = scheme_progress(scheme)
            item_id = str(scheme["improvement_scheme_id"])
            schemes[item_id] = scheme
            tree.insert(
                "", "end", iid=item_id,
                values=(
                    scheme["scheme_name"], scheme["status"], f"{progress['percent']}%",
                    scheme.get("budget_game_coin_wan") if scheme.get("budget_game_coin_wan") is not None else "待询价",
                    scheme.get("updated_at") or "",
                ),
            )

        def selected_scheme() -> dict[str, Any] | None:
            selected = tree.selection()
            return schemes.get(selected[0]) if selected else None

        def show_detail(_event=None) -> None:
            scheme = selected_scheme()
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            if scheme:
                lines = [
                    f"方案：{scheme['scheme_name']}", f"目标：{scheme['target_text']}",
                    f"预计改善：{scheme.get('expected_benefit') or '未量化'}",
                    f"顾问理由：{scheme.get('advisor_reason') or '未填写'}", "", "采购清单：",
                ]
                for item in scheme.get("procurement_items") or []:
                    lines.append(
                        f"• {item['item_name']}｜{item.get('target_spec') or '规格未填'}｜"
                        f"{float(item['purchased_quantity']):g}/{float(item['required_quantity']):g}"
                        f"{item.get('quantity_unit') or '个'}｜{item['status']}"
                    )
                detail.insert("1.0", "\n".join(lines))
            detail.configure(state="disabled")

        def change_status(status: str) -> None:
            scheme = selected_scheme()
            if not scheme:
                raise ValidationError("请先选择一个提升方案")
            self.analysis_repository.update_improvement_scheme_status(
                int(scheme["improvement_scheme_id"]), status,
                note="提升方案管理页面人工调整",
            )
            window.destroy()
            self._refresh_home_improvement_scheme(int(self.current_group_id))

        tree.bind("<<TreeviewSelect>>", show_detail)
        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(8, 0))
        for label, status in (
            ("设为进行中", "ACTIVE"), ("暂停", "PAUSED"),
            ("标记完成", "COMPLETED"), ("取消", "CANCELLED"),
        ):
            ttk.Button(
                actions, text=label,
                command=lambda value=status: self._run_action(lambda: change_status(value)),
            ).pack(side="left", padx=(0, 6))

    def _save_home_strategic_goal(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("请先选择五开组合")
        label = self.home_strategy_var.get().strip()
        code = STRATEGIC_GOAL_CODES.get(label)
        if code is None:
            raise ValidationError("战略目标不合法")
        self.repository.update_group_strategy(int(self.current_group_id), code)
        self._invalidate_analysis_caches(int(self.current_group_id))
        self._refresh_home(force=True)
        messagebox.showinfo(
            "战略目标",
            f"已设置为“{label}”。后续AI分析与长期建议将按该目标排序。",
            parent=self,
        )

    def _home_import_status(self) -> tuple[int, int, int]:
        if not self.batch_import_database_path.exists():
            return 0, 0, 0
        try:
            with closing(sqlite3.connect(self.batch_import_database_path)) as connection:
                pending_batches = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM import_batches WHERE status = 'PREVIEW_READY'"
                    ).fetchone()[0]
                )
                pending_segments = int(
                    connection.execute(
                        """
                        SELECT COUNT(*) FROM import_segments s
                        JOIN import_files f ON f.import_file_id = s.import_file_id
                        JOIN import_batches b ON b.batch_id = f.batch_id
                        WHERE b.status = 'PREVIEW_READY' AND s.decision = 'PENDING'
                        """
                    ).fetchone()[0]
                )
                conflicts = int(
                    connection.execute(
                        """
                        SELECT COUNT(*) FROM import_conflicts c
                        JOIN import_batches b ON b.batch_id = c.batch_id
                        WHERE b.status = 'PREVIEW_READY'
                          AND c.resolution_status = 'UNRESOLVED'
                        """
                    ).fetchone()[0]
                )
            return pending_batches, pending_segments, conflicts
        except sqlite3.Error:
            return 0, 0, 0

    @staticmethod
    def _home_task_text(tasks: list[dict[str, str]]) -> str:
        blocks = []
        for index, task in enumerate(tasks[:5], start=1):
            blocks.append(
                f"{index}. {task['task']}\n"
                f"   原因：{task['reason']}\n"
                f"   成本：{task['cost']}\n"
                f"   来源：{task['source']}"
            )
        return "\n\n".join(blocks) if blocks else "今天没有必须处理的资料事项。可按当前计划正常游戏。"

    def _show_growth_tasks(self, tasks: list[dict[str, Any]]) -> None:
        self.home_tasks_text.configure(state="normal")
        self.home_tasks_text.delete("1.0", "end")
        colors = {
            "RED": ("红色·影响效率", "#9b1c1c"),
            "YELLOW": ("黄色·建议优化", "#9a6700"),
            "GREEN": ("绿色·暂不处理", "#1f6d42"),
        }
        for tag, (_label, color) in colors.items():
            self.home_tasks_text.tag_configure(tag, foreground=color, font=("Microsoft YaHei UI", 9, "bold"))
        for index, task in enumerate(tasks[:5], start=1):
            priority = task.get("priority") or "YELLOW"
            label = colors[priority][0]
            score_text = (
                f"｜优先评分{float(task['priority_score']):.1f}"
                if task.get("priority_score") is not None else ""
            )
            self.home_tasks_text.insert(
                "end", f"{index}. {label}{score_text}｜{task['task']}\n", priority
            )
            target_text = "；".join(
                dict.fromkeys(
                    value
                    for value in (str(task.get("missing") or "").strip(), str(task.get("target") or "").strip())
                    if value
                )
            ) or "待确认"
            self.home_tasks_text.insert(
                "end",
                f"   当前：{task['current_status']}　｜　目标：{target_text}\n",
            )
            self.home_tasks_text.insert(
                "end",
                f"   预计成本：{task['cost']}　｜　原因：{task['impact']}\n",
            )
        if not tasks:
            self.home_tasks_text.insert("end", "当前没有需要执行的养成任务。")
        self.home_tasks_text.configure(state="disabled")

    @staticmethod
    def _growth_task_lines(tasks: list[dict[str, Any]], *, include_history: bool = False) -> str:
        if not tasks:
            return "暂无记录。"
        lines: list[str] = []
        for task in tasks:
            account = f"账号ID {task['account_id']}｜" if task.get("account_id") else "五开整体｜"
            lines.extend(
                (
                    f"#{task['growth_task_id']} {account}{task['task_name']}",
                    f"状态：{STATUS_LABELS.get(task['status'], task['status'])}｜"
                    f"优先级：{PRIORITY_LABELS.get(task['priority'], task['priority'])}｜"
                    f"评分：{float(task.get('priority_score') or 0):.1f}",
                    f"当前：{task.get('current_state') or '待确认'}",
                    f"目标：{task.get('target_text') or '待确认'}",
                    f"成本：{task.get('actual_cost_text') or task.get('estimated_cost_text') or '待核算'}",
                    f"原因：{task.get('reason') or '未填写'}",
                )
            )
            if include_history:
                lines.append(
                    f"创建：{task.get('created_at') or '未知'}｜完成：{task.get('completed_at') or '未完成'}"
                )
            lines.append("")
        return "\n".join(lines).rstrip()

    def _refresh_growth_task_views(self) -> list[dict[str, Any]]:
        if self.current_group_id is None:
            rows: list[dict[str, Any]] = []
        else:
            rows = self.analysis_repository.list_growth_tasks(
                int(self.current_group_id), limit=500
            )
        active = [
            task for task in rows if task.get("status") in {"NOT_STARTED", "IN_PROGRESS", "PAUSED"}
        ]
        in_progress = [task for task in rows if task.get("status") == "IN_PROGRESS"]
        completed = [task for task in rows if task.get("status") == "COMPLETED"]
        history = [
            task for task in rows if task.get("status") in {"COMPLETED", "CANCELLED", "PAUSED"}
        ]
        if active:
            self._show_growth_tasks([task_to_home_item(task) for task in active[:5]])
        for widget, payload, include_history in (
            (self.home_in_progress_tasks_text, in_progress, False),
            (self.home_completed_tasks_text, completed[:50], True),
            (self.home_task_history_text, history[:100], True),
        ):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", self._growth_task_lines(payload, include_history=include_history))
            widget.configure(state="disabled")
        return active

    def _create_growth_task(self) -> None:
        if self.current_group_id is None:
            raise ValidationError("请先选择五开组合")
        task_name = simpledialog.askstring("新建养成任务", "任务名称：", parent=self)
        if not task_name:
            return
        target = simpledialog.askstring("新建养成任务", "目标：", parent=self)
        if not target:
            return
        reason = simpledialog.askstring("新建养成任务", "原因：", parent=self) or "用户主动创建"
        cost = simpledialog.askstring("新建养成任务", "预计成本（可写待核算）：", parent=self) or "待核算"
        account_text = simpledialog.askstring(
            "关联账号",
            "可选：输入号位或角色名；留空表示五开整体任务。",
            parent=self,
        )
        account_id = None
        if account_text:
            compact = account_text.strip()
            for account in self.repository.list_accounts(int(self.current_group_id)):
                if compact in {
                    str(account.get("slot_no") or ""),
                    f"{account.get('slot_no')}号",
                    str(account.get("character_name") or ""),
                } or compact in str(account.get("character_name") or ""):
                    account_id = int(account["account_id"])
                    break
            if account_id is None:
                raise ValidationError("没有找到对应账号，请输入准确号位或角色名")
        result = self.growth_task_service.create_user_task(
            int(self.current_group_id),
            {
                "account_id": account_id,
                "task_name": task_name,
                "target_text": target,
                "reason": reason,
                "estimated_cost_text": cost,
                "priority": "YELLOW",
            },
        )
        self._refresh_growth_task_views()
        messagebox.showinfo(
            "养成任务",
            f"已保存任务 #{result['growth_task_id']}。历史记录不会覆盖。",
            parent=self,
        )

    def _open_growth_task_manager(self) -> None:
        window = tk.Toplevel(self)
        window.title("AI养成任务管理")
        window.geometry("1100x650")
        window.minsize(820, 480)
        body = ttk.Frame(window, padding=10)
        body.pack(fill="both", expand=True)
        columns = ("id", "account", "name", "source", "priority", "score", "status", "target", "cost")
        tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="browse")
        labels = {
            "id": "任务ID", "account": "账号", "name": "任务名称", "source": "来源",
            "priority": "优先级", "score": "优先评分", "status": "状态", "target": "目标", "cost": "成本",
        }
        widths = {"id": 70, "account": 80, "name": 190, "source": 80, "priority": 100, "score": 80, "status": 75, "target": 210, "cost": 140}
        for column in columns:
            tree.heading(column, text=labels[column])
            tree.column(column, width=widths[column], anchor="w")
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        accounts = {
            int(item["account_id"]): f"{item['slot_no']}号 {item['character_name']}"
            for item in (
                self.repository.list_accounts(int(self.current_group_id))
                if self.current_group_id is not None else []
            )
        }

        def reload_rows() -> None:
            tree.delete(*tree.get_children())
            if self.current_group_id is None:
                return
            for task in self.analysis_repository.list_growth_tasks(int(self.current_group_id), limit=500):
                tree.insert(
                    "", "end", iid=str(task["growth_task_id"]),
                    values=(
                        task["growth_task_id"], accounts.get(task.get("account_id"), "五开整体"),
                        task["task_name"], "AI建议" if task["source_type"] == "AI_SUGGESTION" else "用户创建",
                        PRIORITY_LABELS.get(task["priority"], task["priority"]),
                        f"{float(task.get('priority_score') or 0):.1f}",
                        STATUS_LABELS.get(task["status"], task["status"]), task["target_text"],
                        task.get("actual_cost_text") or task.get("estimated_cost_text") or "待核算",
                    ),
                )

        def change_status(status: str) -> None:
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("任务管理", "请先选择任务。", parent=window)
                return
            task_id = int(selected[0])
            if status == "COMPLETED":
                self.growth_task_service.complete_task(
                    task_id, note="用户在任务管理页面确认完成"
                )
            else:
                self.analysis_repository.update_growth_task_status(
                    task_id, status, note="用户在任务管理页面修改状态"
                )
            reload_rows()
            self._refresh_growth_task_views()

        actions = ttk.Frame(window, padding=(10, 0, 10, 10))
        actions.pack(fill="x")
        for label, status in (
            ("开始", "IN_PROGRESS"), ("完成并复盘", "COMPLETED"),
            ("暂停", "PAUSED"), ("取消", "CANCELLED"),
        ):
            ttk.Button(actions, text=label, command=lambda value=status: change_status(value)).pack(
                side="left", padx=(0, 6)
            )
        ttk.Button(actions, text="关闭", command=window.destroy).pack(side="right")
        reload_rows()

    def _refresh_home_account_cards(self, accounts: list[dict[str, Any]]) -> None:
        for child in self.home_account_cards_frame.winfo_children():
            child.destroy()
        self.home_account_buttons = {}
        if not accounts:
            ttk.Label(
                self.home_account_cards_frame,
                text="尚无账号资料。请从“资料”导入现有账号文档。",
                foreground="#9a6700",
                wraplength=360,
                justify="left",
            ).grid(row=0, column=0, sticky="w")
            return
        for index, account in enumerate(sorted(accounts, key=lambda item: int(item["slot_no"]))):
            account_id = int(account["account_id"])
            slot_no = int(account["slot_no"])
            suffix = "辅助" if not is_combat_account(account) else ""
            button = ttk.Button(
                self.home_account_cards_frame,
                text=(
                    f"{slot_no}号{('·' + suffix) if suffix else ''}\n"
                    f"{account['character_name']}"
                ),
                style="Nav.TButton",
                command=lambda value=account_id: self._open_home_account(value),
            )
            row, column = divmod(index, 3)
            button.grid(
                row=row,
                column=column,
                sticky="nsew",
                padx=(0, 5 if column < 2 else 0),
                pady=(0, 5 if row == 0 else 0),
            )
            self.home_account_buttons[account_id] = button
        for column in range(3):
            self.home_account_cards_frame.columnconfigure(
                column, weight=1, uniform="home_account"
            )
        for row in range(2):
            self.home_account_cards_frame.rowconfigure(row, weight=1)

    def _open_home_account(self, account_id: int) -> None:
        self._select_panorama_account(int(account_id))
        self._select_navigation_group("账号")

    def _open_selected_home_advice_account(self, _event: tk.Event | None = None) -> None:
        selected = self.home_account_advice_tree.selection()
        if not selected:
            return
        account_id = self.home_advice_account_ids.get(str(selected[0]))
        if account_id is not None:
            self._open_home_account(int(account_id))

    def _refresh_home_market(self) -> None:
        personal_rows = self.personal_market_service.list_samples(
            server_name=str((
                (self.repository.get_group(int(self.current_group_id)) or {}).get("server_name")
                if self.current_group_id is not None else ""
            ) or ""),
            limit=20,
        )
        if personal_rows:
            today_text = date.today().isoformat()
            today_rows = [row for row in personal_rows if str(row.get("observed_at"))[:10] == today_text]
            recent_ids = [int(row["market_sample_id"]) for row in personal_rows[:5]]
            high_count = 0
            highest = "无"
            for sample_id in recent_ids:
                with closing(connect_analysis_database(self.analysis_database_path)) as connection:
                    row = connection.execute(
                        "SELECT judgement FROM personal_market_analysis_records "
                        "WHERE market_sample_id=? ORDER BY market_decision_id DESC LIMIT 1",
                        (sample_id,),
                    ).fetchone()
                if row and str(row["judgement"]) in {"S", "A"}:
                    high_count += 1
                    highest = "S级" if str(row["judgement"]) == "S" else ("A级" if highest != "S级" else highest)
            latest = personal_rows[0]
            self.home_market_var.set(
                f"今日个人行情：{len(today_rows)}条｜近期疑似捡漏：{high_count}条｜最高：{highest}\n"
                f"最近：{latest['standard_name']}｜{float(latest['game_coin_price_wan']):g}万游戏币｜"
                f"{latest['source_type']}｜可在AI对话中继续报价格或二次核价。"
            )
            return
        rows = self.analysis_repository.list_market_observations(limit=3)
        if not rows:
            self.home_market_var.set("暂无市场观察。看到装备或宝宝时，可先去市场页面记录。")
            return
        lines = []
        for row in rows:
            kind = "装备" if row.get("item_kind") == "EQUIPMENT" else "宝宝"
            price = format_dual_price(
                row["game_coin_price_wan"],
                row["cny_equivalent"],
                input_currency=row["input_currency"],
            )
            lines.append(
                f"{kind}｜{row['standard_name']}｜{price}｜{row['observed_at']}"
            )
        self.home_market_var.set("\n".join(lines))

    def _set_home_advice_placeholders(self, message: str) -> None:
        for item_id in self.home_account_advice_tree.get_children():
            self.home_account_advice_tree.delete(item_id)
        self.home_advice_account_ids = {}
        for slot_no in (1, 2, 3, 4, 5, 6):
            variable = self.home_advice_card_vars.get(slot_no)
            if variable is not None:
                variable.set(message)
            self._insert_wrapped_tree_row(
                self.home_account_advice_tree,
                (f"{slot_no}号", "未录入", message, "—", "—", "—"),
                (12, 8, 18, 20, 30, 24),
                iid=f"slot:{slot_no}",
            )

    @staticmethod
    def _first_equipment_advice(check: dict[str, Any]) -> str:
        findings = []
        for item in check.get("equipment") or []:
            finding = str(item.get("finding") or "").strip()
            if finding and any(token in finding for token in ("缺", "未", "不足", "待确认")):
                findings.append(f"{item.get('slot') or '装备'}：{finding}")
        return findings[0] if findings else "当前记录未发现可确认的装备缺项；换装时比较数字差值"

    def _refresh_home_account_advice(
        self, accounts: list[dict[str, Any]], payload: dict[str, Any]
    ) -> None:
        checks = {
            int(item["account"]["account_id"]): item
            for item in payload.get("account_checks") or []
        }
        for item_id in self.home_account_advice_tree.get_children():
            self.home_account_advice_tree.delete(item_id)
        self.home_advice_account_ids = {}
        known_slots: set[int] = set()
        priority_order = {"RED": 0, "YELLOW": 1, "GREEN": 2}
        for account in sorted(accounts, key=lambda item: int(item["slot_no"])):
            slot_no = int(account["slot_no"])
            known_slots.add(slot_no)
            variable = self.home_advice_card_vars.get(slot_no)
            if variable is None:
                continue
            auxiliary = not is_combat_account(account)
            account_label = (
                f"{slot_no}号 {account['character_name']}"
                + ("（辅助）" if auxiliary else "")
            )
            row_id = f"slot:{slot_no}"
            self.home_advice_account_ids[row_id] = int(account["account_id"])
            if auxiliary:
                variable.set(
                    f"定位：{account.get('role_position') or '仓库/摆摊'}\n"
                    "优势：团队资产与变现入口\n"
                    "建议：只分析仓库、摆摊价格和物品变现\n"
                    "不做：装备、宝宝、修炼等战斗提升判断"
                )
                self._insert_wrapped_tree_row(
                    self.home_account_advice_tree,
                    (
                        account_label,
                        account.get("role_position") or "仓库/摆摊",
                        "团队资产与变现入口",
                        "不参与战斗能力分析",
                        "仓库、摆摊价格、物品变现",
                        "维护库存来源与成交记录",
                    ),
                    (12, 8, 18, 20, 30, 24),
                    iid=row_id,
                )
                continue
            check = checks.get(int(account["account_id"]))
            if check is None:
                variable.set(
                    f"定位：{account.get('role_position') or '未填写'}\n"
                    "当前资料不足，无法确定。\n建议：先确认最新账号快照"
                )
                self._insert_wrapped_tree_row(
                    self.home_account_advice_tree,
                    (
                        account_label,
                        account.get("role_position") or "未填写",
                        "尚无确认快照",
                        "当前事实未确认",
                        "暂不判断",
                        "先确认最新账号快照",
                    ),
                    (12, 8, 18, 20, 30, 24),
                    iid=row_id,
                )
                continue
            task_rows = sorted(
                check.get("tasks") or [],
                key=lambda item: (
                    priority_order.get(str(item.get("priority")), 9),
                    str(item.get("category") or ""),
                ),
            )
            top = task_rows[0] if task_rows else {}
            equipment_count = len(check.get("equipment") or [])
            pet = check.get("pet") or {}
            pet_missing = "、".join(pet.get("missing") or [])
            cultivation = next(
                (item for item in task_rows if item.get("category") == "CULTIVATION"),
                None,
            )
            advantage = (
                f"已确认快照；装备检查{equipment_count}项；"
                f"主宠{pet.get('current_pet') or '未记录'}"
                if check.get("snapshot_id") is not None
                else "尚无确认快照"
            )
            shortfall = str(top.get("missing") or "未发现来自确认字段的明确短板")
            pet_advice = (
                f"先补充/确认：{pet_missing}"
                if pet_missing
                else "资料已记录；换宠前比较技能、成长、资质和用途"
            )
            cultivation_advice = (
                str(cultivation.get("target"))
                if cultivation
                else "未发现可由当前数据确认的阶段缺口"
            )
            data_state = (
                f"快照已确认｜装备{equipment_count}项｜主宠{pet.get('current_pet') or '未记录'}"
                if check.get("snapshot_id") is not None
                else "尚无确认快照"
            )
            equipment_pet = (
                f"装备：{self._first_equipment_advice(check)}；宝宝：{pet_advice}"
            )
            direction = str(
                top.get("target")
                or cultivation_advice
                or top.get("missing")
                or "维持现状，等待更多真实数据"
            )
            variable.set(
                f"定位：{account.get('role_position') or '未填写'}\n"
                f"优势：{advantage}\n"
                f"短板：{shortfall}\n"
                f"装备：{self._first_equipment_advice(check)}\n"
                f"宝宝：{pet_advice}\n"
                f"修炼：{cultivation_advice}"
            )
            self._insert_wrapped_tree_row(
                self.home_account_advice_tree,
                (
                    account_label,
                    account.get("role_position") or "未填写",
                    data_state,
                    shortfall,
                    equipment_pet,
                    direction,
                ),
                (12, 8, 18, 20, 30, 24),
                iid=row_id,
            )
        for slot_no in set((1, 2, 3, 4, 5, 6)) - known_slots:
            variable = self.home_advice_card_vars.get(slot_no)
            if variable is not None:
                variable.set("账号未录入")
            self._insert_wrapped_tree_row(
                self.home_account_advice_tree,
                (f"{slot_no}号", "未录入", "账号未录入", "—", "—", "—"),
                (12, 8, 18, 20, 30, 24),
                iid=f"slot:{slot_no}",
            )
        # Per-account summaries remain in the six account cards.  The home
        # route card is rendered by DynamicGrowthRoutePlanner and must not be
        # replaced by the former fixed long-term reminder strings.

    def _refresh_home_daily_advisor_table(self) -> None:
        """Render the daily briefing as a compact, account-readable table."""
        tree = getattr(self, "home_daily_advisor_tree", None)
        variable = getattr(self, "home_daily_advisor_var", None)
        if tree is None or variable is None:
            return
        for item_id in tree.get_children():
            tree.delete(item_id)
        section = "摘要"
        rows: list[tuple[str, str, str]] = []
        for raw_line in str(variable.get() or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("【") and line.endswith("】"):
                section = line[1:-1].strip() or "摘要"
                continue
            numbered = re.match(r"^(\d+)[.、]\s*(.+)$", line)
            if numbered:
                body = numbered.group(2).strip()
                project, separator, detail = body.partition("｜")
                combined = f"{project} {detail}"
                if section in {"优先方案", "推荐方案", "今日建议", "当前优先事项"}:
                    row_category = (
                        "资料补充"
                        if any(token in combined for token in ("资料", "缺少", "未记录", "补齐", "补充"))
                        else "提升建议"
                    )
                else:
                    row_category = section
                rows.append(
                    (
                        row_category,
                        project.strip(),
                        detail.strip() if separator else "",
                    )
                )
                continue
            if line.startswith(("•", "·")):
                body = line[1:].strip()
                project, separator, detail = body.partition("：")
                rows.append(
                    (
                        section,
                        project.strip(),
                        detail.strip() if separator else "",
                    )
                )
                continue
            if rows and rows[-1][0] == section and not rows[-1][2]:
                category, project, _detail = rows[-1]
                rows[-1] = (category, project, line)
            else:
                rows.append((section, line, ""))
        if not rows:
            rows.append(("状态", "尚未生成每日顾问摘要", "请点击重新分析"))
        # A missing field or a low cultivation level is an item to address,
        # not a complete plan.  Reserve “规划” for a dated activity/dungeon
        # schedule built from verified activity facts.
        rows.extend(self._home_verified_activity_plan_rows(limit=8))
        for index, values in enumerate(rows[:20]):
            self._insert_wrapped_tree_row(
                tree, values, (10, 34, 42), iid=f"daily:{index}"
            )

    def _home_verified_activity_plan_rows(
        self, *, limit: int = 8
    ) -> list[tuple[str, str, str]]:
        """Return a concise seven-day plan without inventing opening times."""

        if self.current_group_id is None:
            return []
        recommendations: dict[str, dict[str, Any]] = {}
        try:
            report = self.daily_activity_service.activity_engine.recommend(
                int(self.current_group_id), "生成未来七天活动与副本规划"
            )
            recommendations = {
                str(item.get("activity_code") or ""): dict(item)
                for item in report.get("results") or []
            }
        except Exception:
            # The opening schedule is still useful when account-fit rules are
            # unavailable, but the UI must say that fit was not determined.
            recommendations = {}

        today = datetime.now().astimezone().date()
        result: list[tuple[str, str, str]] = []
        for offset in range(7):
            target = today + timedelta(days=offset)
            try:
                view = self.activity_fact_store.day_view(target)
            except Exception:
                continue
            facts = [
                *list(view.get("special_events") or []),
                *list(view.get("daily_routines") or []),
            ]
            for fact in facts:
                code = str(fact.get("activity_code") or "")
                recommendation = recommendations.get(code) or {}
                raw_status = str(recommendation.get("status") or "")
                advice = {
                    "RECOMMENDED": "建议参加",
                    "CONDITIONAL": "满足条件后参加",
                    "NOT_RECOMMENDED": "暂不建议参加",
                }.get(raw_status, "开放时间已确认，账号是否适合还需查看详情")
                day = WEEKDAY_LABELS.get(target.isoweekday(), target.isoformat())
                time_label = schedule_text(
                    fact.get("time_windows"),
                    all_day=bool(fact.get("all_day")),
                    fallback="具体时间尚未记录",
                )
                activity_name = str(fact.get("activity_name") or code or "未命名活动")
                reason = str(
                    recommendation.get("reason")
                    or "开放时间有可靠来源；没有账号适配结论时不强行推荐"
                )
                result.append(
                    (
                        "活动与副本规划",
                        f"{day} {time_label}｜{activity_name}｜{advice}",
                        reason,
                    )
                )
                if len(result) >= max(1, int(limit)):
                    return result
        if not result:
            result.append(
                (
                    "活动与副本规划",
                    "未来七天没有可靠来源确认的活动安排",
                    "不会根据旧攻略或AI记忆猜测开放时间",
                )
            )
        return result

    def _schedule_home_payload(self, group_id: int, *, force: bool = False) -> None:
        group_id = int(group_id)
        if force:
            self._home_payload_cache.pop(group_id, None)
        if group_id in self._home_refresh_inflight:
            return
        self._home_refresh_inflight.add(group_id)
        self.home_conclusion_var.set("正在后台读取账号事实并生成状态分析……")
        self.home_ai_var.set("正在后台分析；界面仍可继续操作")
        if hasattr(self, "home_daily_advisor_status_var"):
            self.home_daily_advisor_status_var.set("正在后台生成每日顾问摘要；界面不会等待模型")

        def worker() -> dict[str, Any]:
            payload = self.daily_decision_service.build(group_id)
            route_payload = self.growth_route_planner.build(group_id)
            payload["dynamic_growth_route"] = route_payload
            payload["ai_advisor_context"] = self.ai_advisor_context_service.build(
                group_id,
                question="生成今日账号状态、最大问题与前三项建议",
                route_type="TEAM_ANALYSIS",
                force=force,
                daily_payload=payload,
                route_payload=route_payload,
            )
            boss_briefing = self.daily_boss_briefing_service.build(
                group_id,
                force=force,
                generation_reason="MANUAL_REFRESH" if force else "DAILY_STARTUP",
            )
            execution_sync = self.execution_plan_service.sync_from_briefing(
                boss_briefing
            )
            payload["v6_advisor"] = {
                "boss_briefing": boss_briefing,
                "execution_plan": {
                    "sync": execution_sync,
                    "active": self.execution_plan_service.list_active(group_id, limit=20),
                },
                "asset_center": self.asset_allocation_center_service.build(group_id),
                "completeness": self.completeness_reminder_service.build(group_id),
                "weekly_report": self.growth_period_report_service.build(
                    group_id, period_type="WEEK", force=force
                ),
                "monthly_report": self.growth_period_report_service.build(
                    group_id, period_type="MONTH", force=force
                ),
                "activity_advisor": self.activity_advisor_v6_service.build(group_id),
                "knowledge_growth": self.knowledge_growth_service.status(group_id),
                "backup_health": (
                    self.backup_health_service.check(self.data_environment)
                    if self.backup_health_service is not None else {}
                ),
            }
            payload["v7_advisor"] = self.active_operations_v7_service.build(
                group_id,
                environment=self.data_environment,
                force=force,
            )
            payload["v8_advisor"] = self.intelligent_operations_v8_service.build(
                group_id,
                question="生成今日智能经营摘要",
                route_type="TEAM_ANALYSIS",
                context=payload["ai_advisor_context"],
                persist=True,
                force=force,
            )
            return payload

        def completed(payload: dict[str, Any]) -> None:
            self._home_refresh_inflight.discard(group_id)
            self._home_payload_cache[group_id] = (time.monotonic(), payload)
            if self.current_group_id == group_id:
                self._refresh_home()

        def failed(exc: Exception) -> None:
            self._home_refresh_inflight.discard(group_id)
            if self.current_group_id == group_id:
                self.home_conclusion_var.set(f"账号状态读取失败：{exc}")
                self.home_ai_var.set("请检查数据状态后重试")
                if hasattr(self, "home_daily_advisor_status_var"):
                    self.home_daily_advisor_status_var.set(f"每日顾问摘要读取失败：{exc}")

        self._submit_background(worker, completed, failed)

    def _start_daily_activity_update(self, *, force: bool = False) -> None:
        """Run the once-per-Windows-date activity update outside the Tk thread."""
        if self._daily_activity_update_inflight or self._destroying:
            return
        self._daily_activity_update_inflight = True
        if hasattr(self, "home_activity_update_status_var"):
            self.home_activity_update_status_var.set("活动事实：正在核验官方来源与已审核规则……")

        def worker() -> dict[str, Any]:
            update = self.daily_activity_update_service.ensure_updated(
                datetime.now().astimezone().date(),
                trigger_type="MANUAL_REFRESH" if force else "FIRST_STARTUP",
                force=force,
            )
            reminder = None
            if self.current_group_id is not None:
                reminder = self.activity_reminder_service.build(
                    int(self.current_group_id), datetime.now().astimezone().date()
                )
            return {"update": update, "reminder": reminder}

        def completed(payload: dict[str, Any]) -> None:
            self._daily_activity_update_inflight = False
            update = dict(payload.get("update") or {})
            cache_text = "使用今日缓存" if update.get("cache_hit") else "今日首次更新完成"
            warning_count = len(update.get("warnings") or [])
            status = (
                f"已更新（{warning_count}个来源暂不可用）"
                if warning_count else "已更新"
            )
            finished = str(update.get("finished_at") or "")[:19]
            self.home_activity_update_status_var.set(
                f"活动事实：{cache_text}｜{status}｜{finished or update.get('update_date', '')}"
            )
            reminder = payload.get("reminder")
            if reminder:
                self.home_activity_reminder_var.set(format_activity_reminders(reminder))
            if hasattr(self, "daily_activity_ui"):
                self.daily_activity_ui.refresh()

        def failed(error: Exception) -> None:
            self._daily_activity_update_inflight = False
            if hasattr(self, "home_activity_update_status_var"):
                self.home_activity_update_status_var.set(
                    f"活动事实更新失败：{error}；未生成无来源活动。"
                )
            if hasattr(self, "home_activity_reminder_var"):
                self.home_activity_reminder_var.set(
                    "今日活动更新失败；请在“每日活动”查看来源状态。不会使用历史攻略猜测今日活动。"
                )

        self._submit_background(worker, completed, failed)

    def _refresh_activity_reminder_async(self) -> None:
        if (
            self._activity_reminder_inflight
            or self.current_group_id is None
            or self._destroying
            or not getattr(self, "activity_auto_update_enabled", False)
            or not hasattr(self, "home_activity_reminder_var")
        ):
            return
        self._activity_reminder_inflight = True
        group_id = int(self.current_group_id)

        def worker() -> dict[str, Any]:
            return self.activity_reminder_service.build(
                group_id, datetime.now().astimezone().date()
            )

        def completed(payload: dict[str, Any]) -> None:
            self._activity_reminder_inflight = False
            if self.current_group_id == group_id:
                self.home_activity_reminder_var.set(format_activity_reminders(payload))

        def failed(error: Exception) -> None:
            self._activity_reminder_inflight = False
            if self.current_group_id == group_id:
                self.home_activity_reminder_var.set(f"活动提醒读取失败：{error}")

        self._submit_background(worker, completed, failed)

    def _refresh_home(self, *, force: bool = False) -> None:
        if not hasattr(self, "home_advice_card_vars"):
            return
        self._mark_page_refreshed(self.home_tab)
        if self.current_group_id is None:
            self.home_data_update_var.set("最近数据更新时间：暂无")
            self.home_ai_read_state_var.set("AI读取状态：尚未绑定五开")
            self.home_account_data_state_var.set("账号数据状态：尚无账号资料")
            if hasattr(self, "home_daily_advisor_var"):
                self.home_daily_advisor_var.set("尚无确认账号事实，暂不能生成每日顾问摘要。")
                self.home_daily_advisor_status_var.set("等待导入并确认账号资料")
            if hasattr(self, "home_v6_execution_var"):
                self.home_v6_execution_var.set("尚未选择五开，暂无执行计划。")
                self.home_v6_asset_var.set("尚未选择五开，无法检查资产与资料。")
                self.home_v6_report_var.set("尚未选择五开，暂无成长报告。")
            self.home_strategy_var.set("养号出售")
            self.home_inspection_var.set("尚无账号资料，无法生成AI成长路线规划。")
            self.home_conclusion_var.set("还没有账号档案，第一步请导入现有五开资料。")
            self.home_status_var.set("尚未建立")
            self.home_value_var.set("未填写")
            self.home_update_var.set("暂无数据")
            self.home_meta_var.set("尚未选择五开｜当前价值未填写｜暂无快照")
            self.home_stage_var.set("资料导入阶段")
            self.home_shortfall_var.set("缺少账号档案")
            self.home_recent_var.set("等待首次导入")
            self.home_pending_var.set("• 导入账号资料\n• 确认识别结果")
            self.home_ai_var.set("AI将在账号资料确认后提供可追溯建议。")
            self.home_avoid_var.set("没有真实快照前，不判断装备、宝宝或修炼问题")
            if hasattr(self, "home_team_advisor_var"):
                self.home_team_advisor_var.set("尚无五开事实，暂不能形成投资判断。")
                self.home_data_diagnosis_var.set("尚无账号可诊断。")
                self.home_improvement_scheme_var.set("尚未生成AI提升分析。")
            self.home_growth_payload = {}
            self.home_evidence_payload = {}
            self._refresh_home_account_cards([])
            self._refresh_home_market()
            self._set_home_advice_placeholders("账号未录入")
            return

        group_id = int(self.current_group_id)
        self._refresh_activity_reminder_async()
        cached = self._home_payload_cache.get(group_id)
        if force:
            cached = None
            self._home_payload_cache.pop(group_id, None)
        if cached is None or time.monotonic() - cached[0] > 120.0:
            self._schedule_home_payload(group_id, force=force)
            return

        group = self.repository.get_group(group_id)
        strategy_code = str((group or {}).get("strategic_goal") or "SELL_GROWTH")
        self.home_strategy_var.set(STRATEGIC_GOAL_LABELS.get(strategy_code, "养号出售"))
        accounts = self.repository.list_accounts(group_id)
        self._refresh_home_account_cards(accounts)
        self._refresh_home_market()
        self.home_growth_payload = cached[1]
        advisor_context = dict(self.home_growth_payload.get("ai_advisor_context") or {})
        if hasattr(self, "home_daily_advisor_var"):
            if advisor_context:
                self.home_daily_advisor_var.set(format_daily_advisor_summary(advisor_context))
                cache_state = (
                    "使用今日签名缓存"
                    if (advisor_context.get("cache") or {}).get("daily_cache_hit")
                    else "已按最新事实生成"
                )
                profile_count = int(
                    ((advisor_context.get("confirmed_user_profile") or {}).get("profile_count") or 0)
                )
                self.home_daily_advisor_status_var.set(
                    f"{cache_state}｜{advisor_context.get('generated_at') or ''}｜"
                    f"已确认偏好{profile_count}项｜只读分析"
                )
            else:
                self.home_daily_advisor_var.set("当前摘要尚未生成，请点击重新分析。")
                self.home_daily_advisor_status_var.set("AIAdvisorContext尚无缓存")
        v6_payload = dict(self.home_growth_payload.get("v6_advisor") or {})
        self._last_v6_dashboard_payload = v6_payload
        v7_payload = dict(self.home_growth_payload.get("v7_advisor") or {})
        self._last_v7_dashboard_payload = v7_payload
        v8_payload = dict(self.home_growth_payload.get("v8_advisor") or {})
        self._last_v8_dashboard_payload = v8_payload
        briefing = dict(v6_payload.get("boss_briefing") or {})
        v7_briefing = dict(v7_payload.get("daily_briefing") or {})
        if v7_briefing:
            self.home_daily_advisor_var.set(format_v7_briefing(v7_briefing))
            self.home_daily_advisor_status_var.set(
                f"V7主动经营汇报｜{v7_briefing.get('report_date') or ''}｜"
                + ("使用今日签名缓存" if v7_briefing.get("cache_hit") else "按最新事实生成")
            )
        elif briefing:
            self.home_daily_advisor_var.set(format_boss_briefing(briefing))
        if v8_payload:
            self.home_daily_advisor_var.set(format_v8_operating_summary(v8_payload))
            self.home_daily_advisor_status_var.set(
                f"V9智能经营决策摘要｜{v8_payload.get('generated_at') or ''}｜"
                "五顾问交叉复核｜只读账号事实"
            )
        active_plan = list((v6_payload.get("execution_plan") or {}).get("active") or [])
        v7_plan_groups = dict(v7_payload.get("proactive_plans") or {}).get("plans") or {}
        v7_active = [
            row
            for rows in v7_plan_groups.values()
            for row in rows
            if row.get("status") in {"NOT_STARTED", "IN_PROGRESS", "PAUSED"}
        ]
        self.home_v6_execution_var.set(
            (
                f"当前{len(v7_active or active_plan)}项｜"
                + "；".join(
                    str(row.get("title") or row.get("task_name") or "待确认")
                    for row in (v7_active or active_plan)[:3]
                )
            ) if (v7_active or active_plan) else "当前没有待执行计划；建议变化后会重新计算。"
        )
        asset_center = dict(v7_payload.get("asset_decisions") or v6_payload.get("asset_center") or {})
        completeness = dict(v7_payload.get("data_completion") or v6_payload.get("completeness") or {})
        self.home_v6_asset_var.set(
            f"当前使用资产{asset_center.get('current_use_count') or 0}件｜"
            f"待调配/备用{asset_center.get('idle_or_flow_count') or 0}件\n"
            f"{completeness.get('summary') or '资料完整度等待检查'}"
        )
        weekly = dict(v6_payload.get("weekly_report") or {})
        monthly = dict(v6_payload.get("monthly_report") or {})
        backup_health = dict(v6_payload.get("backup_health") or {})
        model_health = dict(v7_payload.get("model_scheduling") or {})
        project_health = dict(v7_payload.get("project_health") or {})
        self.home_v6_report_var.set(
            f"周报{weekly.get('period_start') or '-'}～{weekly.get('period_end') or '-'}｜"
            f"月报{monthly.get('period_start') or '-'}～{monthly.get('period_end') or '-'}\n"
            f"模型{len(model_health.get('available_models') or [])}个｜"
            f"{'正式9库完整' if project_health.get('database_integrity_ok') and project_health.get('database_count') == 9 else (backup_health.get('backup_reminder') or '系统健康待检查')}"
        )
        self.home_stage_var.set(self.home_growth_payload["stage"])
        display_group_name = str((group or {}).get("group_name") or "").strip()
        if not display_group_name or "?" in display_group_name:
            display_group_name = f"{(group or {}).get('server_name') or '未命名'}五开"
        snapshots = {
            int(row["account_id"]): self.repository.get_latest_snapshot(int(row["account_id"]))
            for row in accounts
        }
        snapshot_rows = [row for row in snapshots.values() if row is not None]
        latest_snapshot_time = max(
            (str(row.get("created_at") or "") for row in snapshot_rows), default=""
        )
        active_count = sum(row["status"] == "ACTIVE" for row in accounts)
        combat_count = sum(is_combat_account(row) for row in accounts)
        support_count = len(accounts) - combat_count
        self.home_data_update_var.set(
            f"最近数据更新时间：{latest_snapshot_time or '尚无确认快照'}"
        )
        self.home_ai_read_state_var.set(
            f"AI读取状态：当前事实可用，读取{len(snapshot_rows)}个最新快照"
        )
        self.home_account_data_state_var.set(
            f"账号数据状态：{len(accounts)}个账号，{combat_count}参战 + "
            f"{support_count}辅助，{len(snapshot_rows)}/{len(accounts)}有当前快照"
        )
        self.home_status_var.set(
            f"{display_group_name}\n{len(accounts)}个账号 · {combat_count}参战 + {support_count}辅助 · {active_count}个正常"
        )
        self.home_update_var.set(latest_snapshot_time or "尚无确认快照")

        total_yuan = 0.0
        known_values = 0
        shortfalls: list[str] = []
        missing_detail: list[str] = []
        missing_by_account: list[tuple[int, int, str]] = []
        latest_snapshot_ids: list[int] = []
        for account in accounts:
            account_id = int(account["account_id"])
            snapshot = snapshots[account_id]
            value_rows = self.repository.list_account_values(account_id)
            value = (
                value_rows[0]["total_value_yuan"]
                if value_rows
                else account.get("current_estimated_value_yuan")
            )
            if value is not None:
                total_yuan += float(value)
                known_values += 1
            combat_account = is_combat_account(account)
            if snapshot is None:
                if combat_account:
                    text = f"{account['slot_no']}号账号资料缺失：尚无确认快照"
                    missing_by_account.append((99, int(account["slot_no"]), text))
                continue
            if not combat_account:
                # 辅助号只参与仓库、摆摊、价格和变现，不检查战斗资料完整度。
                continue
            latest_snapshot_ids.append(int(snapshot["snapshot_id"]))
            character = snapshot.get("character") or {}
            core_fields = ("hp", "mp", "damage", "spell_damage", "defense", "speed")
            missing_core = [field for field in core_fields if character.get(field) in (None, "")]
            missing_parts: list[str] = []
            if missing_core:
                missing_parts.append(f"人物核心属性{len(missing_core)}项")
            if not snapshot.get("equipment"):
                missing_parts.append("装备")
            if not snapshot.get("pets"):
                missing_parts.append("宝宝")
            if not snapshot.get("pet_equipment"):
                missing_parts.append("宝宝装备")
            if not snapshot.get("cultivation"):
                missing_parts.append("修炼")
            if not snapshot.get("resources"):
                missing_parts.append("资源")
            if missing_parts:
                text = f"{account['slot_no']}号账号资料缺失：{'、'.join(missing_parts)}"
                missing_by_account.append((len(missing_parts), int(account["slot_no"]), text))

        missing_by_account.sort(key=lambda item: (-item[0], item[1]))
        shortfalls = [item[2] for item in missing_by_account]
        missing_detail = [f"资料缺失提醒：{item[2]}" for item in missing_by_account]

        self.home_value_var.set(
            f"{self._dual_from_yuan(total_yuan)}\n已记录{known_values}/{len(accounts)}个账号"
            if known_values
            else "尚无人工价值记录"
        )
        self.home_meta_var.set(
            f"{self.home_status_var.get().replace(chr(10), '｜')}｜"
            f"当前价值：{self.home_value_var.get().replace(chr(10), '｜')}｜"
            f"更新：{self.home_update_var.get()}"
        )
        largest_shortfall = (
            shortfalls[0]
            if shortfalls
            else "基础资料已齐，等待分析"
        )
        growth_home_tasks = self.home_growth_payload.get("home_tasks") or []
        if growth_home_tasks and growth_home_tasks[0].get("priority") in {"RED", "YELLOW"}:
            top_task = growth_home_tasks[0]
            largest_shortfall = (
                f"{top_task['slot_no']}号 {top_task['account_name']}：{top_task['missing']}"
            )
        self.home_shortfall_var.set(largest_shortfall)

        pending_batches, pending_segments, conflicts = self._home_import_status()

        latest_ai = None
        for run in self.analysis_repository.list_analysis_runs(
            int(self.current_group_id), limit=50
        ):
            if run["status"] == "COMPLETED":
                latest_ai = self.analysis_repository.get_analysis_run(
                    int(run["analysis_run_id"])
                )
                break
        ai_stale = False
        ai_advice = "尚无正式AI建议"
        ai_avoid = "没有正式AI分析前，不建议购买大件或根据缺失字段下结论"
        ai_summary = ""
        if latest_ai:
            used_ids = {int(value) for value in latest_ai.get("account_snapshot_ids", [])}
            ai_stale = bool(set(latest_snapshot_ids) - used_ids)
            output = latest_ai.get("final_output") or {}
            ai_summary = str(output.get("analysis_summary") or "").strip()
            plans = output.get("plans") or []
            plan_a = next((item for item in plans if item.get("plan_code") == "A"), None)
            if plan_a:
                steps = plan_a.get("steps") or []
                ai_advice = str(
                    (steps[0].get("action") if steps else None)
                    or plan_a.get("summary")
                    or ai_advice
                )
                ai_avoid = str(
                    plan_a.get("risk_summary")
                    or (steps[0].get("risk") if steps else None)
                    or "不建议在缺少来源和价格样本时直接投入"
                )
            if ai_stale:
                ai_advice = "账号已有新变化，最近AI方案需要重新分析。"
                ai_avoid = "不建议继续按过期方案执行"
        self.home_ai_var.set(ai_advice)
        self.home_avoid_var.set(ai_avoid)
        self._refresh_home_v12_panels(group_id, latest_ai)
        self._refresh_home_account_advice(accounts, self.home_growth_payload)
        self._home_growth_route_payload = dict(
            self.home_growth_payload.get("dynamic_growth_route") or {}
        )
        self.home_inspection_var.set(
            format_home_growth_route(self._home_growth_route_payload)
            if self._home_growth_route_payload
            else "当前事实不足以生成成长路线；请先确认账号资料和长期目标。"
        )

        investments = self.repository.list_investments(int(self.current_group_id))
        if investments:
            latest = investments[0]
            recent_text = (
                f"{latest['investment_date']}\n{latest['target_name']}\n"
                f"{self._investment_display(latest)}"
            )
        elif snapshot_rows:
            latest_account = max(
                (
                    (snapshots[int(account["account_id"])] or {}).get("created_at", ""),
                    account,
                )
                for account in accounts
                if snapshots[int(account["account_id"])] is not None
            )[1]
            recent_text = f"{latest_account['slot_no']}号 {latest_account['character_name']} 更新了确认快照"
        else:
            recent_text = "尚无装备、宝宝、属性或投资变化"
        self.home_recent_var.set(recent_text)

        pending_lines = []
        if pending_batches:
            pending_lines.append(f"• {pending_batches}批导入等待确认")
        if conflicts:
            pending_lines.append(f"• {conflicts}项资料冲突未处理")
        if missing_detail:
            pending_lines.extend(f"• {item}" for item in missing_detail[:6])
        if latest_ai is None:
            pending_lines.append("• 尚无正式AI分析")
        elif ai_stale:
            pending_lines.append("• 最近AI分析已过期")
        self.home_pending_var.set("\n".join(pending_lines) or "目前没有必须处理的资料事项")
        self.home_conclusion_var.set(
            ai_summary
            or (
                f"当前最大问题是：{largest_shortfall}。"
                if largest_shortfall != "基础资料已齐，等待分析"
                else f"{display_group_name}基础资料已齐，可按最近正式方案执行。"
            )
        )
        self.home_evidence_payload = {
            "group_id": int(self.current_group_id),
            "group_name": display_group_name,
            "snapshot_ids": latest_snapshot_ids,
            "analysis_run_id": latest_ai.get("analysis_run_id") if latest_ai else None,
            "pending_batch_count": pending_batches,
            "pending_segment_count": pending_segments,
            "unresolved_conflict_count": conflicts,
            "shortfalls": shortfalls,
            "decision_evidence": self.home_growth_payload.get("evidence", {}),
            "ai_advisor_context": advisor_context,
        }

    def _show_home_evidence(self) -> None:
        if not self.home_evidence_payload:
            messagebox.showinfo("查看依据", "当前还没有可展示的账号依据。", parent=self)
            return
        payload = self.home_evidence_payload
        decision_evidence = payload.get("decision_evidence") or {}
        advisor_context = payload.get("ai_advisor_context") or {}
        account_facts = advisor_context.get("account_facts") or {}
        modules = [
            str(row.get("module"))
            for row in advisor_context.get("module_trace") or []
            if row.get("called")
        ]
        messagebox.showinfo(
            "账号分析依据",
            (
                f"五开：{payload['group_name']}（group_id:{payload['group_id']}）\n"
                f"最新快照：{payload['snapshot_ids'] or '无'}\n"
                f"正式分析：{payload['analysis_run_id'] or '无'}\n"
                f"待确认导入：{payload['pending_batch_count']}批 / "
                f"{payload['pending_segment_count']}个资料块\n"
                f"未解决冲突：{payload['unresolved_conflict_count']}项\n"
                f"资料短板：{'；'.join(payload['shortfalls']) or '无'}\n"
                f"分析读取：{decision_evidence.get('snapshot_count', 0)}份最新快照、"
                f"{decision_evidence.get('investment_count', 0)}条投资、"
                f"{decision_evidence.get('price_record_count', 0)}条价格、"
                f"{decision_evidence.get('market_observation_count', 0)}条市场观察\n"
                f"V5统一上下文：{advisor_context.get('context_type') or '未生成'}\n"
                f"V5快照：{account_facts.get('snapshot_ids') or '无'}\n"
                f"V5调用模块：{'、'.join(modules) or '无'}"
            ),
            parent=self,
        )

    def _show_home_growth_checks(self) -> None:
        if not self.home_growth_payload:
            messagebox.showinfo(
                "当前养成检查",
                "尚无可检查的参战账号快照。",
                parent=self,
            )
            return
        detail = format_growth_check_report(self.home_growth_payload)
        window = tk.Toplevel(self)
        window.title("当前养成任务｜装备、符石与主宠检查")
        window.geometry("980x720")
        window.minsize(760, 520)
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="只检查参战账号；辅助账号仅显示仓库、摆摊、价格与变现。",
            foreground="#9a6700",
        ).pack(fill="x", anchor="w", pady=(0, 8))
        text = StructuredTextTable(body, height=20)
        text.pack(fill="both", expand=True)
        text.set_text(detail)

    # ----- single-account panorama -----

    def _build_panorama_tab_v07_legacy(self) -> None:
        self.panorama_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.panorama_tab, text="15. 单账号全景档案")

        account_actions = ttk.LabelFrame(
            self.panorama_tab,
            text="账号常用操作",
            padding=8,
        )
        account_actions.pack(fill="x", pady=(0, 8))
        for label, target, callback in (
            ("五开与账号档案", self.account_tab, None),
            ("人物属性", self.character_tab, None),
            ("装备", self.equipment_tab, None),
            ("宝宝", self.pet_tab, None),
            ("修炼与资源", self.cultivation_tab, None),
            ("投资记录", self.investment_tab, None),
            ("实时更新", self.realtime_update_ui.tab, self.realtime_update_ui.refresh_context),
        ):
            ttk.Button(
                account_actions,
                text=label,
                command=lambda frame=target, after=callback: self._navigate_to_page(frame, after),
            ).pack(side="left", padx=(0, 6))
        ttk.Button(
            account_actions,
            text="导入账号资料",
            command=self._open_first_account_import,
        ).pack(side="right")

        controls = ttk.LabelFrame(
            self.panorama_tab,
            text="选择当前账号的确认快照版本",
            style="Section.TLabelframe",
            padding=8,
        )
        controls.pack(fill="x")
        self.panorama_account_var = tk.StringVar(value="当前账号：未选择")
        ttk.Label(controls, textvariable=self.panorama_account_var, foreground="#2e74b5").pack(
            side="left", padx=(0, 14)
        )
        ttk.Label(controls, text="快照版本").pack(side="left", padx=(0, 6))
        self.panorama_version_var = tk.StringVar()
        self.panorama_version_combo = ttk.Combobox(
            controls,
            textvariable=self.panorama_version_var,
            state="readonly",
            width=35,
        )
        self.panorama_version_combo.pack(side="left", padx=(0, 8))
        self.panorama_version_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._refresh_panorama_content()
        )
        ttk.Label(
            version_bar,
            textvariable=self.panorama_header_vars["snapshot_time"],
            foreground="#5b6570",
        ).pack(side="left", padx=(10, 0))
        ttk.Button(
            controls,
            text="刷新全景档案",
            command=lambda: self._run_action(self._refresh_panorama_content),
        ).pack(side="left")
        ttk.Label(
            controls,
            text="只读页面；AI分析默认读取最新确认快照",
            foreground="#5b6570",
        ).pack(side="right")

        body = ttk.LabelFrame(
            self.panorama_tab,
            text="账号完整档案",
            style="Section.TLabelframe",
            padding=8,
        )
        body.pack(fill="both", expand=True, pady=(10, 0))
        panorama_pane = ttk.Panedwindow(body, orient="horizontal")
        panorama_pane.pack(fill="both", expand=True)
        display_frame = ttk.Frame(panorama_pane)
        records_frame = ttk.Frame(panorama_pane)
        panorama_pane.add(display_frame, weight=3)
        panorama_pane.add(records_frame, weight=2)
        scrollbar = ttk.Scrollbar(display_frame, orient="vertical")
        scrollbar.pack(side="right", fill="y")
        self.panorama_text = tk.Text(
            display_frame,
            wrap="word",
            font=("Microsoft YaHei UI", 10),
            spacing1=2,
            spacing3=5,
            yscrollcommand=scrollbar.set,
        )
        self.panorama_text.pack(side="left", fill="both", expand=True)
        scrollbar.configure(command=self.panorama_text.yview)
        self.panorama_text.configure(state="disabled")
        self.panorama_version_map: dict[str, int] = {}
        self._build_panorama_record_pages(records_frame)

    def _build_panorama_record_pages(self, parent: ttk.Frame) -> None:
        notebook = ttk.Notebook(parent)
        self.panorama_record_notebook = notebook
        notebook.pack(fill="both", expand=True)
        value_page = ttk.Frame(notebook, padding=8)
        effect_page = ttk.Frame(notebook, padding=8)
        notebook.add(value_page, text="账号价值记录")
        notebook.add(effect_page, text="投资效果追踪")

        self.value_vars = {
            key: tk.StringVar()
            for key in (
                "total_value_yuan", "valuation_source", "valuation_time",
                "equipment_value_yuan", "pet_value_yuan",
                "cultivation_value_yuan", "character_value_yuan",
            )
        }
        self.value_vars["valuation_time"].set(date.today().isoformat())
        labels = (
            ("当前估值（元）*", "total_value_yuan"),
            ("估值来源*", "valuation_source"),
            ("估值时间*", "valuation_time"),
            ("装备价值", "equipment_value_yuan"),
            ("宝宝价值", "pet_value_yuan"),
            ("修炼价值", "cultivation_value_yuan"),
            ("人物价值", "character_value_yuan"),
        )
        for row, (label, key) in enumerate(labels):
            ttk.Label(value_page, text=label).grid(row=row, column=0, sticky="e", padx=(0, 6), pady=3)
            ttk.Entry(value_page, textvariable=self.value_vars[key]).grid(
                row=row, column=1, sticky="ew", pady=3
            )
        ttk.Label(value_page, text="用户备注").grid(row=7, column=0, sticky="ne", padx=(0, 6), pady=3)
        self.value_notes = tk.Text(value_page, height=3, wrap="word", font=("Microsoft YaHei UI", 9))
        self.value_notes.grid(row=7, column=1, sticky="ew", pady=3)
        ttk.Button(
            value_page,
            text="新增价值记录（历史不覆盖）",
            command=lambda: self._run_action(self._save_account_value),
        ).grid(row=8, column=1, sticky="w", pady=6)
        self.value_history_tree = ttk.Treeview(
            value_page,
            columns=("time", "value", "source"),
            show="headings",
            height=8,
        )
        for key, title, width in (
            ("time", "时间", 105), ("value", "总估值", 85), ("source", "来源", 135)
        ):
            self.value_history_tree.heading(key, text=title)
            self.value_history_tree.column(key, width=width, anchor="w")
        self.value_history_tree.grid(row=9, column=0, columnspan=2, sticky="nsew", pady=(5, 0))
        value_page.columnconfigure(1, weight=1)
        value_page.rowconfigure(9, weight=1)

        self.effect_investment_var = tk.StringVar()
        self.effect_investment_map: dict[str, int] = {}
        ttk.Label(effect_page, text="投资项目*").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=3)
        self.effect_investment_combo = ttk.Combobox(
            effect_page, textvariable=self.effect_investment_var, state="readonly"
        )
        self.effect_investment_combo.grid(row=0, column=1, columnspan=3, sticky="ew", pady=3)
        self.effect_vars = {
            key: tk.StringVar()
            for key in (
                "before_damage", "after_damage", "before_speed", "after_speed",
                "before_efficiency", "after_efficiency", "attribute_change",
                "before_account_value_yuan", "after_account_value_yuan", "user_review",
            )
        }
        effect_fields = (
            ("投资前伤害", "before_damage", "投资后伤害", "after_damage"),
            ("投资前速度", "before_speed", "投资后速度", "after_speed"),
            ("投资前效率", "before_efficiency", "投资后效率", "after_efficiency"),
            ("投资前账号价值", "before_account_value_yuan", "投资后账号价值", "after_account_value_yuan"),
            ("属性提升", "attribute_change", "用户评价", "user_review"),
        )
        for row, (left_label, left_key, right_label, right_key) in enumerate(effect_fields, start=1):
            ttk.Label(effect_page, text=left_label).grid(row=row, column=0, sticky="e", padx=(0, 5), pady=3)
            ttk.Entry(effect_page, textvariable=self.effect_vars[left_key], width=17).grid(
                row=row, column=1, sticky="ew", padx=(0, 7), pady=3
            )
            ttk.Label(effect_page, text=right_label).grid(row=row, column=2, sticky="e", padx=(0, 5), pady=3)
            ttk.Entry(effect_page, textvariable=self.effect_vars[right_key], width=17).grid(
                row=row, column=3, sticky="ew", pady=3
            )
        ttk.Button(
            effect_page,
            text="新增投资效果记录（历史不覆盖）",
            command=lambda: self._run_action(self._save_investment_effect),
        ).grid(row=6, column=1, columnspan=3, sticky="w", pady=6)
        self.effect_history_tree = ttk.Treeview(
            effect_page,
            columns=("project", "damage", "speed", "value"),
            show="headings",
            height=9,
        )
        for key, title, width in (
            ("project", "投资项目", 140), ("damage", "伤害变化", 75),
            ("speed", "速度变化", 75), ("value", "价值变化", 85),
        ):
            self.effect_history_tree.heading(key, text=title)
            self.effect_history_tree.column(key, width=width, anchor="w")
        self.effect_history_tree.grid(row=7, column=0, columnspan=4, sticky="nsew", pady=(5, 0))
        for column in (1, 3):
            effect_page.columnconfigure(column, weight=1)
        effect_page.rowconfigure(7, weight=1)

    def _refresh_panorama_versions_v07_legacy(self) -> None:
        if not hasattr(self, "panorama_version_combo"):
            return
        self.panorama_version_map = {}
        if self.current_account_id is None:
            self.panorama_account_var.set("当前账号：未选择")
            self.panorama_version_combo["values"] = ()
            self.panorama_version_var.set("")
            self._show_text(self.panorama_text, "请先在顶部选择一个账号。")
            return
        account = self.repository.get_account(self.current_account_id)
        self.panorama_account_var.set(
            f"当前账号：{account['slot_no']}号 · {account['character_name']}"
        )
        snapshots = self.repository.list_snapshots(self.current_account_id)
        for index, snapshot in enumerate(snapshots):
            prefix = "最新确认" if index == 0 else "历史版本"
            display = (
                f"{prefix} V{snapshot['version_no']} · snapshot_id:{snapshot['snapshot_id']} · "
                f"{snapshot['created_at']}"
            )
            self.panorama_version_map[display] = int(snapshot["snapshot_id"])
        values = tuple(self.panorama_version_map)
        self.panorama_version_combo["values"] = values
        self.panorama_version_var.set(values[0] if values else "尚无确认快照")
        self._refresh_account_value_history()
        self._refresh_investment_effect_controls()
        self._refresh_panorama_content()
        self._preload_panorama_accounts()

    def _preload_panorama_accounts(self) -> None:
        """Warm every account summary in one background pass after startup/group change."""
        if self.current_group_id is None:
            return
        group_id = int(self.current_group_id)
        targets = [
            (int(account_id), int(item["snapshot_id"]))
            for account_id, item in self._panorama_account_summary_cache.items()
            if item.get("snapshot_id")
            and (int(account_id), int(item["snapshot_id"])) not in self._panorama_cache
        ]
        if not targets:
            return

        def worker() -> list[tuple[tuple[int, int], dict[str, Any]]]:
            warmed = []
            for account_id, snapshot_id in targets:
                data = self.panorama_service.build(account_id, snapshot_id)
                data["growth_advice"] = self.daily_decision_service.build_account_growth_advice(account_id)
                group_display = self.panorama_service.build_group_display(
                    int(data["account"]["group_id"])
                )
                warmed.append(((account_id, snapshot_id), {"data": data, "group_display": group_display}))
            return warmed

        def completed(rows: list[tuple[tuple[int, int], dict[str, Any]]]) -> None:
            if self.current_group_id != group_id:
                return
            now = time.monotonic()
            for key, bundle in rows:
                self._panorama_cache[key] = (now, bundle)

        self._submit_background(worker, completed, lambda _error: None)

    def _refresh_panorama_content_v07_legacy(self) -> None:
        if self.current_account_id is None:
            self._show_text(self.panorama_text, "请先选择一个账号。")
            return
        snapshot_id = self.panorama_version_map.get(self.panorama_version_var.get())
        data = self.panorama_service.build(self.current_account_id, snapshot_id)
        self._show_text(self.panorama_text, format_account_panorama(data))

    # ----- V0.8 single-page account panorama -----

    def _build_panorama_tab(self) -> None:
        self.panorama_tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.panorama_tab, text="账号全景档案")

        top = ttk.Frame(self.panorama_tab)
        top.pack(fill="x")
        ttk.Label(top, text="账号投资面板", font=("Microsoft YaHei UI", 17, "bold")).pack(
            side="left"
        )
        ttk.Button(
            top, text="导入账号资料", command=self._open_first_account_import
        ).pack(side="right")
        ttk.Button(
            top,
            text="查看账号参考资料",
            command=lambda: self._open_knowledge_module("ACCOUNT_REFERENCE"),
        ).pack(side="right", padx=8)
        ttk.Button(
            top,
            text="召唤兽知识",
            command=lambda: self._open_knowledge_module("PET"),
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            top,
            text="装备知识",
            command=lambda: self._open_knowledge_module("EQUIPMENT"),
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            top,
            text="快速更新",
            command=lambda: self._navigate_to_page(
                self.realtime_update_ui.tab, self.realtime_update_ui.refresh_context
            ),
        ).pack(side="right", padx=(0, 8))

        scroll_host = ttk.Frame(self.panorama_tab)
        scroll_host.pack(fill="both", expand=True, pady=(8, 0))
        self.panorama_canvas = tk.Canvas(scroll_host, highlightthickness=0)
        scrollbar = ttk.Scrollbar(scroll_host, orient="vertical", command=self.panorama_canvas.yview)
        scrollbar.pack(side="right", fill="y")
        self.panorama_canvas.pack(side="left", fill="both", expand=True)
        self.panorama_canvas.configure(yscrollcommand=scrollbar.set)
        self.panorama_content = ttk.Frame(self.panorama_canvas)
        self.panorama_canvas_window = self.panorama_canvas.create_window(
            (0, 0), window=self.panorama_content, anchor="nw"
        )
        self.panorama_content.bind(
            "<Configure>",
            lambda _event: self.panorama_canvas.configure(
                scrollregion=self.panorama_canvas.bbox("all")
            ),
        )
        self.panorama_canvas.bind(
            "<Configure>",
            lambda event: self.panorama_canvas.itemconfigure(
                self.panorama_canvas_window, width=event.width
            ),
        )
        self.bind_all("<MouseWheel>", self._on_panorama_mousewheel, add="+")

        group_overview = ttk.LabelFrame(self.panorama_content, text="五开账号概况", padding=8)
        self.panorama_group_overview_frame = group_overview
        self.panorama_group_var = tk.StringVar(value="尚未选择五开组合")
        self.panorama_roster_var = tk.StringVar(value="账号存在即展示；资料完整度只表示字段缺失。")
        self.panorama_group_title_label = ttk.Label(
            group_overview,
            textvariable=self.panorama_group_var,
            font=("Microsoft YaHei UI", 13, "bold"),
            foreground="#1f4e79",
            wraplength=980,
            justify="left",
        )
        self.panorama_group_title_label.pack(fill="x", anchor="w")
        self.panorama_group_roster_label = ttk.Label(
            group_overview,
            textvariable=self.panorama_roster_var,
            foreground="#5b6570",
            justify="left",
            wraplength=980,
        )
        # The six-account table below is the visible roster.  Keep this label
        # object only for compatibility with older integrations; showing it
        # would repeat the same account names above the table.
        self.panorama_account_cards_frame = ttk.Frame(group_overview)
        self.panorama_account_cards_frame.pack(fill="x")
        account_columns = (
            "account", "level_sect", "type", "position", "data", "shortfall", "status"
        )
        self.panorama_account_tree = ttk.Treeview(
            self.panorama_account_cards_frame,
            columns=account_columns,
            show="headings",
            # The team overview stays compact; all six accounts remain
            # reachable through the right-side scrollbar.  This leaves the
            # current account judgement visible on a 1280x900 screen.
            height=8,
            selectmode="browse",
        )
        for key, title, width, stretch in (
            ("account", "账号", 190, True),
            ("level_sect", "等级/门派", 135, False),
            ("type", "账号类型", 135, False),
            ("position", "定位", 170, True),
            ("data", "资料状态", 145, False),
            ("shortfall", "当前缺口/判断", 260, True),
            ("status", "状态", 90, False),
        ):
            self.panorama_account_tree.heading(key, text=title)
            self.panorama_account_tree.column(
                key, width=width, minwidth=70, stretch=stretch, anchor="w"
            )
        account_y = ttk.Scrollbar(
            self.panorama_account_cards_frame,
            orient="vertical",
            command=self.panorama_account_tree.yview,
        )
        account_controls = self._install_table_controls(
            self.panorama_account_cards_frame,
            self.panorama_account_tree,
            layout_key="account_team_overview",
            weights=(0.18, 0.12, 0.11, 0.14, 0.13, 0.24, 0.08),
            minimums=(125, 90, 85, 95, 95, 160, 70),
        )
        self.panorama_account_tree.configure(yscrollcommand=account_y.set)
        account_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.panorama_account_tree.grid(row=1, column=0, sticky="nsew")
        account_y.grid(row=1, column=1, sticky="ns")
        self.panorama_account_cards_frame.columnconfigure(0, weight=1)
        self.panorama_account_cards_frame.rowconfigure(1, weight=1)
        self.panorama_account_tree.tag_configure("selected", background="#dbeafe")

        def select_account_from_table(_event=None) -> None:
            selected = self.panorama_account_tree.selection()
            if not selected:
                return
            try:
                account_id = int(str(selected[0]).split(":", 1)[1])
            except (IndexError, TypeError, ValueError):
                return
            self._select_panorama_account(account_id)

        self.panorama_account_tree.bind(
            "<ButtonRelease-1>", select_account_from_table, add="+"
        )
        self.panorama_account_tree.bind("<Return>", select_account_from_table)
        # Hidden compatibility controls retain the stable invoke/cget surface
        # used by older automated UI checks; users only see the table above.
        self.panorama_account_compat_frame = ttk.Frame(group_overview)
        self.panorama_account_card_buttons: dict[int, tk.Button] = {}

        self.panorama_shared_asset_summary_var = tk.StringVar(value="等待五开资料")

        header = ttk.LabelFrame(self.panorama_content, text="账号核心卡片", padding=10)
        self.panorama_core_frame = header
        self.panorama_header_vars = {
            key: tk.StringVar(value="未填写")
            for key in (
                "role", "identity", "value", "goal", "snapshot_time", "position",
                "score", "problem", "next",
            )
        }
        self.panorama_role_label = ttk.Label(
            header,
            textvariable=self.panorama_header_vars["role"],
            font=("Microsoft YaHei UI", 15, "bold"),
            foreground="#1f4e79",
            wraplength=310,
            justify="left",
        )
        self.panorama_core_left_labels: list[ttk.Label] = []
        for row, key in enumerate(("identity", "position", "value"), start=1):
            label = ttk.Label(
                header,
                textvariable=self.panorama_header_vars[key],
                wraplength=310,
                justify="left",
            )
            self.panorama_core_left_labels.append(label)

        self.panorama_core_summary_labels: list[ttk.Label] = []
        score_label = ttk.Label(
            header,
            textvariable=self.panorama_header_vars["score"],
            font=("Microsoft YaHei UI", 11, "bold"),
            wraplength=500,
            justify="left",
        )
        problem_label = ttk.Label(
            header,
            textvariable=self.panorama_header_vars["problem"],
            foreground="#b42318",
            wraplength=500,
            justify="left",
        )
        next_label = ttk.Label(
            header,
            textvariable=self.panorama_header_vars["next"],
            foreground="#1f4e79",
            wraplength=500,
            justify="left",
        )
        goal_label = ttk.Label(
            header,
            textvariable=self.panorama_header_vars["goal"],
            wraplength=500,
            justify="left",
        )
        self.panorama_core_summary_labels.extend(
            (score_label, problem_label, next_label, goal_label)
        )

        core_table_wrap = ttk.Frame(header)
        core_table_wrap.grid(row=0, column=0, rowspan=4, columnspan=2, sticky="nsew", padx=(0, 20))
        self.panorama_core_tree = ttk.Treeview(
            core_table_wrap,
            columns=("item", "content"),
            show="headings",
            height=8,
        )
        self.panorama_core_tree.heading("item", text="账号项目")
        self.panorama_core_tree.heading("content", text="当前确认内容")
        self.panorama_core_tree.column("item", width=125, minwidth=95, stretch=False)
        self.panorama_core_tree.column("content", width=690, minwidth=300, stretch=True)
        self.panorama_core_tree._mh_wrap_widths = (14, 58)
        core_y = ttk.Scrollbar(core_table_wrap, orient="vertical", command=self.panorama_core_tree.yview)
        core_controls = self._install_table_controls(
            core_table_wrap,
            self.panorama_core_tree,
            layout_key="account_core_summary",
            weights=(0.20, 0.80),
            minimums=(110, 250),
        )
        self.panorama_core_tree.configure(yscrollcommand=core_y.set)
        core_controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.panorama_core_tree.grid(row=1, column=0, sticky="nsew")
        core_y.grid(row=1, column=1, sticky="ns")
        core_table_wrap.columnconfigure(0, weight=1)
        core_table_wrap.rowconfigure(1, weight=1)
        for variable in self.panorama_header_vars.values():
            variable.trace_add("write", lambda *_args: self._refresh_panorama_core_table())
        self._refresh_panorama_core_table()
        header.columnconfigure(0, weight=1)
        header.columnconfigure(1, weight=1)

        actions = ttk.Frame(header)
        actions.grid(row=0, column=2, rowspan=3, sticky="ne")
        self.panorama_edit_button = ttk.Button(
            actions, text="编辑当前账号", command=self._toggle_panorama_editor
        )
        self.panorama_edit_button.pack(fill="x")
        ttk.Button(actions, text="查看依据", command=self._show_panorama_evidence).pack(
            fill="x", pady=(6, 0)
        )

        version_bar = ttk.Frame(header)
        version_bar.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(9, 0))
        ttk.Label(version_bar, text="当前状态", foreground="#1f6d42").pack(side="left", padx=(0, 6))
        self.panorama_current_state_var = tk.StringVar(value="正在读取最新确认资料")
        ttk.Label(version_bar, textvariable=self.panorama_current_state_var).pack(side="left")
        self.panorama_version_var = tk.StringVar()
        self.panorama_version_combo = ttk.Combobox(
            version_bar,
            textvariable=self.panorama_version_var,
            state="readonly",
            width=30,
        )
        # 历史快照仍在后台保留用于成长分析，账号页只展示当前状态。

        self.panorama_score_var = tk.StringVar(value="等待账号资料")
        self.panorama_completeness_var = tk.StringVar(value="等待账号资料")

        health = ttk.LabelFrame(self.panorama_content, text="资料完整度概览（不代表账号价值）", padding=8)
        self.panorama_health_frame = health
        health.pack(fill="x", pady=(8, 0))
        self.panorama_health_cards: dict[str, dict[str, Any]] = {}
        for index, (key, title) in enumerate(
            (("人物", "人物"), ("装备", "装备"), ("宝宝", "宝宝"), ("修炼", "修炼"), ("资源", "资源"))
        ):
            card = tk.Frame(health, background="#f5f5f5", bd=1, relief="solid")
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 6 if index < 4 else 0))
            title_label = tk.Label(
                card, text=title, background="#f5f5f5", font=("Microsoft YaHei UI", 9)
            )
            title_label.pack(pady=(7, 1))
            value_var = tk.StringVar(value="缺失")
            value_label = tk.Label(
                card,
                textvariable=value_var,
                background="#f5f5f5",
                font=("Microsoft YaHei UI", 14, "bold"),
            )
            value_label.pack(pady=(0, 7))
            self.panorama_health_cards[key] = {
                "frame": card,
                "title": title_label,
                "value": value_label,
                "variable": value_var,
            }
            health.columnconfigure(index, weight=1, uniform="health_card")

        self.panorama_ai_frame = ttk.LabelFrame(
            self.panorama_content, text="AI当前判断", padding=10
        )
        self.panorama_ai_frame.pack(fill="x", pady=(8, 0))
        self.panorama_ai_summary_var = tk.StringVar(value="等待账号资料")
        self.panorama_ai_summary_tree = ttk.Treeview(
            self.panorama_ai_frame,
            columns=("item", "content"), show="headings", height=8,
        )
        self.panorama_ai_summary_tree.heading("item", text="判断项目")
        self.panorama_ai_summary_tree.heading("content", text="当前结论")
        self.panorama_ai_summary_tree.column("item", width=120, minwidth=90, stretch=False)
        self.panorama_ai_summary_tree.column("content", width=760, minwidth=300, stretch=True)
        self.panorama_ai_summary_tree.pack(side="left", fill="x", expand=True)
        self.panorama_ai_summary_var.trace_add(
            "write", lambda *_args: self._populate_panorama_key_value_tree(
                self.panorama_ai_summary_tree, self.panorama_ai_summary_var.get()
            )
        )
        ttk.Button(
            self.panorama_ai_frame,
            text="查看详细分析",
            command=lambda: self._focus_panorama_section("ai"),
        ).pack(side="right", padx=(10, 0))

        self.panorama_growth_advice_frame = ttk.LabelFrame(
            self.panorama_content, text="个人成长路线", padding=10
        )
        self.panorama_growth_advice_frame.pack(fill="x", pady=(8, 0))
        self.panorama_growth_advice_var = tk.StringVar(value="等待账号资料")
        self.panorama_growth_advice_tree = self._create_structured_text_table(
            self.panorama_growth_advice_frame,
            self.panorama_growth_advice_var,
            height=8,
            item_heading="成长项目",
            content_heading="当前状态 / 建议",
            item_width=150,
            content_width=800,
            content_chars=50,
        )
        growth_buttons = ttk.Frame(self.panorama_growth_advice_frame)
        growth_buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(
            growth_buttons, text="继续问AI",
            command=self._ask_current_account_growth_question,
        ).pack(side="left")
        ttk.Button(
            growth_buttons, text="查看培养依据",
            command=self._show_account_growth_evidence,
        ).pack(side="left", padx=(8, 0))

        priority_preview = ttk.Frame(self.panorama_content)
        self.panorama_priority_preview_frame = priority_preview
        # Compatibility variables below are still used by exports and older
        # integrations, but the visible account page already shows the same
        # information in its structured tables.  Do not render this duplicate
        # preview block or it pushes the useful AI judgement below the screen.
        self.panorama_character_quick_var = tk.StringVar(value="等待人物属性")
        self.panorama_equipment_quick_var = tk.StringVar(value="等待装备资料")
        self.panorama_pet_quick_var = tk.StringVar(value="等待宝宝资料")
        self.panorama_quick_tree = ttk.Treeview(
            priority_preview,
            columns=("category", "content"), show="headings", height=8,
        )
        self.panorama_quick_tree.heading("category", text="资料分类")
        self.panorama_quick_tree.heading("content", text="最新确认摘要")
        self.panorama_quick_tree.column("category", width=130, minwidth=100, stretch=False)
        self.panorama_quick_tree.column("content", width=820, minwidth=320, stretch=True)
        self.panorama_quick_tree.pack(fill="x", expand=True)
        for title, variable in (
            ("人物核心属性", self.panorama_character_quick_var),
            ("当前装备摘要", self.panorama_equipment_quick_var),
            ("宝宝摘要", self.panorama_pet_quick_var),
        ):
            variable.trace_add(
                "write", lambda *_args, t=title, v=variable: self._refresh_panorama_quick_row(t, v.get())
            )

        self.panorama_section_vars: dict[str, tk.StringVar] = {}
        for key in (
            "basic", "character", "equipment", "pets", "resources", "investment",
            "artifacts", "changes", "ai", "combat_assets", "loadouts", "shared_assets", "linked_materials",
        ):
            self.panorama_section_vars[key] = tk.StringVar(value="等待账号资料")
        self.panorama_pet_only_var = tk.StringVar(value="等待账号资料")
        self.panorama_pet_equipment_only_var = tk.StringVar(value="等待账号资料")
        self.panorama_cultivation_only_var = tk.StringVar(value="等待账号资料")
        self.panorama_resources_only_var = tk.StringVar(value="等待账号资料")
        self.panorama_section_frames: dict[str, ttk.Frame] = {}
        self.panorama_section_bodies: dict[str, ttk.Frame] = {}
        self.panorama_section_trees: dict[str, ttk.Treeview] = {}
        self.panorama_advisor_card_hosts: dict[str, ttk.Frame] = {}
        self.panorama_section_buttons: dict[str, ttk.Button] = {}
        self.panorama_section_titles: dict[str, str] = {}
        self.panorama_section_expanded: dict[str, bool] = {}
        detail_specs = (
            ("character", "人物属性", self.panorama_section_vars["character"]),
            ("equipment", "当前装备", self.panorama_section_vars["equipment"]),
            ("pets", "宝宝资料", self.panorama_pet_only_var),
            ("basic", "基础资料", self.panorama_section_vars["basic"]),
            ("pet_equipment", "宠物装备", self.panorama_pet_equipment_only_var),
            ("cultivation", "修炼", self.panorama_cultivation_only_var),
            ("resources", "游戏资源", self.panorama_resources_only_var),
            ("artifacts", "当前账号法宝与随身资产", self.panorama_section_vars["artifacts"]),
            ("investment", "投资记录", self.panorama_section_vars["investment"]),
            ("changes", "成长历史", self.panorama_section_vars["changes"]),
            ("ai", "AI详细分析", self.panorama_section_vars["ai"]),
            ("combat_assets", "完整战斗资产", self.panorama_section_vars["combat_assets"]),
            ("loadouts", "三套装备方案", self.panorama_section_vars["loadouts"]),
            ("shared_assets", "团队仓库资产", self.panorama_section_vars["shared_assets"]),
            ("linked_materials", "已导入资料状态", self.panorama_section_vars["linked_materials"]),
        )
        for key, title, variable in detail_specs:
            self._create_panorama_section(key, title, variable)

        # 页面层级固定为“团队概况 → 完整度 → AI判断 → 人物 → 装备 → 宝宝”。
        # 账号卡点击只更新后续详情，团队概况本身始终保持六账号全局视角。
        ordered_panorama_frames = (
            group_overview,
            health,
            self.panorama_ai_frame,
            self.panorama_section_frames["character"],
            self.panorama_section_frames["equipment"],
            self.panorama_section_frames["pets"],
            header,
            self.panorama_growth_advice_frame,
            self.panorama_section_frames["basic"],
            self.panorama_section_frames["pet_equipment"],
            self.panorama_section_frames["cultivation"],
            self.panorama_section_frames["resources"],
            self.panorama_section_frames["artifacts"],
            self.panorama_section_frames["investment"],
            self.panorama_section_frames["changes"],
            self.panorama_section_frames["ai"],
            self.panorama_section_frames["combat_assets"],
            self.panorama_section_frames["loadouts"],
            self.panorama_section_frames["shared_assets"],
            self.panorama_section_frames["linked_materials"],
        )
        for frame in ordered_panorama_frames:
            frame.pack_forget()
        for frame in ordered_panorama_frames:
            frame.pack(fill="x", pady=(8, 0))

        def resize_panorama_content(event: tk.Event[Any]) -> None:
            width = max(640, int(event.width))
            self.panorama_group_title_label.configure(wraplength=width - 34)
            self.panorama_group_roster_label.configure(wraplength=width - 34)
            self.panorama_role_label.configure(wraplength=max(220, int(width * 0.27)))
            for label in self.panorama_core_left_labels:
                label.configure(wraplength=max(220, int(width * 0.27)))
            for label in self.panorama_core_summary_labels:
                label.configure(wraplength=max(300, int(width * 0.47)))
            card_width = max(220, int((width - 42) / 3))
            for button in self.panorama_account_card_buttons.values():
                button.configure(wraplength=card_width - 24)

        self.panorama_content.bind("<Configure>", resize_panorama_content, add="+")

        self.panorama_edit_visible = False
        self.panorama_edit_hint_var = tk.StringVar(
            value="编辑后会生成新快照，不会覆盖历史版本。"
        )
        self.panorama_editor_frame = ttk.LabelFrame(
            self.panorama_content, text="当前页编辑与追加记录", padding=8
        )
        self._build_panorama_inline_editor(self.panorama_editor_frame)

        # 旧内部调用仍可取得完整文本，但不在日常页面展示技术编号。
        self.panorama_text = tk.Text(self.panorama_tab)
        self.panorama_version_map: dict[str, int] = {}
        self.panorama_current_data: dict[str, Any] | None = None

    def _on_panorama_mousewheel(self, event) -> str | None:
        if not hasattr(self, "panorama_tab") or not self.panorama_tab.winfo_ismapped():
            return None
        delta = int(getattr(event, "delta", 0))
        if delta:
            self.panorama_canvas.yview_scroll(-3 if delta > 0 else 3, "units")
            return "break"
        return None

    def _create_panorama_section(
        self, key: str, title: str, variable: tk.StringVar
    ) -> None:
        outer = ttk.LabelFrame(self.panorama_content, text=title, padding=10)
        outer.pack(fill="x", pady=(6, 0))
        body = ttk.Frame(outer)
        body.pack(fill="x")
        if key == "shared_assets":
            self.panorama_shared_assets_frame = outer
            # The structured shared-assets table is authoritative.  The old
            # summary variable remains available to exports but is no longer
            # repeated as a piled-up label above the same records.
        if key in {"character", "equipment", "pets"}:
            cards = ttk.Frame(body)
            cards.pack(fill="x")
            self.panorama_advisor_card_hosts[key] = cards
        else:
            table_wrap = ttk.Frame(body)
            table_wrap.pack(fill="x", expand=True)
            tree = ttk.Treeview(
                table_wrap, columns=("item", "content"), show="headings", height=8,
            )
            tree.heading("item", text="项目")
            tree.heading("content", text="已确认内容")
            tree.column("item", width=155, minwidth=100, stretch=False)
            tree.column("content", width=790, minwidth=320, stretch=True)
            yscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=tree.yview)
            controls = self._install_table_controls(
                table_wrap,
                tree,
                layout_key=f"account_section:{key}",
                weights=(0.20, 0.80),
                minimums=(110, 250),
            )
            tree.configure(yscrollcommand=yscroll.set)
            controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
            tree.grid(row=1, column=0, sticky="nsew")
            yscroll.grid(row=1, column=1, sticky="ns")
            table_wrap.columnconfigure(0, weight=1)
            table_wrap.rowconfigure(1, weight=1)
            self.panorama_section_trees[key] = tree
            variable.trace_add(
                "write", lambda *_args, target=tree, value=variable: self._populate_panorama_key_value_tree(
                    target, value.get()
                )
            )
        self.panorama_section_frames[key] = outer
        self.panorama_section_bodies[key] = body
        self.panorama_section_titles[key] = title
        self.panorama_section_expanded[key] = True

    @staticmethod
    def _panorama_table_rows(text: str) -> list[tuple[str, str]]:
        rows: list[tuple[str, str]] = []
        current_heading = "资料"
        for raw_line in str(text or "").splitlines():
            line = raw_line.strip().lstrip("•").strip()
            if not line:
                continue
            if line.startswith("【") and "】" in line:
                heading, remainder = line[1:].split("】", 1)
                current_heading = heading.strip() or current_heading
                if remainder.strip():
                    rows.append((current_heading, remainder.strip()))
                continue
            delimiter = "：" if "：" in line else (":" if ":" in line else "")
            if delimiter:
                label, content = line.split(delimiter, 1)
                label = label.strip()
                if 0 < len(label) <= 24:
                    rows.append((label, content.strip() or "未记录"))
                    continue
            rows.append((current_heading, line))
        return rows or [("状态", "暂无已确认资料")]

    def _install_table_controls(
        self,
        parent: tk.Misc,
        tree: ttk.Treeview,
        *,
        layout_key: str,
        weights: Sequence[float],
        minimums: Sequence[int],
    ) -> ttk.Frame:
        """Give a table responsive columns, fixed headers and user locking.

        A horizontal scrollbar stays hidden while all columns fit.  As soon as
        a manual drag makes the combined columns wider than the visible table,
        it appears below the table and exposes the otherwise clipped cells.
        """

        columns = tuple(str(column) for column in tree.cget("columns"))
        normalized_weights = tuple(float(value) for value in weights)
        min_widths = tuple(max(42, int(value)) for value in minimums)
        saved_layouts = self._ui_preferences.setdefault("table_layouts", {})
        saved = dict(saved_layouts.get(layout_key) or {}) if isinstance(saved_layouts, dict) else {}
        locked = bool(saved.get("locked"))
        manual_widths = bool(saved.get("manual_widths"))
        saved_widths = [int(value) for value in saved.get("widths") or []]
        legacy_row_lines = max(1, min(5, int(saved.get("row_lines") or 1)))
        row_height = max(
            24,
            min(120, int(saved.get("row_height") or (11 + 18 * legacy_row_lines))),
        )
        style_name = f"Readable{id(tree)}.Treeview"
        self.ui_style.configure(
            style_name,
            rowheight=_scaled_ui_metric(row_height, self._ui_dpi_scale),
        )
        tree.configure(style=style_name)
        tree.tag_configure("urgent", foreground="#c62828")
        setattr(tree, "_mh_table_layout_key", layout_key)
        setattr(tree, "_mh_table_locked", locked)
        setattr(tree, "_mh_table_manual_widths", manual_widths)
        setattr(tree, "_mh_table_separator_drag", False)
        setattr(tree, "_mh_table_row_height", row_height)
        setattr(tree, "_mh_table_style", style_name)

        controls = ttk.Frame(parent)
        controls.columnconfigure(0, weight=1)
        ttk.Label(
            controls,
            text="拖动表头分隔线可调列宽；内容超宽时底部自动显示横向滑条；锁定后不能拖动",
            foreground="#5b6570",
        ).grid(row=0, column=0, sticky="w")
        actions = ttk.Frame(controls)
        actions.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        actions.columnconfigure(0, weight=1)
        row_height_buttons = ttk.Frame(actions)
        row_height_buttons.grid(row=0, column=0, sticky="w")
        row_height_var = tk.StringVar(value=str(row_height))
        ttk.Label(row_height_buttons, text="行高").pack(side="left")
        row_height_input = ttk.Spinbox(
            row_height_buttons,
            from_=24,
            to=120,
            increment=1,
            width=5,
            textvariable=row_height_var,
        )
        row_height_input.pack(side="left", padx=(4, 4))
        apply_row_height_button = ttk.Button(row_height_buttons, text="应用行高")
        apply_row_height_button.pack(side="left")
        column_buttons = ttk.Frame(actions)
        column_buttons.grid(row=1, column=0, sticky="e", pady=(3, 0))
        auto_button = ttk.Button(column_buttons, text="自动列宽")
        auto_button.pack(side="left", padx=(0, 6))
        lock_button = ttk.Button(
            column_buttons, text="解除列宽锁定" if locked else "锁定列宽"
        )
        lock_button.pack(side="left")

        horizontal_scroll = ttk.Scrollbar(
            parent,
            orient="horizontal",
            command=tree.xview,
        )
        horizontal_visible = False
        horizontal_manager = ""
        horizontal_after_id: str | None = None

        def hide_horizontal_scrollbar() -> None:
            nonlocal horizontal_visible, horizontal_manager
            if horizontal_manager == "grid":
                horizontal_scroll.grid_remove()
            elif horizontal_manager == "pack":
                horizontal_scroll.pack_forget()
            horizontal_manager = ""
            horizontal_visible = False

        def update_horizontal_visibility(
            first: float | str | None = None,
            last: float | str | None = None,
        ) -> None:
            nonlocal horizontal_visible, horizontal_manager
            if not tree.winfo_exists() or not horizontal_scroll.winfo_exists():
                return
            try:
                if first is None or last is None:
                    first, last = tree.xview()
                first_value = float(first)
                last_value = float(last)
            except (TypeError, ValueError, tk.TclError):
                return
            overflow = first_value > 0.0001 or last_value < 0.9999
            if overflow and not horizontal_visible:
                # Most current tables use ``grid`` inside a small table host,
                # while a few legacy pages still place the Treeview with
                # ``pack``.  Mixing both managers in one parent raises a Tcl
                # callback error and leaves the requested scrollbar missing.
                # Follow the table's real manager so every existing page gets
                # the same overflow behaviour without forcing a page rewrite.
                tree_manager = str(tree.winfo_manager() or "")
                if tree_manager == "grid":
                    grid_info = tree.grid_info()
                    horizontal_scroll.grid(
                        row=int(grid_info.get("row", 1)) + 1,
                        column=int(grid_info.get("column", 0)),
                        columnspan=int(grid_info.get("columnspan", 1)),
                        sticky="ew",
                        pady=(2, 0),
                    )
                    horizontal_manager = "grid"
                elif tree_manager == "pack":
                    horizontal_scroll.pack(
                        side="bottom",
                        fill="x",
                        before=tree,
                        pady=(2, 0),
                    )
                    horizontal_manager = "pack"
                else:
                    # The first callback can run before the caller has placed
                    # the table.  Its later Configure event will retry.
                    return
                horizontal_visible = True
            elif not overflow and horizontal_visible:
                hide_horizontal_scrollbar()

        def sync_horizontal_scroll(first: str, last: str) -> None:
            horizontal_scroll.set(first, last)
            update_horizontal_visibility(first, last)

        def schedule_horizontal_update(delay_ms: int = 0) -> None:
            nonlocal horizontal_after_id
            if horizontal_after_id:
                try:
                    tree.after_cancel(horizontal_after_id)
                except tk.TclError:
                    pass
                horizontal_after_id = None

            token = ""

            def run() -> None:
                nonlocal horizontal_after_id
                if horizontal_after_id == token:
                    horizontal_after_id = None
                if tree.winfo_exists():
                    update_horizontal_visibility()

            token = (
                tree.after(max(1, int(delay_ms)), run)
                if delay_ms > 0
                else tree.after_idle(run)
            )
            horizontal_after_id = token

        def cancel_horizontal_update(event: tk.Event[Any]) -> None:
            nonlocal horizontal_after_id
            if event.widget is not tree or not horizontal_after_id:
                return
            try:
                tree.after_cancel(horizontal_after_id)
            except tk.TclError:
                pass
            horizontal_after_id = None

        tree.configure(xscrollcommand=sync_horizontal_scroll)
        setattr(tree, "_mh_horizontal_scrollbar", horizontal_scroll)
        setattr(tree, "_mh_update_horizontal_scrollbar", update_horizontal_visibility)

        def save() -> None:
            saved_layouts[layout_key] = {
                "locked": bool(getattr(tree, "_mh_table_locked", False)),
                "manual_widths": bool(
                    getattr(tree, "_mh_table_manual_widths", False)
                ),
                "widths": [int(tree.column(column, "width")) for column in columns],
                "row_height": int(getattr(tree, "_mh_table_row_height", 29)),
            }
            self._save_ui_preferences()

        def fit() -> None:
            if not tree.winfo_exists():
                return
            if bool(getattr(tree, "_mh_table_locked", False)) or bool(
                getattr(tree, "_mh_table_manual_widths", False)
            ):
                return
            available = max(sum(min_widths), int(tree.winfo_width() or parent.winfo_width() or 900) - 8)
            total_weight = sum(normalized_weights) or float(len(columns) or 1)
            widths = [max(min_widths[index], int(available * normalized_weights[index] / total_weight))
                      for index in range(len(columns))]
            overflow = sum(widths) - available
            while overflow > 0:
                changed = False
                for index in reversed(range(len(widths))):
                    room = widths[index] - min_widths[index]
                    if room <= 0:
                        continue
                    reduction = min(room, overflow)
                    widths[index] -= reduction
                    overflow -= reduction
                    changed = True
                    if overflow <= 0:
                        break
                if not changed:
                    break
            for column, width, minimum in zip(columns, widths, min_widths):
                tree.column(column, width=width, minwidth=minimum, stretch=True)
            schedule_horizontal_update()

        def auto_fit() -> None:
            setattr(tree, "_mh_table_locked", False)
            setattr(tree, "_mh_table_manual_widths", False)
            lock_button.configure(text="锁定列宽")
            for column in columns:
                tree.column(column, stretch=True)
            fit()
            # Reset a previous rightward viewport immediately.  Tk may keep
            # reporting the pre-fit xview fractions until the next paint,
            # otherwise a now-unneeded scrollbar remains visible.
            tree.xview_moveto(0.0)
            hide_horizontal_scrollbar()
            save()
            schedule_horizontal_update(80)

        def toggle_lock() -> None:
            new_value = not bool(getattr(tree, "_mh_table_locked", False))
            setattr(tree, "_mh_table_locked", new_value)
            lock_button.configure(text="解除列宽锁定" if new_value else "锁定列宽")
            for column in columns:
                tree.column(
                    column,
                    stretch=(
                        not new_value
                        and not bool(getattr(tree, "_mh_table_manual_widths", False))
                    ),
                )
            save()
            schedule_horizontal_update()

        def apply_row_height() -> None:
            try:
                new_height = int(str(row_height_var.get()).strip())
            except (TypeError, ValueError):
                new_height = int(getattr(tree, "_mh_table_row_height", 29))
            new_height = max(24, min(120, new_height))
            row_height_var.set(str(new_height))
            setattr(tree, "_mh_table_row_height", new_height)
            self.ui_style.configure(
                style_name,
                rowheight=_scaled_ui_metric(new_height, self._ui_dpi_scale),
            )
            save()

        auto_button.configure(command=auto_fit)
        apply_row_height_button.configure(command=apply_row_height)
        lock_button.configure(command=toggle_lock)
        if (locked or manual_widths) and len(saved_widths) == len(columns):
            for column, width, minimum in zip(columns, saved_widths, min_widths):
                tree.column(
                    column,
                    width=max(minimum, width),
                    minwidth=minimum,
                    stretch=False,
                )
        else:
            self.after_idle(fit)

        def separator_press(event: tk.Event[Any]) -> str | None:
            try:
                is_separator = tree.identify_region(event.x, event.y) == "separator"
            except tk.TclError:
                return None
            if not is_separator:
                return None
            if bool(getattr(tree, "_mh_table_locked", False)):
                return "break"
            # Disable responsive auto-fit before Tk starts changing the
            # separator. Otherwise Configure immediately restores the old
            # calculated width and the line appears to spring back.
            setattr(tree, "_mh_table_manual_widths", True)
            setattr(tree, "_mh_table_separator_drag", True)
            for column in columns:
                tree.column(column, stretch=False)
            return None

        def prevent_locked_separator_drag(event: tk.Event[Any]) -> str | None:
            if bool(getattr(tree, "_mh_table_locked", False)):
                try:
                    if tree.identify_region(event.x, event.y) == "separator":
                        return "break"
                except tk.TclError:
                    return None
            return None

        def finish_separator_drag(_event: tk.Event[Any]) -> None:
            if bool(getattr(tree, "_mh_table_separator_drag", False)):
                setattr(tree, "_mh_table_separator_drag", False)
                save()
                schedule_horizontal_update()

        def on_tree_configure(_event: tk.Event[Any]) -> None:
            fit()
            schedule_horizontal_update()

        tree.bind(
            "<Configure>",
            on_tree_configure,
            add="+",
        )
        tree.bind("<Button-1>", separator_press, add="+")
        tree.bind("<B1-Motion>", prevent_locked_separator_drag, add="+")
        tree.bind("<ButtonRelease-1>", finish_separator_drag, add="+")
        tree.bind("<Destroy>", cancel_horizontal_update, add="+")
        setattr(tree, "_mh_row_height_var", row_height_var)
        setattr(tree, "_mh_apply_row_height", apply_row_height)
        setattr(tree, "_mh_toggle_column_lock", toggle_lock)
        setattr(tree, "_mh_separator_guard", prevent_locked_separator_drag)
        setattr(tree, "_mh_separator_press", separator_press)
        setattr(tree, "_mh_separator_release", finish_separator_drag)
        setattr(tree, "_mh_auto_column_width", auto_fit)
        schedule_horizontal_update()
        return controls

    def _create_structured_text_table(
        self,
        parent: tk.Misc,
        variable: tk.StringVar,
        *,
        height: int = 8,
        item_heading: str = "项目",
        content_heading: str = "内容",
        item_width: int = 120,
        content_width: int = 560,
        content_chars: int = 46,
    ) -> ttk.Treeview:
        """Replace a piled-up structured text block with a readable table."""

        table_wrap = ttk.Frame(parent)
        table_wrap.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            table_wrap,
            columns=("item", "content"),
            show="headings",
            height=max(8, int(height)),
        )
        tree.heading("item", text=item_heading)
        tree.heading("content", text=content_heading)
        tree.column(
            "item", width=max(70, int(item_width)), minwidth=65,
            stretch=False, anchor="w",
        )
        tree.column(
            "content", width=max(120, int(content_width)), minwidth=120,
            stretch=True, anchor="w",
        )
        setattr(tree, "_mh_wrap_widths", (max(8, int(item_width) // 11), max(12, int(content_chars))))
        yscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=tree.yview)
        controls = self._install_table_controls(
            table_wrap,
            tree,
            layout_key=f"two_column:{item_heading}:{content_heading}",
            weights=(0.24, 0.76),
            minimums=(80, 180),
        )
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        tree.configure(yscrollcommand=yscroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        table_wrap.columnconfigure(0, weight=1)
        table_wrap.rowconfigure(1, weight=1)
        variable.trace_add(
            "write",
            lambda *_args, target=tree, value=variable: self._populate_panorama_key_value_tree(
                target, value.get()
            ),
        )
        self._populate_panorama_key_value_tree(tree, variable.get())
        return tree

    def _create_variable_mapping_table(
        self,
        parent: tk.Misc,
        rows: Sequence[tuple[str, tk.StringVar]],
        *,
        height: int,
        item_heading: str,
        content_heading: str,
        item_width: int,
        content_width: int,
        content_chars: int,
    ) -> ttk.Treeview:
        """Render a fixed set of named UI values as a live two-column table."""

        table_wrap = ttk.Frame(parent)
        table_wrap.pack(fill="both", expand=True)
        tree = ttk.Treeview(
            table_wrap,
            columns=("item", "content"),
            show="headings",
            height=max(8, int(height)),
        )
        tree.heading("item", text=item_heading)
        tree.heading("content", text=content_heading)
        tree.column("item", width=max(80, item_width), minwidth=70, stretch=False)
        tree.column("content", width=max(180, content_width), minwidth=160, stretch=True)
        yscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=tree.yview)
        controls = self._install_table_controls(
            table_wrap,
            tree,
            layout_key=f"mapping:{item_heading}:{content_heading}",
            weights=(0.24, 0.76),
            minimums=(80, 180),
        )
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        tree.configure(yscrollcommand=yscroll.set)
        tree.grid(row=1, column=0, sticky="nsew")
        yscroll.grid(row=1, column=1, sticky="ns")
        table_wrap.columnconfigure(0, weight=1)
        table_wrap.rowconfigure(1, weight=1)

        def refresh(*_args: Any) -> None:
            if not tree.winfo_exists():
                return
            for item_id in tree.get_children():
                tree.delete(item_id)
            for label, variable in rows:
                value = str(variable.get() or "未记录")
                # The variable may already include its own label for legacy
                # exports.  Strip only the exact repeated prefix in the table.
                for separator in ("：", ":"):
                    prefix = f"{label}{separator}"
                    if value.startswith(prefix):
                        value = value[len(prefix):].strip() or "未记录"
                        break
                self._insert_wrapped_tree_row(
                    tree,
                    (label, value),
                    (max(8, item_width // 11), max(12, content_chars)),
                )

        for _label, variable in rows:
            variable.trace_add("write", refresh)
        refresh()
        return tree

    def _populate_panorama_key_value_tree(self, tree: ttk.Treeview, text: str) -> None:
        if not tree.winfo_exists():
            return
        for item_id in tree.get_children():
            tree.delete(item_id)
        widths = tuple(getattr(tree, "_mh_wrap_widths", (16, 52)))
        for label, content in self._panorama_table_rows(text):
            self._insert_wrapped_tree_row(tree, (label, content), widths)

    def _refresh_panorama_core_table(self) -> None:
        tree = getattr(self, "panorama_core_tree", None)
        if tree is None or not tree.winfo_exists():
            return
        for item_id in tree.get_children():
            tree.delete(item_id)
        labels = (
            ("账号角色", "role"),
            ("身份", "identity"),
            ("团队定位", "position"),
            ("当前价值", "value"),
            ("资料评分", "score"),
            ("核心问题", "problem"),
            ("下一步", "next"),
            ("当前目标", "goal"),
        )
        for label, key in labels:
            self._insert_wrapped_tree_row(
                tree,
                (label, self.panorama_header_vars[key].get() or "未填写"),
                (14, 58),
            )

    def _refresh_panorama_quick_row(self, title: str, content: str) -> None:
        if not hasattr(self, "panorama_quick_tree"):
            return
        row_id = "quick_" + str({
            "人物核心属性": 1, "当前装备摘要": 2, "宝宝摘要": 3,
        }.get(title, len(self.panorama_quick_tree.get_children()) + 1))
        values = wrap_table_values(
            (title, "；".join(part.strip() for part in str(content or "").splitlines() if part.strip())),
            (16, 72),
        )[0]
        if self.panorama_quick_tree.exists(row_id):
            self.panorama_quick_tree.item(row_id, values=values)
        else:
            self._insert_wrapped_tree_row(
                self.panorama_quick_tree, values, (16, 72), iid=row_id
            )

    @staticmethod
    def _known_numeric_field_count(
        item: dict[str, Any], fields: tuple[str, ...]
    ) -> tuple[int, list[str]]:
        missing = [field for field in fields if item.get(field) in (None, "")]
        return len(fields) - len(missing), missing

    def _clear_panorama_card_hosts(self) -> None:
        for host in getattr(self, "panorama_advisor_card_hosts", {}).values():
            for child in host.winfo_children():
                child.destroy()

    def _render_panorama_advisor_cards(self, data: dict[str, Any]) -> None:
        self._clear_panorama_card_hosts()
        snapshot = data.get("snapshot") or {}
        account = data.get("account") or {}
        completeness = data.get("completeness") or {}
        character = snapshot.get("character") or {}
        identity = snapshot.get("identity") or {}
        diagnostic = diagnose_account(account, snapshot)
        def make_table(
            host: ttk.Frame,
            columns: tuple[tuple[str, str, int, bool], ...],
            height: int,
        ) -> ttk.Treeview:
            table_wrap = ttk.Frame(host)
            table_wrap.pack(fill="x", expand=True)
            keys = tuple(column[0] for column in columns)
            tree = ttk.Treeview(
                table_wrap,
                columns=keys,
                show="headings",
                height=max(8, int(height)),
            )
            for key, title, width, stretch in columns:
                tree.heading(key, text=title)
                tree.column(key, width=width, minwidth=max(70, min(width, 120)), stretch=stretch)
            yscroll = ttk.Scrollbar(table_wrap, orient="vertical", command=tree.yview)
            layout_name = "account_card:" + ":".join(column[0] for column in columns)
            controls = self._install_table_controls(
                table_wrap,
                tree,
                layout_key=layout_name,
                weights=tuple(max(0.5, float(column[2])) for column in columns),
                minimums=tuple(max(58, min(int(column[2]), 115)) for column in columns),
            )
            tree.configure(yscrollcommand=yscroll.set)
            controls.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
            tree.grid(row=1, column=0, sticky="nsew")
            yscroll.grid(row=1, column=1, sticky="ns")
            table_wrap.columnconfigure(0, weight=1)
            table_wrap.rowconfigure(1, weight=1)
            setattr(
                tree,
                "_mh_wrap_widths",
                tuple(max(6, int(column[2]) // 11) for column in columns),
            )
            return tree

        character_host = self.panorama_advisor_card_hosts.get("character")
        if character_host is not None:
            # 人物档案和核心数字属性统一按行展示，避免多张文字卡片挤在一起。
            tree = make_table(
                character_host,
                (
                    ("category", "分类", 110, False),
                    ("field", "字段", 130, False),
                    ("value", "当前确认值", 220, True),
                    ("state", "资料状态", 150, False),
                ),
                12,
            )
            cultivation = snapshot.get("cultivation") or {}
            person = diagnostic.get("person") or {}
            missing_fields = set(person.get("missing_fields") or [])
            character_rows = (
                ("人物档案", "角色造型", identity.get("character_role")),
                ("人物档案", "等级", character.get("level")),
                ("人物档案", "门派", account.get("sect") or identity.get("sect")),
                ("人物面板", "气血", character.get("hp")),
                ("人物面板", "魔法", character.get("mp")),
                ("人物面板", "伤害", character.get("damage")),
                ("人物面板", "法伤", character.get("spell_damage")),
                ("人物面板", "防御", character.get("defense")),
                ("人物面板", "法防", character.get("spell_defense")),
                ("人物面板", "速度", character.get("speed")),
                ("五维属性", "力量", character.get("strength")),
                ("五维属性", "魔力", character.get("magic")),
                ("五维属性", "体质", character.get("constitution")),
                ("五维属性", "耐力", character.get("endurance")),
                ("五维属性", "敏捷", character.get("agility")),
                ("技能修炼", "门派技能", cultivation.get("school_skill_summary")),
                ("技能修炼", "人物攻修", cultivation.get("attack_cultivation")),
                ("技能修炼", "人物法修", cultivation.get("spell_cultivation")),
                ("技能修炼", "人物防修", cultivation.get("defense_cultivation")),
                ("技能修炼", "人物抗法修炼", cultivation.get("resistance_cultivation")),
            )
            label_to_field = {
                "等级": "level", "气血": "hp", "魔法": "mp", "伤害": "damage",
                "法伤": "spell_damage", "防御": "defense", "法防": "spell_defense", "速度": "speed",
                "力量": "strength", "魔力": "magic", "体质": "constitution",
                "耐力": "endurance", "敏捷": "agility",
            }
            for category, field, value in character_rows:
                raw_missing = label_to_field.get(field) in missing_fields
                display = self._panorama_value(value)
                self._insert_wrapped_tree_row(tree, (
                    category, field, display,
                    "缺失，等待补充" if raw_missing or display == "未记录" else "已确认",
                ), getattr(tree, "_mh_wrap_widths"))

        equipment_host = self.panorama_advisor_card_hosts.get("equipment")
        equipment = list(snapshot.get("equipment") or [])
        if equipment_host is not None:
            tree = make_table(
                equipment_host,
                (
                    ("slot", "部位", 95, False), ("name", "名称", 145, False),
                    ("level", "等级", 65, False), ("numeric", "基础数字属性", 230, True),
                    ("calculated", "计算后属性", 220, True),
                    ("basis", "计算依据", 250, True),
                    ("gem", "宝石", 150, True), ("rune", "符石 / 开孔", 180, True),
                    ("special", "特技 / 特效 / 套装", 230, True),
                    ("state", "当前状态", 120, False), ("evaluation", "AI评价", 260, True),
                ),
                max(8, min(12, len(equipment) or 8)),
            )
            numeric_fields = (
                "hit", "damage_stat", "defense_stat", "hp_stat", "mp_stat",
                "spirit_stat", "speed_stat", "spell_damage_stat",
            )
            if not equipment:
                self._insert_wrapped_tree_row(tree, (
                    "—", "未记录人物装备", "—", "—", "—", "—",
                    "—", "—", "—", "资料缺失", "不作推测",
                ), getattr(tree, "_mh_wrap_widths"))
            for item in equipment:
                known, _missing = self._known_numeric_field_count(item, numeric_fields)
                calculated = self.equipment_effect_calculator.calculate_item(
                    item, character=character, account=account
                )
                total_text = format_contributions(
                    calculated.get("total_contributions") or {}
                )
                if calculated.get("weapon_total_damage") is not None:
                    total_text += f"；武器总伤{calculated['weapon_total_damage']}"
                formula_text = "；".join(
                    f"{row.get('formula_name')}：{row.get('calculation')}"
                    for row in calculated.get("formula_calculations") or []
                ) or "无需额外公式"
                conditional_text = "；".join(
                    f"{row.get('formula_name')}：{row.get('calculation')}（{row.get('condition')}）"
                    for row in calculated.get("conditional_calculations") or []
                )
                if conditional_text:
                    formula_text += "；条件效果：" + conditional_text
                if calculated.get("warnings"):
                    formula_text += "；说明：" + "、".join(calculated["warnings"])
                evaluation = (
                    f"已记录{known}项数字，可参与跨账号比较"
                    if known >= 1 else "缺少数字属性，暂不评价"
                )
                self._insert_wrapped_tree_row(tree, (
                    item.get("slot") or "未分部位",
                    item.get("item_name") or "名称未记录",
                    self._panorama_value(item.get("item_level")),
                    format_equipment_numeric(item),
                    total_text,
                    formula_text,
                    f"{item.get('gem_type') or item.get('gem_summary') or '未记录'} / {self._panorama_value(item.get('gem_level'))}级",
                    f"{item.get('rune_combination') or '未记录'} / {self._panorama_value(item.get('rune_socket_count'))}孔",
                    " / ".join(str(value or "无记录") for value in (
                        item.get("special_effects"), item.get("set_effect"), item.get("special_traits"),
                    )),
                    "当前穿戴（最新确认状态）", evaluation,
                ), getattr(tree, "_mh_wrap_widths"))

        pet_host = self.panorama_advisor_card_hosts.get("pets")
        pets = list(snapshot.get("pets") or [])
        pet_equipment = list(snapshot.get("pet_equipment") or [])
        if pet_host is not None:
            tree = make_table(
                pet_host,
                (
                    ("name", "宝宝名称", 140, False), ("level", "等级 / 类型", 125, False),
                    ("growth", "成长", 90, False), ("qualification", "资质", 260, True),
                    ("skills", "技能", 260, True), ("equipment", "宝宝装备", 260, True),
                    ("purpose", "用途", 140, True), ("evaluation", "AI评价", 250, True),
                ),
                max(8, min(10, len(pets) or 8)),
            )
            if not pets:
                self._insert_wrapped_tree_row(
                    tree,
                    ("未记录宝宝", "—", "—", "—", "—", "—", "—", "不作推测"),
                    getattr(tree, "_mh_wrap_widths"),
                )
            for pet in pets:
                linked_equipment = [
                    item for item in pet_equipment
                    if not item.get("linked_pet_name") or item.get("linked_pet_name") == pet.get("pet_name")
                ]
                equipment_text = "；".join(
                    f"{item.get('item_name') or '宠装'}（{format_pet_equipment_numeric(item)}）"
                    for item in linked_equipment[:3]
                ) or "未记录"
                self._insert_wrapped_tree_row(tree, (
                    pet.get("pet_name") or "未命名",
                    f"{self._panorama_value(pet.get('pet_level'))} / {pet.get('pet_type') or '未记录'}",
                    self._panorama_value(pet.get("growth")), format_pet_numeric(pet),
                    pet.get("skill_names") or pet.get("skills_summary") or "未记录",
                    equipment_text, pet.get("purpose") or "未记录",
                    "按已确认成长、资质、技能和用途判断",
                ), getattr(tree, "_mh_wrap_widths"))

    def _toggle_panorama_section(self, key: str, expanded: bool | None = None) -> None:
        # V0.8账号投资面板取消折叠。保留此内部入口兼容旧调用，但不再隐藏模块。
        if key not in self.panorama_section_bodies:
            return
        body = self.panorama_section_bodies[key]
        if not body.winfo_manager():
            body.pack(fill="x")
        self.panorama_section_expanded[key] = True

    def _expand_all_panorama_sections(self) -> None:
        for key in self.panorama_section_expanded:
            self._toggle_panorama_section(key, True)
        self.update_idletasks()
        self._focus_panorama_section("basic")

    def _focus_panorama_section(self, key: str) -> None:
        if key not in self.panorama_section_frames:
            return
        self.update_idletasks()
        scroll_height = max(1, self.panorama_content.winfo_height())
        y_position = self.panorama_section_frames[key].winfo_y()
        self.panorama_canvas.yview_moveto(max(0.0, min(1.0, y_position / scroll_height)))

    def _update_panorama_health_cards(self, completeness: dict[str, Any] | None) -> None:
        sections = (completeness or {}).get("sections") or {}
        colors = {
            "high": ("#e8f5e9", "#1b5e20"),
            "medium": ("#fff8e1", "#8a5700"),
            "low": ("#fdecea", "#b42318"),
        }
        for key, widgets in self.panorama_health_cards.items():
            percent = int((sections.get(key) or {}).get("percent") or 0)
            level = "high" if percent >= 80 else ("medium" if percent >= 50 else "low")
            background, foreground = colors[level]
            widgets["variable"].set(f"{percent}%" if percent else "缺失")
            widgets["frame"].configure(background=background)
            widgets["title"].configure(background=background, foreground=foreground)
            widgets["value"].configure(background=background, foreground=foreground)

    def _build_panorama_inline_editor(self, parent: ttk.Frame) -> None:
        notebook = ttk.Notebook(parent)
        notebook.pack(fill="both", expand=True)
        character_page = ttk.Frame(notebook, padding=8)
        equipment_page = ttk.Frame(notebook, padding=8)
        pet_page = ttk.Frame(notebook, padding=8)
        pet_equipment_page = ttk.Frame(notebook, padding=8)
        cultivation_page = ttk.Frame(notebook, padding=8)
        records_page = ttk.Frame(notebook, padding=0)
        for frame, title in (
            (character_page, "人物属性"),
            (equipment_page, "装备"),
            (pet_page, "宝宝"),
            (pet_equipment_page, "宠装"),
            (cultivation_page, "修炼资源"),
            (records_page, "价值与投资效果"),
        ):
            notebook.add(frame, text=title)

        identity_frame = ttk.LabelFrame(character_page, text="角色造型与装备兼容", padding=6)
        identity_frame.grid(row=0, column=0, columnspan=8, sticky="ew", pady=(0, 7))
        self.panorama_identity_edit_vars = {
            "character_role": tk.StringVar(),
            "gender": tk.StringVar(),
            "race": tk.StringVar(),
            "weapon_type": tk.StringVar(),
            "team_duty": tk.StringVar(),
        }
        role_rows = self.game_rule_repository.list_character_equipment_rules()
        self.panorama_role_profile_map = {
            str(item["role_name"]): dict(item) for item in role_rows
        }
        ttk.Label(identity_frame, text="角色造型").grid(row=0, column=0, sticky="e", padx=(0, 5))
        role_combo = ttk.Combobox(
            identity_frame,
            textvariable=self.panorama_identity_edit_vars["character_role"],
            values=tuple(self.panorama_role_profile_map),
            state="readonly",
            width=16,
        )
        role_combo.grid(row=0, column=1, sticky="w", padx=(0, 12))
        role_combo.bind("<<ComboboxSelected>>", self._on_panorama_character_role_selected)
        ttk.Label(identity_frame, text="性别").grid(row=0, column=2, sticky="e", padx=(0, 5))
        ttk.Label(identity_frame, textvariable=self.panorama_identity_edit_vars["gender"]).grid(
            row=0, column=3, sticky="w", padx=(0, 12)
        )
        ttk.Label(identity_frame, text="种族").grid(row=0, column=4, sticky="e", padx=(0, 5))
        ttk.Label(identity_frame, textvariable=self.panorama_identity_edit_vars["race"]).grid(
            row=0, column=5, sticky="w"
        )
        ttk.Label(identity_frame, text="当前武器类型").grid(
            row=1, column=0, sticky="e", padx=(0, 5), pady=(5, 0)
        )
        self.panorama_weapon_type_combo = ttk.Combobox(
            identity_frame,
            textvariable=self.panorama_identity_edit_vars["weapon_type"],
            values=(),
            state="readonly",
            width=12,
        )
        self.panorama_weapon_type_combo.grid(row=1, column=1, sticky="w", padx=(0, 12), pady=(5, 0))
        ttk.Label(identity_frame, text="团队职责").grid(
            row=1, column=2, sticky="e", padx=(0, 5), pady=(5, 0)
        )
        ttk.Combobox(
            identity_frame,
            textvariable=self.panorama_identity_edit_vars["team_duty"],
            values=("队长", "输出", "辅助", "治疗", "封系", "控场", "后勤/摆摊"),
            state="readonly",
            width=12,
        ).grid(row=1, column=3, sticky="w", padx=(0, 12), pady=(5, 0))
        self.panorama_role_confirmation_var = tk.StringVar(value="尚未确认角色造型")
        ttk.Label(
            identity_frame,
            textvariable=self.panorama_role_confirmation_var,
            foreground="#1f6d42",
        ).grid(row=2, column=0, columnspan=6, sticky="w", pady=(5, 0))

        character_fields = (
            ("level", "等级"), ("hp", "气血"), ("mp", "魔法"),
            ("damage", "伤害"), ("spell_damage", "法伤"), ("defense", "防御"),
            ("speed", "速度"), ("strength", "力量"), ("magic", "魔力"),
            ("constitution", "体质"), ("endurance", "耐力"), ("agility", "敏捷"),
        )
        self.panorama_character_edit_vars = {key: tk.StringVar() for key, _ in character_fields}
        for index, (key, label) in enumerate(character_fields):
            raw_row, column = divmod(index, 4)
            row = raw_row + 1
            ttk.Label(character_page, text=label).grid(
                row=row, column=column * 2, sticky="e", padx=(0, 5), pady=3
            )
            ttk.Entry(
                character_page, textvariable=self.panorama_character_edit_vars[key], width=12
            ).grid(row=row, column=column * 2 + 1, sticky="ew", padx=(0, 10), pady=3)
        ttk.Button(
            character_page,
            text="保存角色与人物属性",
            command=lambda: self._run_action(self._save_panorama_character),
        ).grid(row=4, column=1, columnspan=7, sticky="w", pady=(7, 0))

        self.panorama_equipment_edit_vars = {
            key: tk.StringVar()
            for key in ("slot", "item_name", "item_level", "primary_stats", "special_effects", "set_effect", "gem_summary", "acquisition_cost_yuan")
        }
        self.panorama_equipment_edit_vars["slot"].set("武器")
        equipment_fields = (
            ("slot", "部位"), ("item_name", "名称"), ("item_level", "等级"),
            ("primary_stats", "属性"), ("special_effects", "特技"),
            ("set_effect", "套装"), ("gem_summary", "宝石"),
            ("acquisition_cost_yuan", "成本（元，辅助换算）"),
        )
        for index, (key, label) in enumerate(equipment_fields):
            ttk.Label(equipment_page, text=label).grid(row=index, column=0, sticky="e", padx=(0, 6), pady=3)
            if key == "slot":
                widget = ttk.Combobox(
                    equipment_page,
                    textvariable=self.panorama_equipment_edit_vars[key],
                    values=EQUIPMENT_SLOTS,
                    state="readonly",
                )
            else:
                widget = ttk.Entry(equipment_page, textvariable=self.panorama_equipment_edit_vars[key])
            widget.grid(row=index, column=1, sticky="ew", pady=3)
        ttk.Button(
            equipment_page,
            text="保存该部位并生成新快照",
            command=lambda: self._run_action(self._save_panorama_equipment),
        ).grid(row=len(equipment_fields), column=1, sticky="w", pady=(7, 0))
        equipment_page.columnconfigure(1, weight=1)

        self.panorama_pet_edit_vars = {
            key: tk.StringVar()
            for key in ("pet_name", "pet_type", "pet_level", "growth", "qualification_summary", "skills_summary", "attribute_summary", "purpose", "acquisition_cost_yuan")
        }
        pet_fields = (
            ("pet_name", "宝宝名称"), ("pet_type", "类型"), ("pet_level", "等级"),
            ("growth", "成长"), ("qualification_summary", "资质"),
            ("skills_summary", "技能"), ("attribute_summary", "属性"),
            ("purpose", "用途"), ("acquisition_cost_yuan", "成本（元，辅助换算）"),
        )
        for index, (key, label) in enumerate(pet_fields):
            ttk.Label(pet_page, text=label).grid(row=index, column=0, sticky="e", padx=(0, 6), pady=3)
            ttk.Entry(pet_page, textvariable=self.panorama_pet_edit_vars[key]).grid(
                row=index, column=1, sticky="ew", pady=3
            )
        ttk.Button(
            pet_page,
            text="保存该宝宝并生成新快照",
            command=lambda: self._run_action(self._save_panorama_pet),
        ).grid(row=len(pet_fields), column=1, sticky="w", pady=(7, 0))
        pet_page.columnconfigure(1, weight=1)

        self.panorama_pet_equipment_edit_vars = {
            key: tk.StringVar()
            for key in ("equipment_type", "item_name", "item_level", "linked_pet_name", "primary_stats", "skills_summary", "acquisition_cost_yuan")
        }
        pet_equipment_fields = (
            ("equipment_type", "装备类型"), ("item_name", "名称"),
            ("item_level", "等级"), ("linked_pet_name", "关联宝宝"),
            ("primary_stats", "属性"), ("skills_summary", "技能"),
            ("acquisition_cost_yuan", "成本（元，辅助换算）"),
        )
        for index, (key, label) in enumerate(pet_equipment_fields):
            ttk.Label(pet_equipment_page, text=label).grid(row=index, column=0, sticky="e", padx=(0, 6), pady=3)
            ttk.Entry(
                pet_equipment_page, textvariable=self.panorama_pet_equipment_edit_vars[key]
            ).grid(row=index, column=1, sticky="ew", pady=3)
        ttk.Button(
            pet_equipment_page,
            text="保存该宠装并生成新快照",
            command=lambda: self._run_action(self._save_panorama_pet_equipment),
        ).grid(row=len(pet_equipment_fields), column=1, sticky="w", pady=(7, 0))
        pet_equipment_page.columnconfigure(1, weight=1)

        cultivation_fields = (
            ("attack_cultivation", "攻击修炼"), ("spell_cultivation", "法术修炼"),
            ("defense_cultivation", "防御修炼"), ("resistance_cultivation", "抗法修炼"),
            ("pet_attack_cultivation", "宝宝攻修"), ("pet_spell_cultivation", "宝宝法修"),
            ("pet_defense_cultivation", "宝宝防修"), ("pet_resistance_cultivation", "宝宝抗修"),
            ("school_skill_summary", "门派技能"), ("auxiliary_skill_summary", "辅助技能"),
            ("game_coin_wan", "游戏币（万）"), ("reserve_coin_wan", "储备金（万）"),
            ("available_cash_yuan", "可投入现金（元）"), ("inventory_summary", "可投入资源"),
        )
        self.panorama_cultivation_edit_vars = {key: tk.StringVar() for key, _ in cultivation_fields}
        for index, (key, label) in enumerate(cultivation_fields):
            row, column = divmod(index, 2)
            ttk.Label(cultivation_page, text=label).grid(
                row=row, column=column * 2, sticky="e", padx=(0, 5), pady=3
            )
            ttk.Entry(
                cultivation_page, textvariable=self.panorama_cultivation_edit_vars[key]
            ).grid(row=row, column=column * 2 + 1, sticky="ew", padx=(0, 10), pady=3)
        ttk.Button(
            cultivation_page,
            text="保存修炼资源并生成新快照",
            command=lambda: self._run_action(self._save_panorama_cultivation_resources),
        ).grid(row=7, column=1, columnspan=3, sticky="w", pady=(7, 0))
        cultivation_page.columnconfigure(1, weight=1)
        cultivation_page.columnconfigure(3, weight=1)

        self._build_panorama_record_pages(records_page)

    def _toggle_panorama_editor(self) -> None:
        if self.panorama_edit_visible:
            self.panorama_editor_frame.pack_forget()
            self.panorama_edit_button.configure(text="编辑当前账号")
        else:
            self.panorama_editor_frame.pack(
                fill="x", pady=(8, 0), after=self.panorama_core_frame
            )
            self._load_panorama_editor()
            self.panorama_edit_button.configure(text="收起账号编辑")
        self.panorama_edit_visible = not self.panorama_edit_visible

    def _select_panorama_account(self, account_id: int) -> None:
        started = time.monotonic()
        self.current_account_id = int(account_id)
        display = next(
            (label for label, value in self.account_display_to_id.items() if value == account_id),
            None,
        )
        if display:
            self.account_combo.set(display)
        for value, button in getattr(self, "panorama_account_card_buttons", {}).items():
            selected = int(value) == int(account_id)
            button.configure(
                background="#dbeafe" if selected else "#ffffff",
                activebackground="#bfdbfe",
                foreground="#12385b" if selected else "#222222",
            )
        if hasattr(self, "panorama_account_tree"):
            for item_id in self.panorama_account_tree.get_children():
                self.panorama_account_tree.item(item_id, tags=())
            row_id = f"account:{int(account_id)}"
            if self.panorama_account_tree.exists(row_id):
                self.panorama_account_tree.item(row_id, tags=("selected",))
                self.panorama_account_tree.selection_set(row_id)
                self.panorama_account_tree.focus(row_id)
        summary = self._panorama_account_summary_cache.get(int(account_id)) or {}
        snapshot_id = summary.get("snapshot_id")
        self.panorama_version_map = {"CURRENT": int(snapshot_id)} if snapshot_id else {}
        values = tuple(self.panorama_version_map)
        self.panorama_version_combo["values"] = values
        self.panorama_version_var.set(values[0] if values else "")
        if hasattr(self, "panorama_current_state_var"):
            self.panorama_current_state_var.set("当前账号已切换；详细资料正在后台刷新……")
        self._refresh_panorama_content()
        self.status_var.set(
            f"账号已切换，页面响应{int((time.monotonic() - started) * 1000)}毫秒；详细资料后台加载。"
        )

    def _refresh_panorama_account_cards(self) -> None:
        for item_id in self.panorama_account_tree.get_children():
            self.panorama_account_tree.delete(item_id)
        for child in self.panorama_account_compat_frame.winfo_children():
            child.destroy()
        self.panorama_account_card_buttons = {}
        accounts = (
            self.repository.list_accounts(int(self.current_group_id))
            if self.current_group_id is not None
            else []
        )
        if not accounts:
            self.panorama_group_var.set("尚未选择五开组合")
            self.panorama_roster_var.set("当前没有账号档案，请先导入并确认现有资料。")
            self.panorama_shared_asset_summary_var.set(
                "装备 0｜宝宝 0｜法宝 0｜物品 0｜历史估值未记录"
            )
            self._insert_wrapped_tree_row(
                self.panorama_account_tree,
                ("尚无账号，请先导入五开资料", "—", "—", "—", "—", "—", "—"),
                (18, 12, 12, 16, 14, 28, 10),
            )
            return
        group = self.repository.get_group(int(self.current_group_id)) or {}
        display_group_name = str(group.get("group_name") or "").strip()
        if not display_group_name or "?" in display_group_name:
            display_group_name = f"{group.get('server_name') or '未命名'}五开"
        self.panorama_group_var.set(display_group_name)
        self.panorama_shared_asset_summary_var.set("团队仓库资产正在后台读取……")
        combat = [item for item in accounts if is_combat_account(item)]
        support = [item for item in accounts if not is_combat_account(item)]
        roster_lines = [
            "参战账号：" + "、".join(
                f"{item['slot_no']}号 {item['character_name']}" for item in combat
            ) if combat else "参战账号：未标记",
            "辅助账号：" + "、".join(
                f"{item['slot_no']}号 {item['character_name']}（{_account_type_display(item)}）"
                for item in support
            ) if support else "辅助账号：无",
        ]
        self.panorama_roster_var.set("\n".join(roster_lines))
        header_map = {
            int(item["account_id"]): dict(item)
            for item in self.repository.list_latest_snapshot_headers(int(self.current_group_id))
        }
        self._panorama_account_summary_cache = {}
        for index, account in enumerate(accounts):
            account_id = int(account["account_id"])
            header = header_map.get(account_id) or {}
            snapshot_id = header.get("snapshot_id")
            cached = next(
                (
                    value[1].get("data")
                    for key, value in self._panorama_cache.items()
                    if int(key[0]) == account_id and (snapshot_id is None or key[1] == int(snapshot_id))
                ),
                None,
            )
            snapshot = (cached or {}).get("snapshot") or {}
            if snapshot_id:
                self._panorama_account_summary_cache[account_id] = {"snapshot_id": snapshot_id}
            level = (snapshot.get("character") or {}).get("level")
            account_type = _account_type_display(account)
            position = account.get("role_position") or "定位未填"
            if not snapshot_id:
                shortfall = "尚无确认快照"
            elif not snapshot:
                shortfall = "资料已缓存，点击后显示"
            elif not is_combat_account(account):
                shortfall = "仅分析仓库与变现"
            else:
                character = snapshot.get("character") or {}
                missing_core = sum(
                    character.get(key) in (None, "")
                    for key in ("hp", "mp", "damage", "spell_damage", "defense", "speed")
                )
                if missing_core:
                    shortfall = f"人物核心数字缺{missing_core}项"
                elif not snapshot.get("equipment"):
                    shortfall = "装备资料未记录"
                elif not snapshot.get("pets"):
                    shortfall = "宝宝资料未记录"
                elif not snapshot.get("cultivation"):
                    shortfall = "修炼资料未记录"
                else:
                    shortfall = "等待顾问比较分析"
            status = ACCOUNT_STATUS_LABELS.get(
                account.get("status"), account.get("status") or "正常"
            )
            selected = account_id == self.current_account_id
            row_id = f"account:{account_id}"
            self._insert_wrapped_tree_row(
                self.panorama_account_tree,
                (
                    f"{account['slot_no']}号 {account['character_name']}",
                    f"{level or '未填'}级 / {account['sect'] or '门派未填'}",
                    account_type,
                    position,
                    "已有确认快照" if snapshot_id else "尚无确认快照",
                    shortfall,
                    status,
                ),
                (18, 12, 12, 16, 14, 28, 10),
                iid=row_id,
                tags=("selected",) if selected else (),
            )
            if selected:
                self.panorama_account_tree.selection_set(row_id)
                self.panorama_account_tree.focus(row_id)
            button = tk.Button(
                self.panorama_account_compat_frame,
                text=(
                    f"{account['slot_no']}号  {account['character_name']}\n"
                    f"{level or '等级未填'}级  {account['sect'] or '门派未填'}  ·  {account_type}\n"
                    f"定位：{position}\n"
                    f"短板：{shortfall}  ·  状态：{status}"
                ),
                font=("Microsoft YaHei UI", 9),
                anchor="w",
                justify="left",
                relief="solid",
                borderwidth=1,
                padx=9,
                pady=5,
                background="#dbeafe" if selected else "#ffffff",
                activebackground="#bfdbfe",
                foreground="#12385b" if selected else "#222222",
                command=lambda value=account_id: self._select_panorama_account(value),
            )
            row, column = divmod(index, 3)
            button.grid(
                row=row,
                column=column,
                sticky="nsew",
                padx=(0, 6 if column < 2 else 0),
                pady=(0, 5),
            )
            self.panorama_account_card_buttons[account_id] = button
        for column in range(3):
            self.panorama_account_compat_frame.columnconfigure(column, weight=1, uniform="account_card")
        for row in range((len(accounts) + 2) // 3):
            self.panorama_account_compat_frame.rowconfigure(row, weight=1)

    def _refresh_panorama_versions(self) -> None:
        if not hasattr(self, "panorama_version_combo"):
            return
        self._mark_page_refreshed(self.panorama_tab)
        self._refresh_panorama_account_cards()
        self.panorama_version_map = {}
        if self.current_account_id is None:
            self.panorama_version_combo["values"] = ()
            self.panorama_version_var.set("")
            self.panorama_current_data = None
            for variable in self.panorama_header_vars.values():
                variable.set("未选择账号")
            self.panorama_score_var.set("请先选择或导入一个账号")
            self.panorama_completeness_var.set("暂无资料")
            self.panorama_ai_summary_var.set("请先选择一个账号")
            self.panorama_growth_advice_var.set("请先选择一个账号")
            self._update_panorama_health_cards(None)
            for variable in self.panorama_section_vars.values():
                variable.set("暂无资料")
            for variable in (
                self.panorama_pet_only_var,
                self.panorama_pet_equipment_only_var,
                self.panorama_cultivation_only_var,
                self.panorama_resources_only_var,
            ):
                variable.set("暂无资料")
            return
        current = self.repository.get_latest_snapshot(self.current_account_id)
        if current:
            display = "CURRENT"
            self.panorama_version_map[display] = int(current["snapshot_id"])
            if hasattr(self, "panorama_current_state_var"):
                self.panorama_current_state_var.set(
                    f"最新更新时间：{current.get('created_at') or '未记录'} · 来源已保留"
                )
        elif hasattr(self, "panorama_current_state_var"):
            self.panorama_current_state_var.set("尚无确认资料")
        values = tuple(self.panorama_version_map)
        self.panorama_version_combo["values"] = values
        self.panorama_version_var.set(values[0] if values else "")
        self._refresh_account_value_history()
        self._refresh_investment_effect_controls()
        self._refresh_panorama_content()

    @staticmethod
    def _panorama_value(value: Any, empty: str = "未填写") -> str:
        return empty if value in (None, "") else str(value)

    def _refresh_panorama_content(self) -> None:
        if self.current_account_id is None:
            return
        account_id = int(self.current_account_id)
        snapshot_id = self.panorama_version_map.get(self.panorama_version_var.get())
        key = (account_id, int(snapshot_id) if snapshot_id is not None else None)
        cached = self._panorama_cache.get(key)
        if cached is not None and time.monotonic() - cached[0] <= 120.0:
            bundle = cached[1]
            self._apply_panorama_content(bundle["data"], bundle["group_display"])
            return
        if key in self._panorama_inflight:
            return
        self._panorama_inflight.add(key)
        self.panorama_header_vars["role"].set("正在后台读取账号全景资料……")
        self.panorama_ai_summary_var.set("账号页面已经打开，详细资料正在后台加载。")

        def worker() -> dict[str, Any]:
            data = self.panorama_service.build(account_id, snapshot_id)
            data["combat_asset_diagnostic"] = self.combat_asset_repository.diagnose_account(account_id)
            data["combat_assets_v2"] = self.combat_asset_repository.list_assets(
                group_id=int(data["account"]["group_id"]), account_id=account_id, limit=200
            )
            data["combat_loadouts"] = self.combat_asset_repository.list_loadouts(account_id)
            data["growth_advice"] = self.daily_decision_service.build_account_growth_advice(account_id)
            route = self.growth_route_planner.build(int(data["account"]["group_id"]))
            data["dynamic_growth_route"] = next(
                (
                    item for item in route.get("account_routes") or []
                    if int(item.get("account_id") or 0) == account_id
                ),
                {},
            )
            group_display = self.panorama_service.build_group_display(
                int(data["account"]["group_id"])
            )
            return {"data": data, "group_display": group_display}

        def completed(bundle: dict[str, Any]) -> None:
            self._panorama_inflight.discard(key)
            self._panorama_cache[key] = (time.monotonic(), bundle)
            if self.current_account_id == account_id:
                current_snapshot_id = self.panorama_version_map.get(
                    self.panorama_version_var.get()
                )
                if current_snapshot_id == snapshot_id:
                    self._apply_panorama_content(bundle["data"], bundle["group_display"])

        def failed(exc: Exception) -> None:
            self._panorama_inflight.discard(key)
            if self.current_account_id == account_id:
                self.panorama_header_vars["role"].set("账号资料读取失败")
                self.panorama_ai_summary_var.set(str(exc))

        self._submit_background(worker, completed, failed)

    def _apply_panorama_content(
        self, data: dict[str, Any], group_display: dict[str, Any]
    ) -> None:
        self.panorama_current_data = data
        self._render_panorama_advisor_cards(data)
        account = data["account"]
        group = data["group"]
        snapshot = data["snapshot"]
        current = data["current_status"]
        character = (snapshot or {}).get("character") or {}
        cultivation = (snapshot or {}).get("cultivation") or {}
        resources = (snapshot or {}).get("resources") or {}
        self.panorama_header_vars["role"].set(
            f"{account['slot_no']}号  {account['character_name']}"
        )
        self.panorama_header_vars["identity"].set(
            f"{self._panorama_value(character.get('level'), '等级未填')}级 · "
            f"{account['sect'] or '门派未填'} · {_account_type_display(account)}"
        )
        self.panorama_header_vars["position"].set(
            f"定位：{account.get('role_position') or '未填写'}"
        )
        self.panorama_header_vars["value"].set(
            f"当前价值：{self._dual_from_yuan(current['current_value_yuan'])}"
        )
        self.panorama_header_vars["goal"].set(f"当前目标：{current['current_goal']}")
        self.panorama_header_vars["snapshot_time"].set(
            f"当前状态更新时间：{(snapshot or {}).get('created_at') or '尚无确认资料'}"
        )

        score = data["health_score"]
        shortfalls = current["current_shortfalls"]
        max_problem = shortfalls[0] if shortfalls else "暂未发现已确认问题"
        ai = data["ai_summary"]
        self.panorama_header_vars["score"].set(f"账号评分：{score['score']}分")
        self.panorama_header_vars["problem"].set(f"最大问题：{max_problem}")
        self.panorama_header_vars["next"].set(f"下一步：{ai['next_suggestion']}")
        dimension_summary = "｜".join(
            f"{name}{item['score']}"
            for name, item in score["dimensions"].items()
        )
        self.panorama_score_var.set(
            f"综合评分：{score['score']}分｜依据可信度：{score['confidence']}\n"
            f"评分依据：{dimension_summary}\n{score['basis_note']}"
        )
        completeness = data["completeness"]
        self._update_panorama_health_cards(completeness)
        self.panorama_completeness_var.set(
            f"总体：{completeness['overall_percent']}%（仅表示已确认字段覆盖率，不表示账号不存在）\n"
            + "｜".join(
                f"{name}{item['percent']}%" for name, item in completeness["sections"].items()
            )
            + "\n缺失："
            + ("；".join(completeness["missing_summary"][:5]) or "无")
        )

        identity = (snapshot or {}).get("identity") or {}
        self.panorama_section_vars["basic"].set(
            "角色：{role}｜等级：{level}｜门派：{sect}\n"
            "定位：{position}｜账号类型：{account_type}｜五开号位：{slot}号\n"
            "服务器：{server}｜账号状态：{status}".format(
                role=account.get("character_name") or "未填写",
                level=self._panorama_value(character.get("level")),
                sect=account.get("sect") or identity.get("sect") or "未填写",
                position=account.get("role_position") or "未填写",
                account_type=_account_type_display(account),
                slot=account.get("slot_no"),
                server=(
                    identity.get("server_name")
                    if "?" not in str(identity.get("server_name") or "")
                    else ""
                ) or group_display["display_server_name"],
                status=ACCOUNT_STATUS_LABELS.get(account.get("status"), account.get("status") or "未填写"),
            )
        )

        self.panorama_section_vars["character"].set(
            "等级 {level}｜气血 {hp}｜魔法 {mp}｜伤害 {damage}｜法伤 {spell_damage}｜防御 {defense}｜法防 {spell_defense}｜速度 {speed}\n"
            "五维：力量 {strength}｜魔力 {magic}｜体质 {constitution}｜耐力 {endurance}｜敏捷 {agility}\n"
            "技能：{school}｜辅助技能：{aux}｜结构化等级：{skill_levels}\n"
            "人物修炼：攻 {attack}｜法 {spell}｜防 {defense_c}｜抗 {resistance}".format(
                level=self._panorama_value(character.get("level")),
                hp=self._panorama_value(character.get("hp")),
                mp=self._panorama_value(character.get("mp")),
                damage=self._panorama_value(character.get("damage")),
                spell_damage=self._panorama_value(character.get("spell_damage")),
                defense=self._panorama_value(character.get("defense")),
                spell_defense=self._panorama_value(character.get("spell_defense")),
                speed=self._panorama_value(character.get("speed")),
                strength=self._panorama_value(character.get("strength")),
                magic=self._panorama_value(character.get("magic")),
                constitution=self._panorama_value(character.get("constitution")),
                endurance=self._panorama_value(character.get("endurance")),
                agility=self._panorama_value(character.get("agility")),
                school=self._panorama_value(cultivation.get("school_skill_summary")),
                aux=self._panorama_value(cultivation.get("auxiliary_skill_summary")),
                skill_levels=self._panorama_value(character.get("skill_levels_json")),
                attack=self._panorama_value(cultivation.get("attack_cultivation")),
                spell=self._panorama_value(cultivation.get("spell_cultivation")),
                defense_c=self._panorama_value(cultivation.get("defense_cultivation")),
                resistance=self._panorama_value(cultivation.get("resistance_cultivation")),
            )
        )
        self.panorama_character_quick_var.set(
            "气血 {hp}｜伤害 {damage}｜法伤 {spell_damage}\n"
            "防御 {defense}｜速度 {speed}｜等级 {level}".format(
                hp=self._panorama_value(character.get("hp")),
                damage=self._panorama_value(character.get("damage")),
                spell_damage=self._panorama_value(character.get("spell_damage")),
                defense=self._panorama_value(character.get("defense")),
                speed=self._panorama_value(character.get("speed")),
                level=self._panorama_value(character.get("level")),
            )
        )
        equipment = (snapshot or {}).get("equipment") or []
        equipment_lines = [
            f"{item.get('slot') or '未分部位'}｜{item.get('item_name') or '名称未记录'}｜等级{self._panorama_value(item.get('item_level'))}｜"
            f"属性：{self._panorama_value(item.get('primary_stats'))}｜特技：{self._panorama_value(item.get('special_effects'), '无')}｜"
            f"套装：{self._panorama_value(item.get('set_effect'), '无')}｜宝石：{self._panorama_value(item.get('gem_summary'))}｜"
            f"数字：{format_equipment_numeric(item)}｜"
            f"成本：{self._dual_from_yuan(item.get('acquisition_cost_yuan'))}"
            for item in equipment
        ]
        self.panorama_section_vars["equipment"].set("\n".join(equipment_lines) or "未记录人物装备")
        equipment_by_slot = {
            str(item.get("slot") or "未分部位"): str(item.get("item_name") or "名称未记录")
            for item in equipment
        }
        equipment_focus = "｜".join(
            f"{slot}：{equipment_by_slot[slot]}"
            for slot in ("武器", "项链", "鞋子")
            if slot in equipment_by_slot
        )
        self.panorama_equipment_quick_var.set(
            f"已记录 {len(equipment)} 件\n{equipment_focus or '关键部位资料待补充'}"
        )

        pets = (snapshot or {}).get("pets") or []
        pet_equipment = (snapshot or {}).get("pet_equipment") or []
        pet_lines = [
            f"宝宝：{item.get('pet_name') or '未命名'}｜等级{self._panorama_value(item.get('pet_level'))}｜"
            f"类型：{self._panorama_value(item.get('pet_type'))}｜成长{self._panorama_value(item.get('growth'))}｜"
            f"资质：{self._panorama_value(item.get('qualification_summary'))}｜技能：{self._panorama_value(item.get('skills_summary'))}｜"
            f"技能名称：{self._panorama_value(item.get('skill_names'))}｜数字：{format_pet_numeric(item)}｜"
            f"属性：{self._panorama_value(item.get('attribute_summary'))}｜用途：{self._panorama_value(item.get('purpose'))}"
            for item in pets
        ]
        pet_equipment_lines = [
            f"宠装：{item.get('item_name') or '未命名'}｜{self._panorama_value(item.get('primary_stats'))}｜数字：{format_pet_equipment_numeric(item)}｜"
            f"技能：{self._panorama_value(item.get('skills_summary'))}｜"
            f"关联{self._panorama_value(item.get('linked_pet_name'), '未指定')}｜成本：{self._dual_from_yuan(item.get('acquisition_cost_yuan'))}"
            for item in pet_equipment
        ]
        self.panorama_pet_only_var.set("\n".join(pet_lines) or "未记录宝宝资料")
        primary_pet = pets[0] if pets else None
        self.panorama_pet_quick_var.set(
            (
                f"主宠：{primary_pet.get('pet_name') or '未命名'}｜{self._panorama_value(primary_pet.get('pet_type'))}\n"
                f"成长 {self._panorama_value(primary_pet.get('growth'))}｜技能：{self._panorama_value(primary_pet.get('skills_summary'))}"
            )
            if primary_pet
            else "未记录主宠\n需要补充宝宝资料"
        )
        self.panorama_pet_equipment_only_var.set(
            "\n".join(pet_equipment_lines) or "未记录宠物装备"
        )
        self.panorama_section_vars["pets"].set(
            "\n".join(pet_lines + pet_equipment_lines) or "未记录宝宝或宠装"
        )

        cultivation_text = (
            "人物修炼：攻 {attack}｜法 {spell}｜防 {defense_c}｜抗 {resistance}\n"
            "宝宝修炼：攻 {pa}｜法 {ps}｜防 {pd}｜抗 {pr}\n"
            "门派技能：{school}｜辅助技能：{aux}".format(
                attack=self._panorama_value(cultivation.get("attack_cultivation")),
                spell=self._panorama_value(cultivation.get("spell_cultivation")),
                defense_c=self._panorama_value(cultivation.get("defense_cultivation")),
                resistance=self._panorama_value(cultivation.get("resistance_cultivation")),
                pa=self._panorama_value(cultivation.get("pet_attack_cultivation")),
                ps=self._panorama_value(cultivation.get("pet_spell_cultivation")),
                pd=self._panorama_value(cultivation.get("pet_defense_cultivation")),
                pr=self._panorama_value(cultivation.get("pet_resistance_cultivation")),
                school=self._panorama_value(cultivation.get("school_skill_summary")),
                aux=self._panorama_value(cultivation.get("auxiliary_skill_summary")),
            )
        )
        resources_text = (
            "游戏币：{coin}万｜储备金：{reserve}万｜可投入现金：{cash}\n"
            "可投入资源：{inventory}".format(
                coin=self._panorama_value(resources.get("game_coin_wan")),
                reserve=self._panorama_value(resources.get("reserve_coin_wan")),
                cash=self._dual_from_yuan(resources.get("available_cash_yuan")),
                inventory=self._panorama_value(resources.get("inventory_summary")),
            )
        )
        self.panorama_cultivation_only_var.set(cultivation_text)
        self.panorama_resources_only_var.set(resources_text)
        self.panorama_section_vars["resources"].set(
            cultivation_text + "\n" + resources_text
        )

        account_assets = data.get("assigned_team_assets") or []
        artifacts = [
            item for item in account_assets
            if str(item.get("asset_type") or "") in {"法宝", "灵宝", "宝石", "符石", "材料", "物品"}
        ]
        artifact_lines = []
        for item in artifacts:
            attributes = item.get("attributes") or {}
            if not isinstance(attributes, dict):
                attributes = {}
            detail = "、".join(
                f"{key}={value}" for key, value in attributes.items()
                if value not in (None, "")
            )
            artifact_lines.append(
                f"{item.get('asset_type') or '物品'}｜{item.get('item_name') or '未命名'}｜"
                f"状态：当前使用｜{detail or item.get('notes') or '属性未记录'}"
            )
        self.panorama_section_vars["artifacts"].set(
            "\n".join(artifact_lines) or "当前账号未关联已确认法宝或随身资产；团队仓库资产见下方。"
        )

        investment_lines = []
        for item in data["investments"][:5]:
            investment_lines.append(
                f"{item['investment_date']}｜{item['target_name']}｜{self._investment_display(item)}｜{item['status']}"
            )
        for item in data["investment_effects"][:5]:
            damage_delta = (
                item["after_damage"] - item["before_damage"]
                if item.get("before_damage") is not None and item.get("after_damage") is not None
                else "未记录"
            )
            speed_delta = (
                item["after_speed"] - item["before_speed"]
                if item.get("before_speed") is not None and item.get("after_speed") is not None
                else "未记录"
            )
            investment_lines.append(
                f"效果：{item['target_name']}｜伤害变化{damage_delta}｜速度变化{speed_delta}｜评价：{item.get('user_review') or '未填写'}"
            )
        self.panorama_section_vars["investment"].set(
            "\n".join(investment_lines) or "尚无该账号的投资与效果记录"
        )

        changes = data["growth_changes"]
        self.panorama_section_vars["changes"].set(
            "属性：" + ("；".join(changes["attribute_changes"]) or "本次未记录变化") + "\n"
            "装备：" + ("；".join(changes["equipment_changes"]) or "本次未记录变化") + "\n"
            "宝宝：" + ("；".join(changes["pet_changes"]) or "本次未记录变化") + "\n"
            "价值：" + ("；".join(changes["value_changes"]) or "本次未记录变化")
        )
        self.panorama_section_vars["ai"].set(
            "当前优势：" + ("；".join(data["advantages"]) or "尚无可归纳优势") + "\n"
            "当前短板：" + ("；".join(data["shortfalls"]) or "当前档案未发现明显缺项") + "\n"
            f"最近提升方向：{ai['recent_direction']}\n下一步建议：{ai['next_suggestion']}"
        )
        combat_diagnostic = data.get("combat_asset_diagnostic") or {}
        combat_assets = list(data.get("combat_assets_v2") or [])
        status_labels = {
            "CURRENT": "当前佩戴", "BACKUP": "备用", "STORAGE": "仓库",
            "PLAN": "未来计划", "SELL": "建议出售",
        }
        combat_lines = [
            "人物装备：{known}/{expected}｜灵饰：{accessory_known}/{accessory_expected}｜"
            "宝宝：{pets}只｜宝宝装备：{pet_known}/{pet_expected}｜备用：{backup}｜仓库：{warehouse}".format(
                known=(combat_diagnostic.get("character_equipment") or {}).get("known", 0),
                expected=(combat_diagnostic.get("character_equipment") or {}).get("expected", 6),
                accessory_known=(combat_diagnostic.get("accessories") or {}).get("known", 0),
                accessory_expected=(combat_diagnostic.get("accessories") or {}).get("expected", 4),
                pets=(combat_diagnostic.get("pets") or {}).get("count", 0),
                pet_known=(combat_diagnostic.get("pet_equipment") or {}).get("known", 0),
                pet_expected=(combat_diagnostic.get("pet_equipment") or {}).get("expected", 0),
                backup=combat_diagnostic.get("backup_assets", 0),
                warehouse=combat_diagnostic.get("warehouse_assets", 0),
            )
        ]
        for item in combat_assets:
            combat_lines.append(
                f"{status_labels.get(item.get('combat_status'), item.get('combat_status') or '未记录')}｜"
                f"{item.get('slot_code') or item.get('linked_pet_name') or '未分槽'}｜"
                f"{item.get('canonical_name') or '未命名'}｜asset_id:{item.get('asset_id')}"
            )
        self.panorama_section_vars["combat_assets"].set("\n".join(combat_lines))
        loadouts = list(data.get("combat_loadouts") or [])
        loadout_lines = [
            f"{item.get('plan_name')}｜用途：{item.get('purpose') or '未记录'}｜"
            f"人物装备{item.get('equipment_complete', 0)}/10｜完成度{item.get('completion_percent', 0)}%｜"
            f"关联宝宝：{item.get('linked_pet_name') or '未关联'}｜宝宝装备{len(item.get('pet_equipment') or [])}/3"
            for item in loadouts
        ]
        self.panorama_section_vars["loadouts"].set(
            "\n".join(loadout_lines)
            or "尚未保存日常任务套、高难任务套和备用投资套；这不会影响当前账号事实。"
        )
        advantage = data["advantages"][0] if data["advantages"] else "尚无可归纳优势"
        self.panorama_ai_summary_var.set(
            f"当前阶段：{current['growth_stage']}\n"
            f"优势：{advantage}\n"
            f"最大短板：{max_problem}\n"
            f"建议：{ai['next_suggestion']}"
        )
        growth_advice = data.get("growth_advice") or {}
        self.panorama_growth_advice_var.set(
            format_account_growth_route(data.get("dynamic_growth_route") or {})
            + ("\n\n当前培养判断：\n" + format_account_growth_advice(growth_advice)
               if growth_advice else "")
            if data.get("dynamic_growth_route")
            else "当前没有可显示的个人成长路线"
        )
        shared_assets = group_display["shared_assets"]
        category_counts = {
            category: sum(1 for item in shared_assets if item["asset_category"] == category)
            for category in ("装备", "宝宝", "法宝", "物品")
        }
        known_values = [
            float(item["game_coin_amount_wan"])
            for item in shared_assets
            if item.get("game_coin_amount_wan") not in (None, "")
        ]
        valuation = (
            self._dual_from_coin(sum(known_values)) if known_values else "历史估值未记录"
        )
        self.panorama_shared_asset_summary_var.set(
            "｜".join(f"{name} {category_counts[name]}" for name in category_counts)
            + f"｜历史估值：{valuation}"
        )
        shared_lines: list[str] = []
        for category in ("装备", "宝宝", "法宝", "材料", "物品"):
            rows = [item for item in shared_assets if item["asset_category"] == category]
            if not rows:
                shared_lines.append(f"【{category}】暂无已确认仓库条目")
                continue
            shared_lines.append(f"【{category}】{len(rows)}条")
            for item in rows:
                amount = item.get("game_coin_amount_wan")
                price_text = (
                    self._dual_from_coin(amount) if amount not in (None, "") else "估值未记录"
                )
                shared_lines.append(
                    f"  • {item.get('standard_name') or '未命名'}｜"
                    f"{item.get('attribute_spec') or '属性未记录'}｜{price_text}｜"
                    f"{item.get('history_category') or '历史资料'}"
                )
        if not shared_assets:
            shared_lines = ["尚未从现有资料中识别到仓库清单。"]
        self.panorama_section_vars["shared_assets"].set("\n".join(shared_lines))

        ai_history = group_display["ai_history"]
        ai_names = "、".join(item.get("file_name") or "未命名方案" for item in ai_history[:5])
        diagnostic = format_diagnostic_account(diagnose_account(account, snapshot))
        self.panorama_section_vars["linked_materials"].set(
            "账号数据读取诊断：\n" + diagnostic + "\n\n"
            f"历史价格资料：{group_display['price_record_count']}条（仅作历史样本，不当作实时行情）\n"
            f"DeepSeek/历史AI方案：{len(ai_history)}份（仅供参考，不覆盖当前账号事实）\n"
            f"方案文件：{ai_names or '暂无'}"
        )
        self._show_text(self.panorama_text, format_account_panorama(data))
        if self.panorama_edit_visible:
            self._load_panorama_editor()

    def _show_panorama_evidence(self) -> None:
        if not self.panorama_current_data:
            messagebox.showinfo("查看依据", "请先选择一个账号。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("账号全景档案依据")
        window.geometry("900x650")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        text_widget = StructuredTextTable(frame, height=20)
        text_widget.pack(fill="both", expand=True)
        text_widget.set_text(format_account_panorama(self.panorama_current_data))

    def _ask_current_account_growth_question(self) -> None:
        data = self.panorama_current_data or {}
        account = data.get("account") or {}
        if not account:
            messagebox.showinfo("本号培养建议", "请先选择一个账号。", parent=self)
            return
        question = (
            f"请只根据最新确认事实和109攻略，详细解释{account.get('slot_no')}号"
            f"{account.get('character_name')}的装备、宝宝和修炼培养方向；已有多少回答多少，"
            "缺少的字段单独列出。"
        )
        self._open_growth_advice_question(question)

    def _show_account_growth_evidence(self) -> None:
        payload = (self.panorama_current_data or {}).get("growth_advice") or {}
        if not payload:
            messagebox.showinfo("查看培养依据", "当前没有可显示的培养建议依据。", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("本号培养建议与依据")
        window.geometry("920x700")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        text_widget = StructuredTextTable(frame, height=20)
        text_widget.pack(fill="both", expand=True)
        text_widget.set_text(format_account_growth_advice(payload, include_evidence=True))

    def _load_panorama_editor(self) -> None:
        if not self.panorama_current_data:
            return
        snapshot = self.panorama_current_data.get("snapshot") or {}
        identity = snapshot.get("identity") or {}
        character = snapshot.get("character") or {}
        cultivation = snapshot.get("cultivation") or {}
        resources = snapshot.get("resources") or {}
        for key, variable in self.panorama_character_edit_vars.items():
            variable.set(_display_value(character.get(key)))
        role = str(identity.get("character_role") or "")
        self.panorama_identity_edit_vars["character_role"].set(role)
        self.panorama_identity_edit_vars["gender"].set(
            {"MALE": "男", "FEMALE": "女"}.get(str(identity.get("gender") or "").upper(), "未记录")
        )
        self.panorama_identity_edit_vars["race"].set(str(identity.get("race") or "未记录"))
        weapon_type = str(identity.get("weapon_type") or "")
        profile = self.panorama_role_profile_map.get(role) or {}
        allowed_weapons = tuple(profile.get("allowed_weapon_types") or ())
        self.panorama_weapon_type_combo.configure(values=allowed_weapons)
        self.panorama_identity_edit_vars["weapon_type"].set(
            weapon_type if weapon_type in allowed_weapons else ""
        )
        account = self.panorama_current_data.get("account") or {}
        self.panorama_identity_edit_vars["team_duty"].set(
            str(identity.get("team_duty") or account.get("team_duty") or "")
        )
        self.panorama_role_confirmation_var.set(
            f"已确认：{account.get('slot_no') or ''}号{account.get('character_name') or ''}｜"
            f"角色：{role or '未记录'}"
        )
        for key, variable in self.panorama_cultivation_edit_vars.items():
            source = resources if key in ("game_coin_wan", "reserve_coin_wan", "available_cash_yuan", "inventory_summary") else cultivation
            variable.set(_display_value(source.get(key)))

    def _latest_panorama_snapshot(self) -> dict[str, Any]:
        account_id = self._require_account()
        latest = self.repository.get_latest_snapshot(account_id)
        if latest is None:
            raise ValidationError("当前账号还没有确认快照，请先导入或建立初始资料")
        selected = self.panorama_version_map.get(self.panorama_version_var.get())
        if selected != int(latest["snapshot_id"]):
            raise ValidationError("当前查看的是历史版本，请先切换到“最新确认”再编辑")
        return latest

    def _save_panorama_character(self) -> None:
        latest = self._latest_panorama_snapshot()
        character = dict(latest.get("character") or {})
        for key, variable in self.panorama_character_edit_vars.items():
            character[key] = self._optional_int(variable.get(), key)
        identity = dict(latest.get("identity") or {})
        role = self.panorama_identity_edit_vars["character_role"].get().strip()
        if role:
            profile = self.game_rule_repository.character_equipment_profile(role)
            if profile is None:
                raise ValidationError("所选角色造型没有已确认的装备兼容规则")
            weapon_type = self.panorama_identity_edit_vars["weapon_type"].get().strip()
            allowed_weapons = set(profile.get("allowed_weapon_types") or [])
            if weapon_type and weapon_type not in allowed_weapons:
                raise ValidationError("当前武器类型与所选角色造型不兼容")
            identity.update(
                {
                    "character_role": role,
                    "gender": profile["gender"],
                    "race": profile["race"],
                    "weapon_type": weapon_type,
                    "team_duty": self.panorama_identity_edit_vars["team_duty"].get().strip(),
                }
            )
        result = self.repository.save_sections_snapshot(
            self.current_account_id,
            {"identity": identity, "character": character},
            snapshot_note="V1.0.1账号页确认角色造型与人物属性",
        )
        account = self.repository.get_account(int(self.current_account_id)) or {}
        self.repository.upsert_account(
            int(account["group_id"]),
            int(account["slot_no"]),
            {
                **account,
                "team_duty": identity.get("team_duty") or "",
            },
        )
        self._after_panorama_inline_save(result["snapshot_id"])

    def _on_panorama_character_role_selected(self, _event=None) -> None:
        role = self.panorama_identity_edit_vars["character_role"].get().strip()
        profile = self.panorama_role_profile_map.get(role)
        if profile is None:
            self.panorama_identity_edit_vars["gender"].set("未记录")
            self.panorama_identity_edit_vars["race"].set("未记录")
            self.panorama_role_confirmation_var.set("角色规则未确认，不能用于装备推荐")
            return
        gender = {"MALE": "男", "FEMALE": "女"}.get(str(profile.get("gender") or ""), "未记录")
        self.panorama_identity_edit_vars["gender"].set(gender)
        self.panorama_identity_edit_vars["race"].set(str(profile.get("race") or "未记录"))
        allowed_weapons = tuple(profile.get("allowed_weapon_types") or ())
        self.panorama_weapon_type_combo.configure(values=allowed_weapons)
        if self.panorama_identity_edit_vars["weapon_type"].get() not in allowed_weapons:
            self.panorama_identity_edit_vars["weapon_type"].set("")
        account = (self.panorama_current_data or {}).get("account") or {}
        weapons = "、".join(profile.get("allowed_weapon_types") or []) or "未记录"
        self.panorama_role_confirmation_var.set(
            f"待保存确认：{account.get('slot_no') or ''}号{account.get('character_name') or ''}｜"
            f"角色：{role}｜可用武器：{weapons}"
        )

    def _save_panorama_equipment(self) -> None:
        latest = self._latest_panorama_snapshot()
        values = self.panorama_equipment_edit_vars
        slot = values["slot"].get().strip()
        if not slot:
            raise ValidationError("请选择装备部位")
        item = {
            "slot": slot,
            "item_name": values["item_name"].get().strip(),
            "item_level": self._optional_int(values["item_level"].get(), "装备等级"),
            "primary_stats": values["primary_stats"].get().strip(),
            "special_effects": values["special_effects"].get().strip(),
            "set_effect": values["set_effect"].get().strip(),
            "gem_summary": values["gem_summary"].get().strip(),
            "acquisition_cost_yuan": self._optional_float(values["acquisition_cost_yuan"].get(), "装备成本"),
            "sort_order": EQUIPMENT_SLOTS.index(slot) if slot in EQUIPMENT_SLOTS else 99,
        }
        equipment = [dict(row) for row in latest.get("equipment") or [] if row.get("slot") != slot]
        equipment.append(item)
        sections, patch_origins, projection = self._prepare_equipment_snapshot_update(
            self.current_account_id, latest, equipment
        )
        result = self.repository.save_sections_snapshot(
            self.current_account_id,
            sections,
            snapshot_note=f"账号全景页编辑{slot}；人物面板按已确认装备公式同步差额",
            asset_patch_origin_keys=patch_origins,
        )
        self._after_panorama_inline_save(result["snapshot_id"])
        self._success(
            f"{slot}已保存｜人物面板变化："
            f"{format_contributions(projection.get('deltas') or {})}"
        )

    def _save_panorama_pet(self) -> None:
        latest = self._latest_panorama_snapshot()
        values = self.panorama_pet_edit_vars
        name = values["pet_name"].get().strip()
        if not name:
            raise ValidationError("请填写宝宝名称")
        item = {
            "pet_name": name,
            "pet_type": values["pet_type"].get().strip(),
            "pet_level": self._optional_int(values["pet_level"].get(), "宝宝等级"),
            "growth": self._optional_float(values["growth"].get(), "宝宝成长"),
            "qualification_summary": values["qualification_summary"].get().strip(),
            "skills_summary": values["skills_summary"].get().strip(),
            "attribute_summary": values["attribute_summary"].get().strip(),
            "purpose": values["purpose"].get().strip(),
            "acquisition_cost_yuan": self._optional_float(values["acquisition_cost_yuan"].get(), "宝宝成本"),
            "sort_order": len(latest.get("pets") or []),
        }
        pets = [dict(row) for row in latest.get("pets") or [] if row.get("pet_name") != name]
        pets.append(item)
        result = self.repository.save_sections_snapshot(
            self.current_account_id,
            {"pets": pets},
            snapshot_note=f"V0.8账号全景页编辑宝宝{name}",
        )
        self._after_panorama_inline_save(result["snapshot_id"])

    def _save_panorama_pet_equipment(self) -> None:
        latest = self._latest_panorama_snapshot()
        values = self.panorama_pet_equipment_edit_vars
        name = values["item_name"].get().strip()
        if not name:
            raise ValidationError("请填写宠装名称")
        linked = values["linked_pet_name"].get().strip()
        item = {
            "equipment_type": values["equipment_type"].get().strip(),
            "item_name": name,
            "item_level": self._optional_int(values["item_level"].get(), "宠装等级"),
            "linked_pet_name": linked,
            "primary_stats": values["primary_stats"].get().strip(),
            "skills_summary": values["skills_summary"].get().strip(),
            "acquisition_cost_yuan": self._optional_float(values["acquisition_cost_yuan"].get(), "宠装成本"),
            "sort_order": len(latest.get("pet_equipment") or []),
        }
        rows = [
            dict(row) for row in latest.get("pet_equipment") or []
            if not (row.get("item_name") == name and row.get("linked_pet_name") == linked)
        ]
        rows.append(item)
        result = self.repository.save_sections_snapshot(
            self.current_account_id,
            {"pet_equipment": rows},
            snapshot_note=f"V0.8账号全景页编辑宠装{name}",
        )
        self._after_panorama_inline_save(result["snapshot_id"])

    def _save_panorama_cultivation_resources(self) -> None:
        latest = self._latest_panorama_snapshot()
        cultivation = dict(latest.get("cultivation") or {})
        resources = dict(latest.get("resources") or {})
        integer_keys = {
            "attack_cultivation", "spell_cultivation", "defense_cultivation", "resistance_cultivation",
            "pet_attack_cultivation", "pet_spell_cultivation", "pet_defense_cultivation", "pet_resistance_cultivation",
        }
        for key in integer_keys:
            cultivation[key] = self._optional_int(self.panorama_cultivation_edit_vars[key].get(), key)
        for key in ("school_skill_summary", "auxiliary_skill_summary"):
            cultivation[key] = self.panorama_cultivation_edit_vars[key].get().strip()
        for key in ("game_coin_wan", "reserve_coin_wan", "available_cash_yuan"):
            resources[key] = self._optional_float(self.panorama_cultivation_edit_vars[key].get(), key)
        resources["inventory_summary"] = self.panorama_cultivation_edit_vars["inventory_summary"].get().strip()
        result = self.repository.save_sections_snapshot(
            self.current_account_id,
            {"cultivation": cultivation, "resources": resources},
            snapshot_note="V0.8账号全景页编辑修炼与资源",
        )
        self._after_panorama_inline_save(result["snapshot_id"])

    def _after_panorama_inline_save(self, snapshot_id: int) -> None:
        self._load_selected_account_data()
        self._refresh_panorama_versions()
        self._refresh_home()
        messagebox.showinfo(
            "保存成功",
            "当前账号状态已更新；后台更新记录和来源已保留。",
            parent=self,
        )

    def _save_account_value(self) -> None:
        account_id = self._require_account()
        record_id = self.repository.add_account_value(
            {
                "account_id": account_id,
                "total_value_yuan": self._optional_float(
                    self.value_vars["total_value_yuan"].get(), "当前估值"
                ),
                "valuation_source": self.value_vars["valuation_source"].get(),
                "valuation_time": self.value_vars["valuation_time"].get(),
                "equipment_value_yuan": self._optional_float(
                    self.value_vars["equipment_value_yuan"].get(), "装备价值"
                ),
                "pet_value_yuan": self._optional_float(
                    self.value_vars["pet_value_yuan"].get(), "宝宝价值"
                ),
                "cultivation_value_yuan": self._optional_float(
                    self.value_vars["cultivation_value_yuan"].get(), "修炼价值"
                ),
                "character_value_yuan": self._optional_float(
                    self.value_vars["character_value_yuan"].get(), "人物价值"
                ),
                "user_notes": self._get_text(self.value_notes),
            }
        )
        for key in (
            "total_value_yuan", "valuation_source", "equipment_value_yuan",
            "pet_value_yuan", "cultivation_value_yuan", "character_value_yuan",
        ):
            self.value_vars[key].set("")
        self._set_text(self.value_notes, "")
        self._refresh_account_value_history()
        self._refresh_panorama_content()
        self._success(f"已新增账号价值记录 value_record_id:{record_id}；旧记录未覆盖")

    def _refresh_account_value_history(self) -> None:
        if not hasattr(self, "value_history_tree"):
            return
        for item in self.value_history_tree.get_children():
            self.value_history_tree.delete(item)
        if self.current_account_id is None:
            return
        for row in self.repository.list_account_values(self.current_account_id):
            self.value_history_tree.insert(
                "", "end", iid=f"V{row['value_record_id']}",
                values=(row["valuation_time"], self._dual_from_yuan(row["total_value_yuan"]), row["valuation_source"]),
            )

    def _refresh_investment_effect_controls(self) -> None:
        if not hasattr(self, "effect_investment_combo"):
            return
        self.effect_investment_map = {}
        if self.current_group_id is not None and self.current_account_id is not None:
            for row in self.repository.list_investments(self.current_group_id):
                if row.get("account_id") != self.current_account_id:
                    continue
                display = (
                    f"investment_id:{row['investment_id']} · {row['investment_date']} · "
                    f"{row['target_name']}"
                )
                self.effect_investment_map[display] = int(row["investment_id"])
        values = tuple(self.effect_investment_map)
        self.effect_investment_combo["values"] = values
        self.effect_investment_var.set(values[0] if values else "")
        self._refresh_investment_effect_history()

    def _save_investment_effect(self) -> None:
        account_id = self._require_account()
        investment_id = self.effect_investment_map.get(self.effect_investment_var.get())
        if investment_id is None:
            raise ValidationError("请先在“投资记录”页新增并关联当前账号的投资项目")
        numeric_labels = {
            "before_damage": "投资前伤害", "after_damage": "投资后伤害",
            "before_speed": "投资前速度", "after_speed": "投资后速度",
            "before_account_value_yuan": "投资前账号价值",
            "after_account_value_yuan": "投资后账号价值",
        }
        payload: dict[str, Any] = {
            "investment_id": investment_id,
            "account_id": account_id,
            "before_efficiency": self.effect_vars["before_efficiency"].get(),
            "after_efficiency": self.effect_vars["after_efficiency"].get(),
            "attribute_change": self.effect_vars["attribute_change"].get(),
            "user_review": self.effect_vars["user_review"].get(),
        }
        for key, label in numeric_labels.items():
            payload[key] = self._optional_float(self.effect_vars[key].get(), label)
        effect_id = self.repository.add_investment_effect(payload)
        for variable in self.effect_vars.values():
            variable.set("")
        self._refresh_investment_effect_history()
        self._refresh_panorama_content()
        self._success(f"已新增投资效果记录 effect_record_id:{effect_id}；旧记录未覆盖")

    def _refresh_investment_effect_history(self) -> None:
        if not hasattr(self, "effect_history_tree"):
            return
        for item in self.effect_history_tree.get_children():
            self.effect_history_tree.delete(item)
        if self.current_account_id is None:
            return
        for row in self.repository.list_investment_effects(self.current_account_id):
            damage = (
                row["after_damage"] - row["before_damage"]
                if row["before_damage"] is not None and row["after_damage"] is not None else "-"
            )
            speed = (
                row["after_speed"] - row["before_speed"]
                if row["before_speed"] is not None and row["after_speed"] is not None else "-"
            )
            value = (
                row["after_account_value_yuan"] - row["before_account_value_yuan"]
                if row["before_account_value_yuan"] is not None
                and row["after_account_value_yuan"] is not None else "-"
            )
            self.effect_history_tree.insert(
                "", "end", iid=f"E{row['effect_record_id']}",
                values=(row["target_name"], damage, speed, self._dual_from_yuan(value) if value != "-" else "-"),
            )

    def _on_personal_content_type_changed(self, _event=None) -> None:
        mapping = {
            "账号详情资料": "账号资料",
            "历史AI分析方案": "AI历史方案",
            "用户个人备注": "用户笔记",
        }
        self.personal_source_type_var.set(
            mapping.get(self.personal_content_type_var.get(), "用户笔记")
        )

    def _refresh_personal_link_label(self) -> None:
        if not hasattr(self, "personal_link_label_var"):
            return
        if self.current_account_id is not None:
            self.personal_link_label_var.set(f"关联对象：{self.account_combo.get()}")
        elif self.current_group_id is not None:
            self.personal_link_label_var.set(f"关联对象：{self.group_combo.get()}（整个五开）")
        else:
            self.personal_link_label_var.set("关联对象：未选择账号或五开")

    def _personal_association(self) -> tuple[int | None, int | None, str]:
        if not self.personal_link_current_var.get():
            return None, None, ""
        if self.current_account_id is not None:
            return self.current_group_id, self.current_account_id, self.account_combo.get()
        if self.current_group_id is not None:
            return self.current_group_id, None, self.group_combo.get()
        return None, None, ""

    def _browse_personal_file(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self,
            title="选择要导入个人资料库的文件",
            filetypes=(
                ("支持的资料文件", "*.txt *.md *.doc *.docx *.pdf *.xls *.xlsx"),
                ("所有文件", "*.*"),
            ),
        )
        if selected:
            self.personal_file_var.set(selected)

    def _import_personal_file(self) -> None:
        group_id, account_id, account_label = self._personal_association()
        result = self.knowledge_repository.import_personal_file(
            Path(self.personal_file_var.get()),
            content_type=self.personal_content_type_var.get(),
            source_type=self.personal_source_type_var.get(),
            source=self.personal_source_var.get(),
            linked_group_id=group_id,
            linked_account_id=account_id,
            linked_account_label=account_label,
            tags=self.personal_tags_var.get(),
        )
        self._refresh_knowledge_counts()
        if result.status == "UNCHANGED":
            self._success(f"资料内容未变化，继续使用 {result.file_name} V{result.version_no}")
        else:
            self._success(
                f"个人资料已导入：{result.file_name} V{result.version_no}，"
                f"共{result.content_chars}字"
            )

    def _start_trusted_folder_sync(self, *, auto: bool = False) -> None:
        if self._trusted_folder_sync_inflight:
            if not auto:
                self._success("威海卫资料正在后台同步，请稍候")
            return
        if not self.watch_root.is_dir():
            if hasattr(self, "trusted_folder_status_var"):
                self.trusted_folder_status_var.set(f"目录不存在：{self.watch_root}")
            return
        self._trusted_folder_sync_inflight = True
        if hasattr(self, "trusted_folder_status_var"):
            self.trusted_folder_status_var.set(
                f"目录：{self.watch_root}｜正在扫描、分类和去重……"
            )

        def completed(report) -> None:
            self._trusted_folder_sync_inflight = False
            summary = (
                f"已扫描{report.scanned}份｜新增{report.imported}｜"
                f"未变化{report.unchanged}｜合并重复来源{report.merged_sources}｜"
                f"模块映射{sum(report.module_counts.values())}项｜失败{report.failed}"
            )
            if hasattr(self, "trusted_folder_status_var"):
                self.trusted_folder_status_var.set(f"目录：{self.watch_root}｜{summary}")
            self._refresh_knowledge_counts()
            self._refresh_module_knowledge()
            try:
                self.advisor_chat_service.invalidate_analysis_caches(self.current_group_id)
            except Exception:
                pass
            if not auto:
                self._success(f"威海卫资料知识同步完成：{summary}")

        def failed(exc: Exception) -> None:
            self._trusted_folder_sync_inflight = False
            text = f"威海卫资料同步失败：{type(exc).__name__}: {exc}"
            if hasattr(self, "trusted_folder_status_var"):
                self.trusted_folder_status_var.set(text)
            if not auto:
                messagebox.showerror("资料同步失败", text, parent=self)

        self._submit_background(
            self.trusted_folder_knowledge_service.sync,
            on_success=completed,
            on_error=failed,
        )

    def _show_trusted_folder_documents(self) -> None:
        results = self.knowledge_repository.search_personal(
            "威海卫真实资料",
            include_old_versions=False,
            linked_group_id=self.current_group_id,
            linked_account_id=None,
            limit=200,
        )
        self.personal_inner_notebook.select(2)
        self.personal_search_var.set("威海卫真实资料")
        self._show_personal_results(results)
        self._success(f"已显示威海卫资料：{len(results)}条知识主记录")

    def _save_manual_personal(self) -> None:
        group_id, account_id, account_label = self._personal_association()
        result = self.knowledge_repository.import_personal_text(
            title=self.personal_manual_title_var.get(),
            content=self._get_text(self.personal_manual_text),
            content_type=self.personal_content_type_var.get(),
            source_type=self.personal_source_type_var.get(),
            source=self.personal_source_var.get(),
            linked_group_id=group_id,
            linked_account_id=account_id,
            linked_account_label=account_label,
            tags=self.personal_tags_var.get(),
        )
        self._refresh_knowledge_counts()
        self._success(
            f"文字资料已保存：{result.file_name} V{result.version_no}，"
            f"共{result.content_chars}字"
        )

    def _search_personal(self) -> None:
        results = self.knowledge_repository.search_personal(
            self.personal_search_var.get(),
            include_old_versions=self.personal_include_old_var.get(),
            linked_group_id=self.current_group_id,
            linked_account_id=self.current_account_id,
            limit=100,
        )
        self._show_personal_results(results)
        self._success(f"个人资料检索完成：找到 {len(results)} 条记录")

    def _search_all_libraries(self) -> None:
        results = self.knowledge_repository.search_all(
            self.personal_search_var.get(),
            linked_group_id=self.current_group_id,
            linked_account_id=self.current_account_id,
            limit_each=50,
        )
        self._show_personal_results(results)
        self._success(f"个人资料＋攻略检索完成：找到 {len(results)} 条记录")

    def _show_personal_results(self, results: list[dict[str, Any]]) -> None:
        self.personal_result_by_item = {}
        for item in self.personal_tree.get_children():
            self.personal_tree.delete(item)
        for index, result in enumerate(results, start=1):
            item_id = f"P{index}"
            self.personal_result_by_item[item_id] = result
            version = f"V{result['version_no']}" if "version_no" in result else "—"
            self.personal_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    f"第{result['priority']}级·{result['library_type']}",
                    result["source_type"],
                    result["file_name"],
                    version,
                    result.get("linked_account_label") or "未限定账号",
                    result["source_position"],
                ),
            )
        if results:
            self.personal_tree.selection_set("P1")
            self.personal_tree.focus("P1")
            self.personal_tree.see("P1")
            self._show_result_detail(self.personal_detail, results[0])
        else:
            self._show_text(self.personal_detail, "没有找到匹配资料。")

    def _on_personal_result_select(self, _event=None) -> None:
        selection = self.personal_tree.selection()
        if selection:
            result = self.personal_result_by_item.get(selection[0])
            if result:
                self._show_result_detail(self.personal_detail, result)

    @staticmethod
    def _show_text(widget: tk.Text | StructuredTextTable, text: str) -> None:
        if isinstance(widget, StructuredTextTable):
            widget.set_text(text)
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _show_result_detail(
        self, widget: tk.Text | StructuredTextTable, result: dict[str, Any]
    ) -> None:
        reliability = (
            "仅供参考，不能直接作为当前账号事实"
            if result.get("reference_only")
            else "个人资料证据，仍应以当前账号数据库为准"
        )
        lines = [
            f"资料级别：第{result['priority']}级 · {result['library_type']}",
            f"文档标题：{result.get('document_title') or result['file_name']}",
            f"文件名称：{result['file_name']}",
            f"document_id：{result['document_id']}",
            f"source_type：{result['source_type']}",
            f"可信规则：{reliability}",
        ]
        if result.get("version_no"):
            lines.append(
                f"版本：V{result['version_no']}"
                + ("（当前版本）" if result.get("is_latest") else "（历史版本）")
            )
        if result.get("category"):
            lines.append(f"分类：{result['category']}")
        if result.get("tags"):
            lines.append(f"标签：{result['tags']}")
        if result.get("match_type"):
            lines.append(f"匹配位置：{result.get('match_position') or result['match_type']}")
        if result.get("linked_account_label"):
            lines.append(f"关联账号：{result['linked_account_label']}")
        if result.get("markdown_headings"):
            lines.append(
                "Markdown标题结构："
                + " / ".join(
                    f"H{item['level']} {item['title']}"
                    for item in result["markdown_headings"][:12]
                )
            )
        if result.get("duplicate_source_count", 1) > 1:
            lines.append(
                f"重复来源：{result['duplicate_source_count']}份（AI只按1个主证据读取）"
            )
        lines.extend(
            (
                f"原文位置：{result['source_position']}",
                f"原始路径：{result.get('original_file_path') or result.get('file_path') or '手工录入'}",
                f"来源：{result.get('source') or result.get('source_info') or '本地资料'}",
                "",
                "相关内容片段：",
                result["snippet"],
            )
        )
        self._show_text(widget, "\n".join(lines))


def run_app(
    database_path: Path,
    knowledge_database_path: Path | None = None,
    knowledge_text_dir: Path | None = None,
    analysis_database_path: Path | None = None,
    batch_import_database_path: Path | None = None,
    content_analysis_database_path: Path | None = None,
    runtime_database_path: Path | None = None,
    game_rule_database_path: Path | None = None,
    watch_root: Path | None = None,
    data_environment: str = PRODUCTION,
    environment_manager: DataEnvironmentManager | None = None,
) -> None:
    app = AccountGrowthApp(
        database_path,
        knowledge_database_path=knowledge_database_path,
        knowledge_text_dir=knowledge_text_dir,
        analysis_database_path=analysis_database_path,
        batch_import_database_path=batch_import_database_path,
        content_analysis_database_path=content_analysis_database_path,
        runtime_database_path=runtime_database_path,
        game_rule_database_path=game_rule_database_path,
        watch_root=watch_root,
        data_environment=data_environment,
        environment_manager=environment_manager,
    )
    app.mainloop()
