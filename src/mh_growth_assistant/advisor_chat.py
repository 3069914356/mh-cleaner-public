from __future__ import annotations

import json
import inspect
import re
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from .ai_memory import AIMemoryManager
from .ai_provider import AIProviderManager, ModelContentUnavailableError
from .activity_recommendation import ActivityRecommendationEngine
from .chat_attachments import ChatAttachmentService, unconfirmed_images
from .daily_decision import DailyDecisionService, is_combat_account
from .decision_policy import (
    DECISION_RULE_VERSION,
    REQUIRED_HEADINGS,
    build_game_coin_cycle_context,
    classify_question as policy_classify_question,
    corrective_prompt,
    find_context_gaps,
    is_investment_related,
    validate_text_response,
)
from .growth_tasks import GrowthTaskService
from .investment_analysis import rank_combat_accounts_for_investment
from .investment_planner import ComplexInvestmentPlanner
from .level_strategy import LevelStrategyRepository
from .formula_database import FormulaRepository
from .equipment_effects import EquipmentEffectCalculator
from .architecture_v1 import QueryRouter, StructuredAccountAPI
from .account_diagnostics import AccountDataDiagnosticService
from .model_router import AIModelRouter
from .advisor_decision import (
    ADVISOR_DECISION_ENGINE_VERSION,
    AdvisorDecisionEngine,
)
from .knowledge_repository import knowledge_query_entities
from .knowledge_modules import compact_search_terms, modules_for_advisor_query
from .equipment_knowledge import EquipmentKnowledgeService
from .game_knowledge_catalog import GameKnowledgeCatalogService
from .china_user_decision import (
    CHINA_USER_DECISION_PROFILE_VERSION,
    ChinaUserDecisionProfile,
)
from .behavior_profiles import UserBehaviorProfileService
from .ai_advisor_context import (
    AI_ADVISOR_CONTEXT_VERSION,
    AIAdvisorContextService,
)
from .ai_solution_generator import (
    AI_SOLUTION_GENERATOR_VERSION,
    OUTPUT_MODE_LEGACY,
    AISolutionGenerator,
    normalize_output_mode,
)
from .expert_case_library import ExpertCaseLibrary


CHAT_RULE_VERSION = DECISION_RULE_VERSION
ALTERNATIVE_REQUIRED_TYPES = {"装备分析", "宝宝分析", "培养路线", "投资判断"}
TEAM_ANALYSIS_CONTEXT_VERSION = "TEAM_ANALYSIS_CONTEXT_V1"
ANALYSIS_CONTEXT_SUMMARY_VERSION = "ANALYSIS_CONTEXT_SUMMARY_V1"
TEAM_ANALYSIS_CONTEXT_MAX_CHARS = 4200
TEAM_ANALYSIS_RETRY_MAX_CHARS = 2800
ADVISOR_DECISION_CONTEXT_MAX_CHARS = 3600
ADVISOR_DECISION_TIMEOUT_SECONDS = 60
ADVISOR_DECISION_OUTPUT_VERSION = "ADVISOR_DECISION_OUTPUT_P3"
V52_ROUTE_CONTEXT_VERSION = "AI_ADVISOR_V5_2_ROUTE_CONTEXT_P0"
ADVISOR_DECISION_HEADINGS = (
    "【结论】", "【当前情况】", "【核心问题】", "【当前优先事项】",
    "【风险】", "【暂不建议】", "【依据】",
)
ADVISOR_DECISION_ROUTES = {
    "TEAM_ANALYSIS", "INVESTMENT", "INVESTMENT_ANALYSIS", "ACTIVITY_RECOMMENDATION",
    "EQUIPMENT_DECISION", "PET_DECISION", "DOCUMENT_ADAPTATION_ANALYSIS",
}

COMPACT_ADVISOR_SYSTEM_PROMPT = """你是梦幻账号成长投资顾问。只使用本次结构化摘要和允许引用的本地依据回答。
事实优先级：最新确认账号事实 > 已审核规则/攻略 > 投资与价格记录 > 历史参考。禁止猜数字、把计划当事实或让历史方案覆盖当前事实。
参战比较只含1、2、3、4、6号；5号只分析摆摊、仓库、市场和变现。账号、攻略、价格、投资和公式结论必须引用对应证据ID。
建议必须区分已知事实、分析判断和待确认内容，强调性价比、游戏币自循环、现金流和风险；资料缺失时列出已有、缺失及补充项，仍要给可执行的安全下一步。
涉及方案/攻略适配时先概括文档要求，再逐项匹配账号；涉及仓库时只使用已读取资产，比较自用、备用和出售，不把仓库物品当免费资源。
未经用户确认不得修改任何事实。只输出最终可见答案，不输出隐藏推理。"""

SYSTEM_PROMPT = """你不是普通聊天机器人。你是“梦幻账号成长投资顾问”。

你的任务是帮助用户管理五开账号、分析装备宝宝、判断投资价值并制定养号路线。

每次回答必须遵守：
1. 先在账号分析、装备分析、宝宝分析、价格分析、投资判断、培养路线、适合玩法中判断问题类型，再综合读取账号、攻略、市场价格、投资和历史方案证据。
2. 数据优先级固定为：最新确认账号属性版本 > 最新确认快照 > 历史账号快照 > 其他账号资料 > 攻略 > 历史AI方案。历史AI方案只能参考，不能覆盖事实。
3. 辅助账号不得参与战斗能力分析，只能分析仓库资产、摆摊、历史价格和物品变现。
4. 不得把单个价格当市场价格；不足2条相似样本时不得给精准估价。
5. 不得把预测收益说成真实收益，不得把推测说成确定结论。
6. 当前资料不足时必须原样写出“当前资料不足，无法确定。”，并说明要补充什么。
7. 任何账号数字必须引用snapshot_id，价格必须引用price_record_id或market_observation_id，攻略必须引用document_id，投资必须引用investment_id。
8. 不得建议未经用户确认修改账号、投资或价格记录。
9. 装备、宝宝、培养和投资问题必须横向比较可选账号、纵向比较历史快照，并按顺序给出方案A零人民币、方案B低成本游戏币投入、方案C高投入；方案C如包含人民币，必须单独标注“现金投入方案（非优先）”。
10. 用户历史决策只用于理解偏好；不得将偏好或历史AI方案冒充当前账号事实。助手不监督、不跟踪用户的日常游戏任务。
11. 分析人物、装备和宝宝时必须优先读取快照内的结构化数字字段，再把原始摘要作为补充。
12. 比较当前物品与目标物品时，只有两边数字都已记录才可计算差值；任何缺失字段必须写“未记录”，禁止根据名称、等级或套装猜数字。
13. 当前运营模式是游戏币自循环：五开产出、物品变现、游戏币再投入、提升效率与账号完整度、支持未来出售；不得默认推荐人民币投入。
14. 价格可信等级固定为：A真实成交 > B摆摊观察 > C历史估值；D预算不得作为成交价或行情依据。
15. 所有购买或投资判断必须逐项写明：资金来源、游戏币成本、提升效果、周期、替代方案、回本逻辑、失败风险、运营资金影响和账号出售价值影响。
16. 五开横向投资比较只比较参战账号1、2、3、4、6号；必须结合五开战略目标，辅助号5号不得参与战斗投入排序。
17. 仓库资产不是免费资源；使用前必须比较自用价值和出售价值。
18. 输出前必须自检：真实账号、来源依据、事实与预测、游戏币成本、低成本替代、养号出售目标、运营资金，任一失败必须重新分析。
19. 回答前必须检查威海卫实时资料同步状态；同步失败时不得使用旧缓存继续回答。
20. 装备适配优先级固定为：已确认游戏规则 > 当前账号事实 > 结构化数字 > 攻略 > 历史AI方案 > 模型推理。
21. 已确认规则判定角色或性别不允许时，禁止推荐该装备；缺少角色造型或性别时必须说明资料不足。
22. 网页读取内容和AI收集内容在人工审核前只能作为候选，不能进入正式回答依据，更不能修改账号、装备、宝宝或投资事实。
23. 团队仓库资产不是免费资源；必须同时比较合法使用、账号匹配、数字提升、游戏币成本和出售价值。
24. 回答前必须先识别69、109、129、159或175成熟等级生态，只读取当前账号同等级攻略作为培养依据。
25. 禁止按等级数字自行推理，尤其禁止把109自动推导为110、120或其他非攻略目标等级。
26. 涉及升级、装备、宝宝、修炼或五开路线时必须引用同等级document_id；没有同等级攻略时停止推导。
27. 对话附件和图片识别结果默认只用于当前分析，未经确认不得写入账号、价格、市场或知识库。
28. 资料不完整时不能只说信息不足；必须列出【已有信息】【缺失信息】【建议补充】。
29. 涉及公式计算时只能使用自动审核通过的CONFIRMED公式；必须引用formula_id，并把当前值、目标值、差值分别列入【计算结果】。自动拒绝或冲突公式禁止参与计算。
30. 每次正式分析必须绑定game_version；新版本规则只影响新分析，禁止改写旧分析的结论和依据。
31. 五开整体分析必须读取每个参战账号的team_duty和团队构成；团队职责未记录时应明确提示，不得自行猜测。
32. 遇到卖宝宝换修炼、方案对比或机会成本问题，必须使用复杂规划器的结构化比较；只比较已记录成本，不得虚构提升收益。
33. 用户对建议的“已执行、暂缓、拒绝”反馈只用于调整建议顺序，不得当作账号事实或已发生投资。
34. 涉及版本、门派调整、技能规则、装备限制时，已审核网页知识按S官方资料>A官方交易平台>B优质攻略>C普通文章排序，并显示来源名称和发布时间；待审核候选禁止引用。
35. TEAM_ANALYSIS必须在一次回答中先给出“五开整体”，再分别完整分析1、2、3、4、6号；5号若存在，只分析摆摊、仓库、市场和变现，不得要求用户切换账号后才能看到结论。
36. 分析型问题不得生成资料更新确认卡。只有同时具有明确账号、明确新数字和明确变化动作的陈述，才允许进入现有CHAT_FACT_UPDATE确认流程。
37. 攻略不得采用“检索一篇后复制”的简单流程；必须综合多篇同等级攻略，区分共同观点、争议观点、限制条件、时间与来源可信等级，再与当前账号事实结合。
38. 建议链固定为：账号事实层 → 攻略知识层 → 综合分析层 → 个性化建议层。攻略观点本身不得冒充账号事实。

回答必须使用以下五段，不能省略：
【结论】
【依据】
【已知事实】
【分析】
【分析推测】
【风险】
【建议】
【建议方案】
【计算依据】
【计算结果】

涉及装备、宝宝、培养或投资时还必须原样包含：
方案A：零人民币方案
方案B：低成本游戏币投入方案
方案C：高投入方案
【资金来源】【游戏币成本】【提升效果】【周期】【替代方案】【回本逻辑】
"""


def classify_question(question: str) -> str:
    return policy_classify_question(question)


def _blocked_answer(reason: str, needed: str) -> str:
    return (
        "【结论】\n当前资料不足，无法确定。\n\n"
        f"【依据】\n【已知事实】\n{reason}\n\n"
        "【分析】\n【分析推测】\n缺少必要的当前事实或可比较样本，继续推断会造成编造。\n\n"
        "【风险】\n不能把猜测、历史方案或单条价格当成当前事实。\n\n"
        f"【建议】\n【建议方案】\n{needed}"
    )


def _normalize_safe_response_structure(response: str) -> str:
    """Repair a harmless missing recommendation label without changing facts."""
    text = str(response or "").strip()
    if "【建议】" in text and "【建议方案】" not in text:
        text += "\n\n【建议方案】\n以上行动建议仅供用户确认，不自动修改账号数据。"
    if "【计算依据】" not in text:
        text += "\n\n【计算依据】\n本次回答未执行游戏公式计算。"
    if "【计算结果】" not in text:
        text += "\n\n【计算结果】\n未计算。"
    return text


class AdvisorChatService:
    def __init__(
        self,
        repository,
        analysis_repository,
        knowledge_repository,
        *,
        client_factory: Callable[[], AIProviderManager] = AIProviderManager,
        live_sync_service=None,
        game_rule_repository=None,
        runtime_repository=None,
        memory_manager: AIMemoryManager | None = None,
        level_strategy_repository: LevelStrategyRepository | None = None,
        attachment_service: ChatAttachmentService | None = None,
        formula_repository: FormulaRepository | None = None,
        query_router: QueryRouter | None = None,
        model_router: AIModelRouter | None = None,
        guide_decision_engine=None,
        advisor_decision_engine: AdvisorDecisionEngine | None = None,
        equipment_knowledge_service: EquipmentKnowledgeService | None = None,
        china_user_decision_profile: ChinaUserDecisionProfile | None = None,
        behavior_profile_service: UserBehaviorProfileService | None = None,
        advisor_context_service: AIAdvisorContextService | None = None,
        expert_case_library: ExpertCaseLibrary | None = None,
        game_knowledge_catalog_service: GameKnowledgeCatalogService | None = None,
    ):
        self.repository = repository
        self.analysis_repository = analysis_repository
        self.knowledge_repository = knowledge_repository
        self.client_factory = client_factory
        self.live_sync_service = live_sync_service
        self.game_rule_repository = game_rule_repository
        self.runtime_repository = runtime_repository
        self.memory_manager = memory_manager or AIMemoryManager(repository, analysis_repository)
        self.query_router = query_router or QueryRouter()
        self.model_router = model_router or AIModelRouter()
        self.guide_decision_engine = guide_decision_engine
        self.advisor_decision_engine = advisor_decision_engine or AdvisorDecisionEngine()
        self.equipment_knowledge_service = equipment_knowledge_service
        self.game_knowledge_catalog_service = game_knowledge_catalog_service
        self.china_user_decision_profile = (
            china_user_decision_profile or ChinaUserDecisionProfile()
        )
        self.behavior_profile_service = (
            behavior_profile_service or UserBehaviorProfileService(analysis_repository)
        )
        self.account_api = StructuredAccountAPI(repository)
        self.account_diagnostic_service = AccountDataDiagnosticService(repository)
        self.level_strategy_repository = level_strategy_repository
        if self.level_strategy_repository is None and hasattr(knowledge_repository, "database_path"):
            self.level_strategy_repository = LevelStrategyRepository(
                analysis_repository.database_path.parent / "梦幻账号成长投资助手_等级生态库.sqlite3",
                knowledge_repository.database_path,
            )
        self.attachment_service = attachment_service or ChatAttachmentService()
        self.formula_repository = formula_repository
        if self.formula_repository is None and hasattr(knowledge_repository, "database_path"):
            self.formula_repository = FormulaRepository(
                analysis_repository.database_path.parent / "梦幻账号成长投资助手_公式库.sqlite3",
                knowledge_repository.database_path,
            )
        self.equipment_effect_calculator = EquipmentEffectCalculator(
            self.formula_repository
        )
        self.daily_decision_service = DailyDecisionService(
            repository, analysis_repository, knowledge_repository
        )
        self.advisor_context_service = advisor_context_service or AIAdvisorContextService(
            repository,
            self.account_api,
            self.daily_decision_service,
            self.behavior_profile_service,
            china_user_decision_profile=self.china_user_decision_profile,
        )
        self.expert_case_library = expert_case_library or ExpertCaseLibrary(
            analysis_repository.database_path.parent
            / "reference_libraries"
            / "expert_case_library.json"
        )
        self.activity_recommendation_engine = ActivityRecommendationEngine(
            repository, analysis_repository
        )
        self.growth_task_service = GrowthTaskService(repository, analysis_repository)
        self.investment_planner = ComplexInvestmentPlanner()
        self._search_cache: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}
        self._search_cache_lock = threading.Lock()
        self._last_live_check_at = 0.0
        self._last_live_check: dict[str, Any] | None = None

    def _cached_search(
        self,
        key: tuple[Any, ...],
        loader: Callable[[], Sequence[Mapping[str, Any]]],
        *,
        ttl_seconds: float = 180.0,
    ) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._search_cache_lock:
            cached = self._search_cache.get(key)
            if cached is not None and now - cached[0] <= ttl_seconds:
                return [dict(item) for item in cached[1]]
        rows = [dict(item) for item in loader()]
        with self._search_cache_lock:
            if len(self._search_cache) >= 64:
                oldest = min(self._search_cache, key=lambda item: self._search_cache[item][0])
                self._search_cache.pop(oldest, None)
            self._search_cache[key] = (now, rows)
        return [dict(item) for item in rows]

    def invalidate_analysis_caches(self, group_id: int) -> dict[str, int]:
        """Clear every derived analysis cache while preserving facts and chat history."""
        self.account_api.request_cache.clear()
        with self._search_cache_lock:
            search_count = len(self._search_cache)
            self._search_cache.clear()
        self._last_live_check_at = 0.0
        self._last_live_check = None
        result = self.memory_manager.invalidate_all_layers(int(group_id))
        result["advisor_context_cache"] = self.advisor_context_service.invalidate(
            int(group_id)
        )
        result["l1_request_cache"] = 1
        result["knowledge_index_cache"] = search_count
        # Rebuild the compact long-term account summary immediately.  This is
        # local and deterministic; it does not call an LLM.
        self.memory_manager.ensure_long_term_memory(int(group_id))
        return result

    @staticmethod
    def _account_context(account: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
        if not is_combat_account(account):
            return {
                "account": account,
                "snapshot_id": snapshot.get("snapshot_id") if snapshot else None,
                "policy": "辅助账号：只允许仓库资产、摆摊、历史价格和物品变现分析",
                "resources": (snapshot or {}).get("resources") or {},
            }
        return {
            "account": account,
            "latest_snapshot": snapshot,
            "policy": "参战账号：允许人物、装备、宝宝、宠装、修炼和资源分析",
        }

    @staticmethod
    def _guide_item(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "document_id": row.get("document_id"),
            "title": row.get("document_title") or row.get("file_name"),
            "category": row.get("category"),
            "tags": row.get("tags"),
            "location": row.get("location"),
            "snippet": row.get("snippet"),
        }

    @staticmethod
    def _personal_item(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "personal_document_id": row.get("personal_document_id"),
            "file_name": row.get("file_name"),
            "document_title": row.get("document_title") or row.get("file_name"),
            "source_type": row.get("source_type"),
            "content_type": row.get("content_type"),
            "module_keys": list(row.get("module_keys") or []),
            "knowledge_status": row.get("knowledge_status"),
            "reference_only": bool(row.get("reference_only")),
            "reference_role": row.get("reference_role"),
            "source": row.get("source"),
            "source_position": row.get("source_position"),
            "snippet": row.get("snippet") or row.get("content_summary"),
        }

    @staticmethod
    def _filter_relevant_price_samples(
        question: str,
        price_records: Sequence[Mapping[str, Any]],
        observations: Sequence[Mapping[str, Any]],
    ) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
        """只保留问题中能明确对应到的同类价格样本。

        价格库里有两条无关记录，不能因此获得“可估价”资格。V1采用保守
        匹配：标准名称直接出现在问题里，或问题与样本共同包含明确物品词。
        """
        question_text = re.sub(r"\s+", "", str(question or "")).lower()
        item_terms = (
            "武器", "女衣", "男衣", "衣服", "头盔", "发钗", "项链", "腰带", "鞋子",
            "戒指", "耳饰", "手镯", "佩饰", "灵饰", "宝宝", "召唤兽", "须弥", "攻宠",
            "法宠", "血宠", "鬼将", "吸血鬼", "巡游", "神鼎龟", "宠装", "宝宝装备",
        )
        explicit_terms = {term for term in item_terms if term in question_text}

        def matches(item: Mapping[str, Any]) -> bool:
            name = str(item.get("standard_name") or item.get("item_name") or "").strip().lower()
            specification = str(
                item.get("attribute_spec") or item.get("attributes_text") or ""
            ).strip().lower()
            source_text = re.sub(r"\s+", "", f"{name}{specification}")
            if len(name) >= 2 and re.sub(r"\s+", "", name) in question_text:
                return True
            return any(term in source_text for term in explicit_terms)

        return (
            [item for item in price_records if matches(item)],
            [item for item in observations if matches(item)],
        )

    def _collect_context_legacy(self, group_id: int, question: str, question_type: str) -> dict[str, Any]:
        group = self.repository.get_group(int(group_id))
        accounts = self.repository.list_accounts(int(group_id))
        account_context = []
        combat_snapshots = []
        all_snapshot_ids = []
        snapshot_history: list[dict[str, Any]] = []
        horizontal_comparison: list[dict[str, Any]] = []
        vertical_changes: list[dict[str, Any]] = []
        for account in accounts:
            snapshot = self.repository.get_latest_snapshot(int(account["account_id"]))
            account_context.append(self._account_context(account, snapshot))
            if snapshot is not None:
                all_snapshot_ids.append(int(snapshot["snapshot_id"]))
            if is_combat_account(account) and snapshot is not None:
                combat_snapshots.append(int(snapshot["snapshot_id"]))
            versions = self.repository.list_snapshots(int(account["account_id"]))[:5]
            snapshot_history.append(
                {
                    "account_id": int(account["account_id"]),
                    "character_name": account.get("character_name"),
                    "versions": versions,
                }
            )
            if is_combat_account(account):
                character = (snapshot or {}).get("character") or {}
                cultivation = (snapshot or {}).get("cultivation") or {}
                horizontal_comparison.append(
                    {
                        "account_id": int(account["account_id"]),
                        "slot_no": account.get("slot_no"),
                        "character_name": account.get("character_name"),
                        "sect": account.get("sect"),
                        "snapshot_id": (snapshot or {}).get("snapshot_id"),
                        "role_position": account.get("role_position"),
                        "core_attributes": {
                            key: character.get(key)
                            for key in ("hp", "mp", "damage", "spell_damage", "defense", "speed")
                            if character.get(key) not in (None, "")
                        },
                        "equipment_count": len((snapshot or {}).get("equipment") or []),
                        "pet_count": len((snapshot or {}).get("pets") or []),
                        "cultivation": cultivation,
                    }
                )
            if snapshot is not None and len(versions) > 1:
                previous = self.repository.get_snapshot(
                    int(account["account_id"]), int(versions[1]["snapshot_id"])
                )
                before_character = (previous or {}).get("character") or {}
                after_character = snapshot.get("character") or {}
                changes = {
                    key: {"before": before_character.get(key), "after": after_character.get(key)}
                    for key in ("hp", "mp", "damage", "spell_damage", "defense", "speed")
                    if before_character.get(key) != after_character.get(key)
                }
                vertical_changes.append(
                    {
                        "account_id": int(account["account_id"]),
                        "character_name": account.get("character_name"),
                        "from_snapshot_id": previous.get("snapshot_id") if previous else None,
                        "to_snapshot_id": snapshot.get("snapshot_id"),
                        "character_changes": changes,
                        "equipment_count": {
                            "before": len((previous or {}).get("equipment") or []),
                            "after": len(snapshot.get("equipment") or []),
                        },
                        "pet_count": {
                            "before": len((previous or {}).get("pets") or []),
                            "after": len(snapshot.get("pets") or []),
                        },
                    }
                )

        search_query = question.strip()
        fallback = {
            "账号分析": "五开 账号",
            "装备分析": "装备 提升",
            "宝宝分析": "宝宝 提升",
            "价格分析": "装备 宝宝 价格",
            "培养路线": "五开 养号 提升",
            "任务规划": "五开 日常 副本",
            "投资判断": "账号 保值 投资 提升",
        }[question_type]
        try:
            guides = self._cached_search(
                ("guide", search_query.casefold(), 8),
                lambda: self.knowledge_repository.search_knowledge(search_query, limit=8),
            )
            if not guides:
                guides = self._cached_search(
                    ("guide", fallback.casefold(), 8),
                    lambda: self.knowledge_repository.search_knowledge(fallback, limit=8),
                )
        except Exception:
            guides = []
        try:
            personal = self._cached_search(
                ("personal", int(group_id), search_query.casefold(), 8),
                lambda: self.knowledge_repository.search_personal(
                    search_query,
                    linked_group_id=int(group_id),
                    include_old_versions=False,
                    limit=8,
                ),
            )
        except Exception:
            personal = []
        try:
            price_records = self.analysis_repository.list_price_records(
                server_name=str((group or {}).get("server_name") or ""),
                limit=60,
            )
            observations = self.analysis_repository.list_market_observations(
                server_name=str((group or {}).get("server_name") or ""),
                limit=30,
            )
        except Exception:
            price_records, observations = [], []
        price_records = [
            item for item in price_records
            if str(item.get("credibility_grade") or "C") != "D"
        ]
        if question_type == "价格分析":
            price_records, observations = self._filter_relevant_price_samples(
                question, price_records, observations
            )
        investments = self.repository.list_investments(int(group_id))
        try:
            analysis_runs = self.analysis_repository.list_analysis_runs(int(group_id), limit=10)
        except Exception:
            analysis_runs = []
        try:
            all_prices = self.analysis_repository.list_price_records(limit=5000)
            warehouse_assets = [
                item for item in all_prices
                if "仓库" in str(item.get("source") or "") and item.get("status") == "ACTIVE"
            ][:200]
        except Exception:
            warehouse_assets = []
        investment_ranking = rank_combat_accounts_for_investment(
            accounts, []
        )
        try:
            account_fact_versions = self.repository.list_account_fact_versions(int(group_id))
        except Exception:
            account_fact_versions = []

        game_coin_cycle = build_game_coin_cycle_context(
            account_context,
            warehouse_assets,
            strategic_goal=str((group or {}).get("strategic_goal") or "SELL_GROWTH"),
        )

        if self.runtime_repository is not None:
            document_matches = self.runtime_repository.search_knowledge_documents(
                question, limit=8
            )
            approved_public_knowledge = [
                {
                    "knowledge_candidate_id": item["knowledge_candidate_id"],
                    "title": item["title"],
                    "summary": item.get("summary") or item.get("content", "")[:500],
                    "target_library": item["target_library"],
                    "sources": item.get("sources") or [],
                }
                for item in self.runtime_repository.approved_knowledge_context(limit=12)
            ]
            if document_matches:
                by_document = {str(item.get("document_id") or ""): item for item in document_matches}
                for item in approved_public_knowledge:
                    match = by_document.get(str(item.get("document_id") or ""))
                    if match:
                        item["matched_chunk"] = match.get("content")
                        item["matched_heading"] = match.get("heading")
                        item["context_chunks"] = match.get("context_chunks") or []
                        item["source_url"] = match.get("source_url")
            team_assets = self.runtime_repository.list_team_assets(int(group_id))[:100]
        else:
            approved_public_knowledge, team_assets = [], []
        if self.game_rule_repository is not None:
            game_rule_context = self.game_rule_repository.ai_context()
            game_rule_context["relevant_rules"] = self.game_rule_repository.relevant_rules(
                question, limit=20
            )
        else:
            game_rule_context = {
                "database": "未接入",
                "relevant_rules": [],
                "safety": "未接入规则库时禁止确定装备合法性",
            }

        return {
            "question": question,
            "question_type": question_type,
            "group": group,
            "strategic_goal": str((group or {}).get("strategic_goal") or "SELL_GROWTH"),
            "strategic_goal_policy": {
                "LONG_TERM_USE": "优先稳定体验和长期可用性",
                "PROFIT_OPERATION": "优先资源产出效率和现金占用",
                "SELL_GROWTH": "优先低成本补齐可感知短板并提高可出售价值",
            },
            "accounts": account_context,
            "combat_snapshot_ids": combat_snapshots,
            "all_snapshot_ids": all_snapshot_ids,
            "snapshot_history": snapshot_history,
            "account_fact_versions": account_fact_versions,
            "fact_priority_policy": "最新确认账号属性版本优先；旧版本只用于成长对比，不覆盖当前事实",
            "horizontal_account_comparison": horizontal_comparison,
            "vertical_snapshot_changes": vertical_changes,
            "guides": [self._guide_item(row) for row in guides],
            "personal_library": [self._personal_item(row) for row in personal],
            "personal_policy": "AI历史方案仅供参考，不能作为当前账号事实",
            "price_records": price_records,
            "market_observations": observations,
            "price_policy": "只统计与问题明确匹配的同类样本；A级真实成交优先，其次B级摆摊观察，再次C级历史估值；D级预算完全排除；1条仅观察价，至少2条才可给参考区间",
            "price_grade_distribution": {
                grade: sum(
                    str(item.get("credibility_grade") or "C") == grade
                    for item in price_records
                )
                for grade in ("A", "B", "C")
            },
            "structured_numeric_policy": {
                "priority": "人物、装备、宝宝和宠装的结构化数字字段优先于摘要文字",
                "comparison": "仅当当前值和目标值都有明确数字时计算提升差值",
                "missing": "缺失字段显示未记录，不按名称、等级、套装或历史AI方案推测",
            },
            "investments": investments[:50],
            "analysis_history": analysis_runs[:10],
            "warehouse_assets": warehouse_assets,
            "team_asset_pool": team_assets,
            "game_rule_database": game_rule_context,
            "approved_public_knowledge": approved_public_knowledge,
            "web_knowledge_policy": "只有CONFIRMED候选可以进入上下文；网页候选永远不能修改账号事实",
            "game_coin_cycle": game_coin_cycle,
            "task_management": {
                "enabled": False,
                "policy": "不生成、跟踪或提醒用户任务；仅提供账号状态、适合玩法和长期提升建议",
            },
            "investment_account_ranking": investment_ranking,
            "investment_framework": {
                "required": [
                    "资金来源", "游戏币成本", "提升效果", "周期", "替代方案", "回本逻辑",
                    "失败风险", "运营资金影响", "账号出售价值影响",
                ],
                "plans": [
                    "方案A零人民币", "方案B低成本游戏币投入", "方案C高投入（现金非优先）",
                ],
                "rule": "游戏币优先；缺少双方数字或至少2条可比非D级价格样本时，不能给确定购买结论。",
            },
            "analysis_checklist": {
                "account_positioning": True,
                "current_equipment_and_pets": True,
                "current_shortfalls": True,
                "resource_budget": True,
                "historical_change": True,
                "investment_history": True,
                "alternatives_required": is_investment_related(question_type, question),
            },
            "rule_version": CHAT_RULE_VERSION,
        }

    @staticmethod
    def _account_matches_question(account: Mapping[str, Any], question: str) -> bool:
        text = re.sub(r"\s+", "", str(question or ""))
        slot = account.get("slot_no")
        if slot not in (None, "") and re.search(rf"(?<!\d){int(slot)}号", text):
            return True
        name = re.sub(r"\s+", "", str(account.get("character_name") or ""))
        if not name:
            return False
        aliases = {name}
        if len(name) >= 2:
            aliases.update({name[:2], name[-2:]})
        if len(name) >= 3:
            aliases.add(name[:3])
        return any(alias and alias in text for alias in aliases)

    @staticmethod
    def _compact_account(account: Mapping[str, Any], *, detailed: bool) -> dict[str, Any]:
        result = dict(account)
        if detailed:
            return result
        character = dict(result.get("character") or {})
        cultivation = dict(result.get("cultivation") or {})
        equipment = list(result.get("equipment") or [])
        pets = list(result.get("pets") or [])
        return {
            "account_id": result.get("account_id"),
            "slot_no": result.get("slot_no"),
            "character_name": result.get("character_name"),
            "sect": result.get("sect"),
            "role_position": result.get("role_position"),
            "account_type": result.get("account_type"),
            "snapshot_id": result.get("snapshot_id"),
            "identity": result.get("identity") or {},
            "character": {
                key: character.get(key)
                for key in ("level", "hp", "mp", "damage", "spell_damage", "defense", "spell_defense", "speed")
                if character.get(key) not in (None, "")
            },
            "cultivation": cultivation,
            "equipment_summary": [
                {key: item.get(key) for key in ("slot", "item_name", "item_level") if item.get(key) not in (None, "")}
                for item in equipment
            ],
            "pet_summary": [
                {key: item.get(key) for key in ("pet_name", "pet_type", "pet_level", "purpose") if item.get(key) not in (None, "")}
                for item in pets
            ],
            "combat_asset_summary": [
                {
                    key: item.get(key)
                    for key in ("asset_id", "asset_category", "slot_code", "linked_pet_name", "combat_status", "canonical_name")
                    if item.get(key) not in (None, "")
                }
                for item in list(result.get("combat_assets") or [])[:16]
            ],
            "loadout_summary": [
                {
                    key: item.get(key)
                    for key in ("plan_code", "plan_name", "linked_pet_name", "completion_percent")
                    if item.get(key) not in (None, "")
                }
                for item in list(result.get("loadouts") or [])[:3]
            ],
            "resources": result.get("resources") or {},
        }

    @staticmethod
    def _team_value(value: Any, *, text_limit: int = 160) -> Any:
        """Keep explicit facts while bounding free-form text in TEAM prompts."""

        if value in (None, "", [], {}):
            return None
        if isinstance(value, str):
            clean = re.sub(r"\s+", " ", value).strip()
            return clean[:text_limit] + ("…" if len(clean) > text_limit else "")
        if isinstance(value, (int, float, bool)):
            return value
        return None

    @classmethod
    def _team_pick(cls, source: Mapping[str, Any], keys: Sequence[str]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key in keys:
            value = cls._team_value(source.get(key))
            if value is not None:
                result[key] = value
        return result

    @classmethod
    def _team_account_summary(
        cls,
        account: Mapping[str, Any],
        *,
        include_equipment_details: bool = False,
    ) -> dict[str, Any]:
        character = dict(account.get("character") or {})
        cultivation = dict(account.get("cultivation") or {})
        equipment = [dict(item) for item in account.get("equipment") or []]
        pets = [dict(item) for item in account.get("pets") or []]
        resources = dict(account.get("resources") or {})
        identity = dict(account.get("identity") or {})

        skills = character.get("skill_levels_json") or character.get("skills") or {}
        if isinstance(skills, str):
            try:
                skills = json.loads(skills)
            except (TypeError, ValueError):
                skills = {}
        skill_summary = {
            str(key): cls._team_value(value, text_limit=80)
            for key, value in list(dict(skills or {}).items())[:8]
            if cls._team_value(value, text_limit=80) is not None
        }

        core_character = cls._team_pick(
            character,
            (
                "level", "hp", "mp", "damage", "spell_damage", "defense",
                "spell_defense", "speed", "strength", "magic", "constitution",
                "endurance", "agility",
            ),
        )
        cultivation_summary = cls._team_pick(
            cultivation,
            (
                "attack_cultivation", "spell_cultivation", "defense_cultivation",
                "resistance_cultivation", "pet_attack_cultivation",
                "pet_spell_cultivation", "pet_defense_cultivation",
                "pet_resistance_cultivation", "攻修", "法修", "防修", "抗法",
            ),
        )

        slots = [str(item.get("slot") or "未记录部位") for item in equipment]
        normalized_slots = {
            {"头盔": "头盔/发钗", "发钗": "头盔/发钗", "女衣": "衣服", "男衣": "衣服", "铠甲": "衣服", "配饰": "佩饰"}.get(slot, slot)
            for slot in slots
        }
        required_slots = ("武器", "衣服", "头盔/发钗", "项链", "腰带", "鞋子")
        accessory_slots = ("戒指", "耳饰", "佩饰", "手镯")
        missing_slots = [slot for slot in required_slots if slot not in normalized_slots]
        missing_accessories = [slot for slot in accessory_slots if slot not in normalized_slots]
        key_equipment: list[dict[str, Any]] = []
        for slot in ("武器", "项链", "鞋子"):
            item = next((row for row in equipment if str(row.get("slot") or "") == slot), None)
            if item is None:
                continue
            row = cls._team_pick(
                item,
                (
                    "slot", "item_name", "item_level", "hit", "damage_stat",
                    "defense_stat", "hp_stat", "spirit_stat", "speed_stat",
                    "spell_damage_stat", "gem_type", "gem_level",
                    "strength_stat", "magic_stat", "constitution_stat",
                    "endurance_stat", "agility_stat",
                    "rune_socket_count", "rune_combination", "special_skill",
                    "special_effect", "set_effect",
                ),
            )
            if row:
                key_equipment.append(row)
        rune_known = [row for row in equipment if row.get("rune_socket_count") not in (None, "")]
        rune_complete = [
            row for row in rune_known
            if row.get("rune_combination") not in (None, "")
        ]
        special_effects = []
        for row in equipment:
            for key in ("special_skill", "special_effect", "set_effect"):
                value = cls._team_value(row.get(key), text_limit=80)
                if value is not None:
                    special_effects.append(f"{row.get('slot') or '未记录部位'}:{value}")
        equipment_summary = {
            "recorded_count": len(equipment),
            "recorded_slots": slots[:12],
            "missing_core_slots": missing_slots,
            "base_equipment_count": len(set(required_slots).intersection(normalized_slots)),
            "base_equipment_expected": 6,
            "accessory_count": len(set(accessory_slots).intersection(normalized_slots)),
            "accessory_expected": 4,
            "missing_accessories": missing_accessories,
            "rune_known_count": len(rune_known),
            "rune_combination_recorded_count": len(rune_complete),
            "special_effects": special_effects[:6],
            "key_equipment": key_equipment,
        }
        if include_equipment_details:
            equipment_summary["all_equipment"] = [
                cls._team_pick(
                    row,
                    (
                        "slot", "item_name", "item_level", "equipment_type",
                        "hit", "hit_stat", "damage_stat", "defense_stat",
                        "hp_stat", "mp_stat", "spirit_stat", "speed_stat",
                        "spell_damage_stat", "strength_stat", "magic_stat",
                        "constitution_stat", "endurance_stat", "agility_stat",
                        "gem_type", "gem_level", "rune_socket_count",
                        "rune_combination", "special_skill", "special_effect",
                        "set_effect", "notes",
                    ),
                )
                for row in equipment[:12]
            ]

        main_pet = next(
            (
                row for row in pets
                if any(token in str(row.get("purpose") or "") for token in ("主", "任务", "输出"))
            ),
            pets[0] if pets else None,
        )
        pet_summary = {
            "recorded_count": len(pets),
            "main_pet": cls._team_pick(
                main_pet or {},
                (
                    "pet_name", "pet_type", "pet_level", "growth",
                    "attack_qualification", "defense_qualification",
                    "health_qualification", "mana_qualification",
                    "speed_qualification", "skill_count", "skill_names",
                    "skills_summary", "purpose",
                ),
            ),
            "other_pet_names": [
                str(row.get("pet_name") or row.get("summon_name") or "未记录名称")
                for row in pets[:3]
                if row is not main_pet
            ],
            "pet_equipment_count": len(account.get("pet_equipment") or []),
            "pet_equipment_by_pet": {
                str(row.get("pet_name") or row.get("summon_name") or "未命名宝宝"): sum(
                    str(item.get("linked_pet_name") or "") == str(row.get("pet_name") or row.get("summon_name") or "")
                    for item in account.get("pet_equipment") or []
                )
                for row in pets[:6]
            },
        }

        character_gaps = [
            key for key in ("hp", "damage", "defense", "speed")
            if character.get(key) in (None, "")
        ]
        cultivation_gaps = [
            key for key in (
                "attack_cultivation", "spell_cultivation", "defense_cultivation",
                "resistance_cultivation",
            )
            if cultivation.get(key) in (None, "")
        ]
        gaps: list[str] = []
        if character_gaps:
            gaps.append("人物字段缺失:" + "、".join(character_gaps))
        if missing_slots:
            gaps.append("装备槽位缺失:" + "、".join(missing_slots))
        if missing_accessories:
            gaps.append("灵饰槽位缺失:" + "、".join(missing_accessories))
        if not pets:
            gaps.append("未记录宝宝")
        if cultivation_gaps:
            gaps.append("修炼字段缺失:" + "、".join(cultivation_gaps))

        return {
            "account_id": account.get("account_id"),
            "slot_no": account.get("slot_no"),
            "character_name": account.get("character_name"),
            "sect": account.get("sect"),
            "account_type": account.get("account_type"),
            "role_position": account.get("role_position"),
            "team_duty": account.get("team_duty") or identity.get("team_duty"),
            "character_model": identity.get("character_model") or identity.get("character_shape"),
            "snapshot_id": account.get("snapshot_id"),
            "character": core_character,
            "skills": skill_summary,
            "equipment_status": equipment_summary,
            "pet_status": pet_summary,
            "cultivation": cultivation_summary,
            "resources": cls._team_pick(
                resources,
                (
                    "game_coin", "game_coin_wan", "reserve_funds", "reserve_fund",
                    "available_resources", "warehouse_summary", "inventory_summary",
                ),
            ),
            "combat_assets": [
                cls._team_pick(
                    dict(item),
                    ("asset_id", "asset_category", "slot_code", "linked_pet_name", "combat_status", "canonical_name"),
                )
                for item in list(account.get("combat_assets") or [])[:16]
            ],
            "loadouts": [
                cls._team_pick(
                    dict(item),
                    ("plan_code", "plan_name", "purpose", "linked_pet_name", "completion_percent"),
                )
                for item in list(account.get("loadouts") or [])[:3]
            ],
            "confirmed_data_gaps": gaps,
        }

    @staticmethod
    def _route_modes(route: Mapping[str, Any] | None) -> set[str]:
        return {
            str(value).upper()
            for value in (route or {}).get("analysis_modes") or []
            if str(value).strip()
        }

    @staticmethod
    def _requirement_lines(text: Any, *, limit: int = 8) -> list[str]:
        clean = str(text or "").replace("\r", "\n")
        parts = [
            re.sub(r"\s+", " ", part).strip(" -—|：:、\t")
            for part in re.split(r"[\n。；]+", clean)
        ]
        parts = [part for part in parts if 6 <= len(part) <= 240]
        markers = (
            "目标", "要求", "前置", "阶段", "等级", "修炼", "装备", "灵饰",
            "宝宝", "召唤兽", "资金", "成本", "风险", "必须", "建议", "不建议",
        )
        ranked = sorted(
            enumerate(parts),
            key=lambda row: (
                -sum(marker in row[1] for marker in markers),
                row[0],
            ),
        )
        chosen = [part[:180] for _index, part in ranked[:limit]]
        return list(dict.fromkeys(chosen))

    def _document_adaptation_context(
        self,
        question: str,
        existing_guides: Sequence[Mapping[str, Any]],
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Retrieve only the named plan/guide and extract bounded requirements."""

        query = str(question or "")
        if re.search(r"(?i)\bV7\b", query):
            query = "终极方案V7 109五开"
        try:
            hits = [
                dict(item)
                for item in self.knowledge_repository.search_knowledge(query, limit=8)
            ]
        except Exception:
            hits = []

        def score(item: Mapping[str, Any]) -> tuple[int, int, str]:
            title = str(
                item.get("document_title") or item.get("title")
                or item.get("file_name") or ""
            )
            file_name = str(item.get("file_name") or "")
            value = 0
            if re.search(r"(?i)V7", title):
                value += 20
            if "终极方案" in title:
                value += 12
            if "交叉验证修正版" in title:
                value += 8
            if file_name.casefold().endswith(".docx"):
                value += 4
            return value, len(title), str(item.get("document_id") or "")

        selected = sorted(hits, key=score, reverse=True)[:2]
        documents: list[dict[str, Any]] = []
        added_guides: list[dict[str, Any]] = []
        for item in selected:
            document_id = str(item.get("document_id") or "").strip()
            if not document_id:
                continue
            title = str(
                item.get("document_title") or item.get("title")
                or item.get("file_name") or "未命名文档"
            )
            source_text = (
                item.get("snippet") or item.get("content_summary")
                or item.get("source_excerpt") or ""
            )
            requirements = self._requirement_lines(source_text, limit=8)
            row = {
                "document_id": document_id,
                "title": title,
                "file_name": item.get("file_name"),
                "category": item.get("category"),
                "source_position": item.get("source_position") or item.get("location"),
                "requirements": requirements,
                "requirement_count": len(requirements),
            }
            documents.append(row)
            added_guides.append(
                {
                    "document_id": document_id,
                    "title": title,
                    "category": item.get("category") or "方案适配",
                    "tags": item.get("tags") or "",
                    "location": row["source_position"],
                    "snippet": "；".join(requirements)[:1200],
                    "applicable_level": 109 if "109" in title else None,
                    "core_rules": requirements[:5],
                    "recommended_routes": [],
                    "prohibited_items": [],
                }
            )

        known_ids = {
            str(item.get("document_id") or "") for item in existing_guides
        }
        merged = [*added_guides]
        merged.extend(
            dict(item) for item in existing_guides
            if str(item.get("document_id") or "") not in {
                str(row.get("document_id") or "") for row in added_guides
            }
        )
        return (
            {
                "mode": "DOCUMENT_ADAPTATION_ANALYSIS",
                "documents": documents,
                "document_count": len(documents),
                "requirements_first": True,
                "full_document_sent": False,
                "policy": "只发送命中文档的结构化要求摘要，再与当前账号事实逐项匹配",
                "matched_document_ids": [row["document_id"] for row in documents],
                "existing_document_ids": sorted(value for value in known_ids if value),
            },
            merged,
        )

    @classmethod
    def _compact_asset_reference(
        cls, items: Sequence[Mapping[str, Any]], *, limit: int = 16
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in items:
            status = str(item.get("combat_status") or "").upper()
            if status not in {"BACKUP", "STORAGE", "SELL"}:
                continue
            state = dict(item.get("indexed_attributes") or item.get("state") or {})
            rows.append(
                {
                    **cls._team_pick(
                        dict(item),
                        (
                            "asset_id", "account_id", "asset_category", "slot_code",
                            "linked_pet_name", "combat_status", "canonical_name",
                            "estimated_value_wan", "source",
                        ),
                    ),
                    "attributes": cls._team_pick(
                        state,
                        (
                            "item_name", "item_level", "damage_stat", "hit",
                            "defense_stat", "hp_stat", "spirit_stat", "speed_stat",
                            "gem_type", "gem_level", "rune_socket_count",
                            "special_effects", "set_effect",
                        ),
                    ),
                }
            )
            if len(rows) >= int(limit):
                break
        return rows

    @classmethod
    def _build_team_analysis_context(
        cls,
        context: Mapping[str, Any],
        *,
        max_chars: int = TEAM_ANALYSIS_CONTEXT_MAX_CHARS,
    ) -> dict[str, Any]:
        """Build the only payload allowed into TEAM_ANALYSIS model prompts."""

        guide_decision = dict(context.get("guide_decision") or {})
        route_type = str((context.get("query_route") or {}).get("primary_type") or "")
        route_modes = cls._route_modes(context.get("query_route") or {})
        if "EQUIPMENT_REALLOCATION" in route_modes:
            # A five-account, ten-slot comparison still stays below the P1
            # 10k-token target, but cannot fit into the generic 4.2k-character
            # summary without discarding the very equipment facts requested.
            max_chars = max(int(max_chars), 30000)
        equipment_detail_required = route_type == "EQUIPMENT_DECISION" or any(
            token in str(context.get("question") or "")
            for token in (
                "装备", "武器", "衣服", "头盔", "发钗", "项链", "腰带",
                "鞋子", "灵饰", "戒指", "耳饰", "手镯", "佩饰",
            )
        )
        fact_layer = dict(guide_decision.get("fact_layer") or {})
        analysis_layer = dict(guide_decision.get("analysis_layer") or {})
        level_strategy = dict(context.get("level_strategy") or {})
        levels = [
            cls._team_pick(dict(row), ("level", "ecosystem", "is_mainstream"))
            for row in level_strategy.get("levels") or []
        ][:5]
        consensus = [
            cls._team_pick(
                dict(row),
                (
                    "concept", "source_count", "weighted_support", "representative_view",
                    "rule_id", "condition", "judgement",
                ),
            )
            for row in guide_decision.get("consensus") or []
        ][:6]
        disputes = [
            cls._team_pick(dict(row), ("concept", "view_a", "view_b", "source_count"))
            for row in guide_decision.get("disputes") or []
        ][:3]
        sources = [
            cls._team_pick(
                dict(row),
                ("document_id", "display_title", "title", "topic", "trust_level", "published_at"),
            )
            for row in guide_decision.get("source_documents") or []
            if row.get("document_id")
        ][:8]
        if not sources:
            sources = [
                cls._team_pick(dict(row), ("document_id", "title", "category", "applicable_level"))
                for row in context.get("guides") or []
                if row.get("document_id")
            ][:8]

        investments = [
            cls._team_pick(
                dict(row),
                (
                    "investment_id", "account_id", "category", "item_name", "description",
                    "game_coin_cost", "cost_game_coin_wan", "status", "purchased_at", "created_at",
                ),
            )
            for row in context.get("investments") or []
        ][:6]
        accounts = [
            cls._team_account_summary(
                dict(account), include_equipment_details=equipment_detail_required
            )
            for account in context.get("accounts") or []
        ]
        auxiliary = [
            {
                "account_id": row.get("account_id"),
                "slot_no": row.get("slot_no"),
                "character_name": row.get("character_name"),
                "account_type": row.get("account_type"),
                "role_position": row.get("role_position"),
                "snapshot_id": row.get("snapshot_id"),
                "policy": "辅助账号：只允许仓库资产、摆摊、历史价格和物品变现分析，不参与战斗培养",
            }
            for row in context.get("auxiliary_accounts") or []
        ][:2]
        raw_decision_profile = dict(context.get("china_user_decision_profile") or {})
        raw_decision_style = dict(context.get("decision_style_context") or {})
        compact_decision_style = {
            "profile_name": raw_decision_style.get("profile_name"),
            "version": raw_decision_style.get("version"),
            "source_signature": raw_decision_style.get("source_signature"),
            "source_files": [
                {
                    "file_name": row.get("file_name"),
                    "sha256": row.get("sha256"),
                }
                for row in raw_decision_style.get("source_files") or []
            ],
            "principles": [
                {"rule_id": row.get("rule_id"), "name": row.get("name")}
                for row in raw_decision_style.get("principles") or []
            ],
            "confirmed_user_preferences": list(
                raw_decision_style.get("confirmed_user_preferences") or []
            )[:5],
            "preference_scope": raw_decision_style.get("preference_scope"),
            "protected_facts": list(raw_decision_style.get("protected_facts") or []),
        }
        payload: dict[str, Any] = {
            "context_type": ANALYSIS_CONTEXT_SUMMARY_VERSION,
            "compatibility_context_type": TEAM_ANALYSIS_CONTEXT_VERSION,
            "question": context.get("question"),
            "primary_route": route_type,
            "analysis_modes": sorted(route_modes),
            "group": cls._team_pick(
                dict(context.get("group") or {}),
                ("group_id", "group_name", "server_name", "strategic_goal"),
            ),
            "current_stage": fact_layer.get("stage")
            or next((row.get("ecosystem") for row in levels if row.get("ecosystem")), "未确认"),
            "level_ecosystem": levels,
            "document_adaptation": {
                "mode": (context.get("document_adaptation") or {}).get("mode"),
                "requirements_first": bool(
                    (context.get("document_adaptation") or {}).get("requirements_first")
                ),
                "full_document_sent": False,
                "documents": [
                    {
                        "document_id": row.get("document_id"),
                        "title": row.get("title"),
                        "requirements": list(row.get("requirements") or [])[:6],
                    }
                    for row in (context.get("document_adaptation") or {}).get("documents") or []
                ][:2],
                "policy": (context.get("document_adaptation") or {}).get("policy"),
            },
            "combat_accounts": accounts,
            "combat_asset_context": {
                "categories": list((context.get("combat_asset_context") or {}).get("categories") or []),
                "statuses": list((context.get("combat_asset_context") or {}).get("statuses") or []),
                "count": int((context.get("combat_asset_context") or {}).get("count") or 0),
                "items": [
                    cls._team_pick(
                        dict(item),
                        ("asset_id", "asset_category", "slot_code", "linked_pet_name", "combat_status", "canonical_name"),
                    )
                    for item in list((context.get("combat_asset_context") or {}).get("items") or [])[:24]
                ],
            },
            "auxiliary_accounts": auxiliary,
            "team_shortfalls": list(analysis_layer.get("confirmed_gaps") or [])[:5],
            "guide_decision_rules": {
                "engine_version": guide_decision.get("engine_version"),
                "topic": guide_decision.get("topic"),
                "guide_count": guide_decision.get("guide_count"),
                "selected_rule_ids": list(
                    (guide_decision.get("knowledge_layer") or {}).get("selected_rule_ids") or []
                )[:10],
                "consensus": consensus,
                "disputes": disputes,
                "personalized_recommendations": list(
                    guide_decision.get("recommendation_layer") or []
                )[:4],
                "sources": sources,
                "policy": "只使用攻略融合后的决策规则；未发送攻略全文",
            },
            "investment_summary": {
                "record_count": len(context.get("investments") or []),
                "recent_records": investments,
                "game_coin_policy": "零人民币优先，保护运营现金流",
            },
            "team_asset_summary": {
                "record_count": len(context.get("team_asset_pool") or []),
                "policy": "仓库资产需比较自用与出售价值；未发送完整资产明细",
            },
            "asset_reference": {
                "requested": bool((context.get("asset_reference") or {}).get("requested")),
                "count": int((context.get("asset_reference") or {}).get("count") or 0),
                "price_reference_count": int(
                    (context.get("asset_reference") or {}).get("price_reference_count") or 0
                ),
                "items": list((context.get("asset_reference") or {}).get("items") or [])[:10],
                "account_inventory_summaries": list(
                    (context.get("asset_reference") or {}).get("account_inventory_summaries") or []
                )[:6],
                "policy": (context.get("asset_reference") or {}).get("policy"),
            },
            "historical_ai_policy": {
                "reference_only": True,
                "rule": (
                    "AI历史方案仅供参考，不能作为当前账号事实，不得覆盖当前账号事实；"
                    "本次未发送方案全文"
                ),
            },
            "unconfirmed_data_gaps": list(context.get("unconfirmed_data_gaps") or [])[:8],
            "fact_priority_policy": context.get("fact_priority_policy"),
            "structured_numeric_policy": context.get("structured_numeric_policy"),
            "all_snapshot_ids": list(context.get("all_snapshot_ids") or []),
            "structured_account_api": context.get("structured_account_api") or {},
            "china_user_decision_profile": {
                key: raw_decision_profile.get(key)
                for key in (
                    "version", "profile_name", "source_count", "rule_count",
                    "recognized_objective", "execution_constraints", "decision_order",
                    "required_priority", "fact_boundary", "no_fabrication",
                )
            },
            "decision_style_context": compact_decision_style,
            "confirmed_user_behavior_profile": (
                context.get("confirmed_user_behavior_profile") or {}
            ),
            "ai_advisor_context": {
                key: (context.get("ai_advisor_context") or {}).get(key)
                for key in (
                    "context_type", "generated_at", "analysis_date", "source_signature",
                    "account_facts", "current_growth_stage", "five_account_efficiency",
                    "maximum_shortfall", "equipment_scores", "pet_scores",
                    "account_value_analysis", "investment_analysis", "confirmed_user_profile",
                    "confirmed_personal_experience",
                    "long_term_memory_center",
                    "long_term_goal", "recent_changes", "risk_reminders",
                    "daily_advisor_summary", "module_trace", "question_projection",
                    "model_design_library",
                    "safety_policy", "cache",
                )
            },
            "advisor_decision_seed": {
                "stage": (context.get("advisor_decision_seed") or {}).get("stage"),
                "core_issue": (context.get("advisor_decision_seed") or {}).get("core_issue"),
                "priorities": list(
                    (context.get("advisor_decision_seed") or {}).get("priorities") or []
                )[:3],
                "not_recommended": list(
                    (context.get("advisor_decision_seed") or {}).get("not_recommended") or []
                )[:3],
                "policy": "结构化事实只作依据；最终必须转换为行动建议",
            },
        }
        if "EQUIPMENT_REALLOCATION" in route_modes:
            # Equipment reallocation has its own compact evidence packet.  The
            # generic advisor context contains dashboards, activity summaries,
            # long-term plans and other material that does not help compare the
            # five combat accounts' current load-outs.  Keeping only the facts
            # below makes the model cheaper and, more importantly, prevents the
            # answer from drifting back to a generic team-growth template.
            allocation_rows: list[dict[str, Any]] = []
            for account_row in context.get("equipment_allocation_audit") or []:
                compact_items: list[dict[str, Any]] = []
                for item in account_row.get("items") or []:
                    attributes = dict(item.get("attributes") or {})
                    numeric_attributes = {
                        key: value for key, value in attributes.items()
                        if key not in {
                            "gem_type", "gem_summary", "rune_combination",
                            "special_skill", "special_effect", "special_effects", "set_effect",
                        }
                    }
                    effect_text = "；".join(
                        str(attributes.get(key) or "").strip()
                        for key in (
                            "gem_type", "gem_summary", "rune_combination",
                            "special_skill", "special_effect", "special_effects", "set_effect",
                        )
                        if str(attributes.get(key) or "").strip()
                    )[:50]
                    calculated = dict(item.get("calculated_effects") or {})
                    compact_formula = {
                        "enhancement": calculated.get("enhancement_contributions") or {},
                        "total": calculated.get("total_contributions") or {},
                        "weapon_total_damage": calculated.get("weapon_total_damage"),
                        "conditional": [
                            f"{row.get('formula_name')}:{row.get('calculation')}"
                            for row in (calculated.get("conditional_calculations") or [])[:1]
                        ],
                        "warnings": [
                            str(value)[:80] for value in (calculated.get("warnings") or [])[:1]
                        ],
                    }
                    compatibility_status = str(
                        (item.get("compatibility") or {}).get("status") or "UNKNOWN"
                    )
                    compatibility_text = (
                        f"{compatibility_status}|"
                        f"可:{','.join(map(str, item.get('compatible_target_slots') or [])) or '-'}|"
                        f"禁:{','.join(map(str, item.get('blocked_target_slots') or [])) or '-'}|"
                        f"待:{','.join(map(str, item.get('unknown_target_slots') or [])) or '-'}"
                    )
                    compact_items.append(
                        {
                            "部位": item.get("slot") or "未记录部位",
                            "名称": item.get("item_name") or "名称未记录",
                            "等级": item.get("item_level"),
                            "已知数字": numeric_attributes,
                            **({"效果": effect_text} if effect_text else {}),
                            "公式计算": {
                                key: value for key, value in compact_formula.items()
                                if value not in (None, [], {})
                            },
                            "兼容": compatibility_text,
                        }
                    )
                allocation_rows.append(
                    {
                        "账号": f"{account_row.get('slot_no')}号{account_row.get('character_name') or ''}",
                        "门派": account_row.get("sect"),
                        "定位": account_row.get("role_position"),
                        "装备数": account_row.get("recorded_count"),
                        "当前装备": compact_items,
                    }
                )
            payload = {
                "context_type": "EQUIPMENT_REALLOCATION_CONTEXT_V1",
                "question": context.get("question"),
                "primary_route": route_type,
                "analysis_modes": sorted(route_modes),
                "group": cls._team_pick(
                    dict(context.get("group") or {}),
                    ("group_id", "group_name", "server_name", "strategic_goal"),
                ),
                "current_stage": payload.get("current_stage"),
                "comparison_scope": (
                    "只比较1、2、3、4、6号参战账号；5号辅助/摆摊号不参与战斗装备推荐"
                ),
                "current_equipment_by_account": allocation_rows,
                "decision_seed": payload.get("advisor_decision_seed"),
                "confirmed_user_preferences": list(
                    compact_decision_style.get("confirmed_user_preferences") or []
                )[:4],
                "relevant_guide_consensus": consensus[:3],
                "unconfirmed_data_gaps": list(
                    context.get("unconfirmed_data_gaps") or []
                )[:6],
                "required_output": (
                    "先指出明确不合理项；再给可执行的跨号调配建议。每条必须写账号、部位、"
                    "原装备、目标账号及已知数字依据。无法确定的单件只标记待确认，不得让整篇失败。"
                ),
                "fact_policy": (
                    "现有装备数字可直接比较；名称缺失不等于装备资料缺失；禁止根据门派或名称猜数字。"
                ),
            }
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            payload["investment_summary"]["recent_records"] = investments[:3]
            payload["guide_decision_rules"]["sources"] = sources[:4]
            payload["guide_decision_rules"]["disputes"] = disputes[:2]
            payload["asset_reference"]["items"] = list(
                payload["asset_reference"].get("items") or []
            )[:6]
            for row in payload["document_adaptation"].get("documents") or []:
                row["requirements"] = list(row.get("requirements") or [])[:4]
            for account in payload["combat_accounts"]:
                account["skills"] = dict(list((account.get("skills") or {}).items())[:4])
                key_equipment = (account.get("equipment_status") or {}).get("key_equipment") or []
                account["equipment_status"]["key_equipment"] = key_equipment[:2]
                account["equipment_status"]["special_effects"] = (
                    account["equipment_status"].get("special_effects") or []
                )[:3]
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            payload["guide_decision_rules"]["consensus"] = consensus[:3]
            payload["guide_decision_rules"]["sources"] = sources[:3]
            payload["investment_summary"]["recent_records"] = []
            payload["team_asset_summary"] = {
                "record_count": len(context.get("team_asset_pool") or []),
                "policy": "仅保留数量，未发送资产明细",
            }
            payload["asset_reference"]["items"] = list(
                payload["asset_reference"].get("items") or []
            )[:4]
            payload["document_adaptation"]["documents"] = list(
                payload["document_adaptation"].get("documents") or []
            )[:1]
            for row in payload["document_adaptation"].get("documents") or []:
                row["requirements"] = list(row.get("requirements") or [])[:3]
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            for account in payload["combat_accounts"]:
                equipment_status = account.get("equipment_status") or {}
                pet_status = account.get("pet_status") or {}
                key_equipment = list(equipment_status.get("key_equipment") or [])[:2]
                all_equipment = list(equipment_status.get("all_equipment") or [])[:10]
                account["skills"] = {}
                account["resources"] = {}
                account["equipment_status"] = {
                    "recorded_count": equipment_status.get("recorded_count", 0),
                    "recorded_slots": list(equipment_status.get("recorded_slots") or [])[:8],
                    "missing_core_slots": equipment_status.get("missing_core_slots") or [],
                    "rune_known_count": equipment_status.get("rune_known_count", 0),
                    "rune_combination_recorded_count": equipment_status.get(
                        "rune_combination_recorded_count", 0
                    ),
                }
                if equipment_detail_required:
                    account["equipment_status"]["key_equipment"] = key_equipment
                if "EQUIPMENT_REALLOCATION" in route_modes:
                    account["equipment_status"]["all_equipment"] = all_equipment
                account["pet_status"] = {
                    "recorded_count": pet_status.get("recorded_count", 0),
                    "main_pet": cls._team_pick(
                        dict(pet_status.get("main_pet") or {}),
                        ("pet_name", "pet_level", "growth", "skill_count", "purpose"),
                    ),
                    "pet_equipment_count": pet_status.get("pet_equipment_count", 0),
                }
            payload["guide_decision_rules"]["disputes"] = list(
                payload["guide_decision_rules"].get("disputes") or disputes
            )[:2]
            payload["guide_decision_rules"]["personalized_recommendations"] = list(
                payload["guide_decision_rules"].get("personalized_recommendations") or []
            )[:2]
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            # Final bounded form used by every advisor decision route.  Retain
            # all six account identities/snapshots and the decision seed, but
            # remove details that the deterministic engine has already folded
            # into counts and priorities.
            for account in payload["combat_accounts"]:
                account["character"] = cls._team_pick(
                    dict(account.get("character") or {}),
                    ("level", "hp", "damage", "spell_damage", "defense", "speed"),
                )
                account["cultivation"] = cls._team_pick(
                    dict(account.get("cultivation") or {}),
                    (
                        "attack_cultivation", "spell_cultivation",
                        "defense_cultivation", "anti_spell_cultivation",
                    ),
                )
                account["combat_assets"] = []
                account["loadouts"] = []
                account["confirmed_data_gaps"] = list(
                    account.get("confirmed_data_gaps") or []
                )[:3]
            payload["combat_asset_context"]["items"] = []
            payload["guide_decision_rules"]["consensus"] = list(
                payload["guide_decision_rules"].get("consensus") or []
            )[:2]
            payload["guide_decision_rules"]["sources"] = list(
                payload["guide_decision_rules"].get("sources") or []
            )[:2]
            payload["structured_account_api"] = {
                "used": bool((payload.get("structured_account_api") or {}).get("used")),
                "combat_asset_selective_loading": bool(
                    (payload.get("structured_account_api") or {}).get(
                        "combat_asset_selective_loading"
                    )
                ),
            }
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            # Hard bound: preserve account identity/current snapshot, the
            # deterministic decision seed and route-specific evidence.  This
            # form is still a valid analysis packet and never slices JSON.
            payload = {
                "context_type": ANALYSIS_CONTEXT_SUMMARY_VERSION,
                "compatibility_context_type": TEAM_ANALYSIS_CONTEXT_VERSION,
                "question": context.get("question"),
                "primary_route": route_type,
                "analysis_modes": sorted(route_modes),
                "current_stage": payload.get("current_stage"),
                "combat_accounts": [
                    {
                        "account_id": row.get("account_id"),
                        "slot_no": row.get("slot_no"),
                        "character_name": row.get("character_name"),
                        "sect": row.get("sect"),
                        "role_position": row.get("role_position"),
                        "team_duty": row.get("team_duty"),
                        "snapshot_id": row.get("snapshot_id"),
                        "character": cls._team_pick(
                            dict(row.get("character") or {}),
                            ("level", "hp", "damage", "spell_damage", "defense", "speed"),
                        ),
                        "cultivation": cls._team_pick(
                            dict(row.get("cultivation") or {}),
                            (
                                "attack_cultivation", "spell_cultivation",
                                "defense_cultivation", "resistance_cultivation",
                            ),
                        ),
                        "equipment_count": (row.get("equipment_status") or {}).get("recorded_count"),
                        "key_equipment": (
                            list((row.get("equipment_status") or {}).get("key_equipment") or [])[:2]
                            if equipment_detail_required else []
                        ),
                        "pet_count": (row.get("pet_status") or {}).get("recorded_count"),
                        "confirmed_data_gaps": list(row.get("confirmed_data_gaps") or [])[:2],
                    }
                    for row in payload.get("combat_accounts") or []
                ],
                "auxiliary_accounts": list(payload.get("auxiliary_accounts") or [])[:1],
                "document_adaptation": payload.get("document_adaptation") or {},
                "asset_reference": {
                    **dict(payload.get("asset_reference") or {}),
                    "items": list((payload.get("asset_reference") or {}).get("items") or [])[:3],
                    "account_inventory_summaries": list(
                        (payload.get("asset_reference") or {}).get("account_inventory_summaries") or []
                    )[:3],
                },
                "guide_decision_rules": {
                    "guide_count": (payload.get("guide_decision_rules") or {}).get("guide_count"),
                    "selected_rule_ids": list(
                        (payload.get("guide_decision_rules") or {}).get("selected_rule_ids") or []
                    )[:5],
                    "consensus": list(
                        (payload.get("guide_decision_rules") or {}).get("consensus") or []
                    )[:2],
                    "disputes": list(
                        (payload.get("guide_decision_rules") or {}).get("disputes") or []
                    )[:1],
                    "sources": list(
                        (payload.get("guide_decision_rules") or {}).get("sources") or []
                    )[:2],
                    "personalized_recommendations": list(
                        (payload.get("guide_decision_rules") or {}).get(
                            "personalized_recommendations"
                        ) or []
                    )[:2],
                    "policy": "仅使用融合后的决策规则；未发送攻略全文",
                },
                "investment_summary": payload.get("investment_summary") or {},
                "historical_ai_policy": {
                    "reference_only": True,
                    "rule": "AI历史方案仅供参考，不能作为当前账号事实，也不能覆盖当前账号事实",
                },
                "advisor_decision_seed": payload.get("advisor_decision_seed") or {},
                "confirmed_user_behavior_profile": {
                    "context_type": (
                        context.get("confirmed_user_behavior_profile") or {}
                    ).get("context_type"),
                    "profile_count": int(
                        (context.get("confirmed_user_behavior_profile") or {}).get(
                            "profile_count"
                        )
                        or 0
                    ),
                    "preferences": list(
                        (context.get("confirmed_user_behavior_profile") or {}).get(
                            "preferences"
                        )
                        or []
                    )[:3],
                    "policy": (
                        "仅影响建议排序、表达与提醒优先级；不改变账号事实、规则或公式"
                    ),
                },
                "all_snapshot_ids": list(context.get("all_snapshot_ids") or []),
                "fact_priority_policy": context.get("fact_priority_policy"),
                "structured_numeric_policy": context.get("structured_numeric_policy"),
            }
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        if len(serialized) > int(max_chars):
            for row in payload.get("combat_accounts") or []:
                row["character"] = cls._team_pick(
                    dict(row.get("character") or {}),
                    ("level", "damage", "spell_damage", "defense", "speed"),
                )
                row["confirmed_data_gaps"] = list(
                    row.get("confirmed_data_gaps") or []
                )[:1]
            documents = list(
                (payload.get("document_adaptation") or {}).get("documents") or []
            )[:1]
            for row in documents:
                row["requirements"] = list(row.get("requirements") or [])[:2]
            payload["document_adaptation"] = {
                "mode": (payload.get("document_adaptation") or {}).get("mode"),
                "requirements_first": True,
                "documents": documents,
                "full_document_sent": False,
            }
            asset_reference = dict(payload.get("asset_reference") or {})
            payload["asset_reference"] = {
                "requested": bool(asset_reference.get("requested")),
                "count": int(asset_reference.get("count") or 0),
                "price_reference_count": int(
                    asset_reference.get("price_reference_count") or 0
                ),
                "items": list(asset_reference.get("items") or [])[:2],
                "account_inventory_summaries": list(
                    asset_reference.get("account_inventory_summaries") or []
                )[:1],
            }
            guide_rules = dict(payload.get("guide_decision_rules") or {})
            payload["guide_decision_rules"] = {
                "guide_count": guide_rules.get("guide_count"),
                "selected_rule_ids": list(guide_rules.get("selected_rule_ids") or [])[:3],
                "consensus": list(guide_rules.get("consensus") or [])[:1],
                "disputes": list(guide_rules.get("disputes") or [])[:1],
                "sources": list(guide_rules.get("sources") or [])[:1],
                "personalized_recommendations": list(
                    guide_rules.get("personalized_recommendations") or []
                )[:2],
            }
            seed = dict(payload.get("advisor_decision_seed") or {})
            payload["advisor_decision_seed"] = {
                "stage": seed.get("stage"),
                "core_issue": seed.get("core_issue"),
                "priorities": list(seed.get("priorities") or [])[:2],
                "not_recommended": list(seed.get("not_recommended") or [])[:1],
            }
        return payload

    @staticmethod
    def _compact_team_history(
        history: Sequence[Mapping[str, str]],
        *,
        max_messages: int = 4,
        max_chars_per_message: int = 500,
    ) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for item in list(history)[-max_messages:]:
            content = re.sub(r"\s+", " ", str(item.get("content") or "")).strip()
            if not content:
                continue
            rows.append(
                {
                    "role": str(item.get("role") or "user"),
                    "content": content[:max_chars_per_message]
                    + ("…" if len(content) > max_chars_per_message else ""),
                }
            )
        return rows

    @staticmethod
    def _decision_output_required(route_type: str, question: str) -> bool:
        if str(route_type or "") in ADVISOR_DECISION_ROUTES:
            return True
        return str(route_type or "") == "ACCOUNT" and any(
            token in str(question or "")
            for token in ("下一步", "提升什么", "怎么提升", "如何提升", "培养建议", "短板")
        )

    def _build_advisor_decision_seed(
        self,
        group_id: int,
        route_type: str,
        question: str,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Reuse existing deterministic engines to turn facts into safe actions."""

        route_modes = self._route_modes(context.get("query_route") or {})
        unified = dict(context.get("ai_advisor_context") or {})
        active_growth = dict(unified.get("active_growth_management") or {})
        team = dict(active_growth.get("team_growth_advice") or {})
        account_rows = [
            dict(row) for row in active_growth.get("account_growth_advice") or []
        ]
        if not team and not account_rows:
            try:
                dashboard = self.daily_decision_service.build(int(group_id))
            except Exception as exc:
                dashboard = {"error": f"{type(exc).__name__}: {exc}"}
            team = dict(dashboard.get("team_growth_advice") or {})
            account_rows = [
                dict(row) for row in dashboard.get("account_growth_advice") or []
            ]
        stage = str(
            unified.get("current_growth_stage")
            or team.get("stage")
            or "当前事实确认期"
        )
        priorities: list[dict[str, str]] = []
        core_issue = "尚未从确认字段形成可排序短板"
        not_recommended: list[str] = [
            "不要根据装备名称、门派或等级猜数字后直接购买",
            "不要占用全部运营游戏币，也不默认投入人民币",
        ]
        extra: dict[str, Any] = {
            "source_engine": (
                "AIAdvisorContext V1 + DailyDecisionService + 已有攻略决策规则"
            ),
            "team_summary": {
                "target_ecosystem": team.get("target_ecosystem"),
                "cash_flow": team.get("cash_flow"),
                "data_health": team.get("data_health") or {},
            },
            "ai_advisor_context_version": unified.get("context_type"),
            "module_trace": list(unified.get("module_trace") or []),
        }

        if route_type == "ACTIVITY_RECOMMENDATION":
            try:
                activity = self.activity_recommendation_engine.recommend(
                    int(group_id), str(question or "当前适合玩法")
                )
            except Exception as exc:
                activity = {"results": [], "error": f"{type(exc).__name__}: {exc}"}
            extra["activity_recommendation"] = {
                "recommendation_run_id": activity.get("recommendation_run_id"),
                "counts": activity.get("counts") or {},
                "results": [
                    {
                        key: row.get(key)
                        for key in (
                            "activity_name", "status", "status_label", "score", "reason",
                            "shortfalls", "risk_level", "source_document_id",
                        )
                    }
                    for row in (activity.get("results") or [])[:10]
                ],
                "error": activity.get("error"),
            }
            recommended = [
                dict(row) for row in activity.get("results") or []
                if str(row.get("recommendation_domain") or "COMBAT") == "COMBAT"
                and str(row.get("status") or "") in {"RECOMMENDED", "CONDITIONAL"}
            ]
            rejected = [
                dict(row) for row in activity.get("results") or []
                if str(row.get("recommendation_domain") or "COMBAT") == "COMBAT"
                and str(row.get("status") or "") == "NOT_RECOMMENDED"
            ]
            for row in recommended[:3]:
                shortfalls = "；".join(str(item) for item in row.get("shortfalls") or [])
                priorities.append({
                    "project": f"{row.get('status_label') or '有条件推荐'}：{row.get('activity_name')}",
                    "reason": shortfalls or str(row.get("reason") or "已满足当前结构化门槛"),
                })
            if rejected:
                not_recommended.insert(
                    0,
                    "暂不推荐：" + "、".join(str(row.get("activity_name")) for row in rejected[:3]),
                )
            core_issue = (
                "活动适配取决于修炼、装备、宝宝与可用时间；未记录项只能作为条件缺口"
            )
        elif route_type == "EQUIPMENT_DECISION":
            reallocation_mode = "EQUIPMENT_REALLOCATION" in route_modes
            candidate = dict(context.get("equipment_candidate") or {})
            checks = [dict(row) for row in context.get("equipment_compatibility") or []]
            baseline = dict(context.get("equipment_baseline") or {})
            allocation = [
                dict(row) for row in context.get("equipment_allocation_audit") or []
            ]
            numeric_keys = (
                "damage_stat", "hit_stat", "defense_stat", "hp_stat", "mp_stat",
                "spirit_stat", "speed_stat", "spell_damage_stat",
            )
            numeric_known = [key for key in numeric_keys if candidate.get(key) not in (None, "")]
            ranked: list[tuple[int, float, dict[str, Any], list[str]]] = []
            unknown_checks: list[dict[str, Any]] = []
            for check in checks:
                result = dict(check.get("result") or {})
                status = str(result.get("status") or "")
                if status == "UNKNOWN":
                    unknown_checks.append(check)
                    continue
                if status != "ALLOWED":
                    continue
                account = next(
                    (
                        dict(row) for row in context.get("accounts") or []
                        if int(row.get("account_id") or 0) == int(check.get("account_id") or 0)
                    ),
                    {},
                )
                slot = str(candidate.get("slot") or "")
                current = next(
                    (
                        dict(row) for row in account.get("equipment") or []
                        if not slot or str(row.get("slot") or "") == slot
                    ),
                    {},
                )
                deltas: list[str] = []
                positive = 0.0
                for key in numeric_known:
                    old = current.get(key)
                    if old in (None, ""):
                        continue
                    delta = float(candidate[key]) - float(old)
                    deltas.append(f"{key}:{old}→{candidate[key]}（差值{delta:+g}）")
                    positive += delta
                ranked.append((2, positive, check, deltas))
            ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
            if reallocation_mode:
                recorded = sum(int(row.get("recorded_count") or 0) for row in allocation)
                accounts_with_equipment = sum(
                    bool(int(row.get("recorded_count") or 0)) for row in allocation
                )
                blocked_items: list[str] = []
                sparse_items: list[str] = []
                for account_row in allocation:
                    for item in account_row.get("items") or []:
                        status = str((item.get("compatibility") or {}).get("status") or "")
                        if status == "BLOCKED":
                            blocked_items.append(
                                f"{account_row.get('slot_no')}号{account_row.get('character_name') or ''}·"
                                f"{item.get('slot') or '未记录部位'}"
                            )
                        if len(item.get("known_numeric_fields") or []) == 0:
                            sparse_items.append(
                                f"{account_row.get('slot_no')}号·{item.get('slot') or '未记录部位'}"
                            )
                priorities.append({
                    "project": "先做当前装备横向核对",
                    "reason": (
                        f"已从最新快照读取{accounts_with_equipment}个参战号、{recorded}件当前装备；"
                        "按同部位数字和角色定位比较，不要求先提供候选装备"
                    ),
                })
                if blocked_items:
                    priorities.insert(0, {
                        "project": "先处理角色规则不兼容项",
                        "reason": "、".join(blocked_items[:6]),
                    })
                else:
                    priorities.append({
                        "project": "再检查同部位是否存在跨号错配",
                        "reason": "当前未发现规则层面的明确禁用项；继续按输出、辅助、治疗定位比较已记录数字",
                    })
                if sparse_items:
                    priorities.append({
                        "project": "仅补齐无法比较的装备数字",
                        "reason": "缺少数字的部位：" + "、".join(sparse_items[:6]),
                    })
                core_issue = (
                    "先校验当前装备与角色是否匹配，再横向比较同部位属性；"
                    "没有数字的单件只标记待确认，不阻断其他已知装备分析"
                )
                extra["equipment_allocation_audit"] = {
                    "account_count": len(allocation),
                    "recorded_equipment_count": recorded,
                    "blocked_items": blocked_items,
                    "sparse_items": sparse_items,
                }
            elif not candidate or not numeric_known:
                priorities.append({
                    "project": "先补齐候选装备数字和价格",
                    "reason": "当前没有足够的伤害、命中、防御、灵力、速度等明确数字，不能推荐给某个账号",
                })
                core_issue = "候选装备缺少可比较数字"
            for _status_rank, _gain, row, deltas in ranked[:3]:
                result = dict(row.get("result") or {})
                priorities.append({
                    "project": f"候选：{row.get('slot_no')}号{row.get('character_name') or ''}",
                    "reason": (
                        "；".join(deltas)
                        if deltas else str(result.get("conclusion") or "兼容性已检查，但数字提升尚未确认")
                    ),
                })
            blocked = [
                row for row in checks
                if str((row.get("result") or {}).get("status") or "") == "BLOCKED"
            ]
            if blocked:
                not_recommended.insert(
                    0,
                    "规则禁止：" + "、".join(
                        f"{row.get('slot_no')}号{row.get('character_name') or ''}" for row in blocked
                    ),
                )
            if unknown_checks:
                not_recommended.insert(
                    0,
                    "兼容性未确认：" + "、".join(
                        f"{row.get('slot_no')}号{row.get('character_name') or ''}"
                        for row in unknown_checks[:5]
                    ),
                )
                if candidate and numeric_known and not ranked:
                    priorities.append({
                        "project": "先补候选装备类型和角色兼容依据",
                        "reason": "规则校验状态为UNKNOWN，确认前不能推荐给任何账号",
                    })
            if ranked and numeric_known and not reallocation_mode:
                core_issue = "先排除规则不兼容账号，再确认数字差值与价格是否值得"
            if baseline.get("status") == "EVALUATED":
                priorities.insert(0, {
                    "project": "先按装备理论区间确认属性水平",
                    "reason": str(baseline.get("conclusion") or "已调用装备基础属性知识库"),
                })
            elif baseline.get("status") == "RANGE_ONLY":
                priorities.insert(0, {
                    "project": "补齐候选装备的明确数字",
                    "reason": "已命中装备理论范围，但没有足够的候选属性数字进行普通/优秀/极品评价",
                })
            extra["equipment_baseline"] = {
                "status": baseline.get("status"),
                "conclusion": baseline.get("conclusion"),
                "equipment_knowledge_ids": baseline.get("equipment_knowledge_ids") or [],
            }
            extra["equipment_ranking"] = [
                {"slot_no": row[2].get("slot_no"), "deltas": row[3]} for row in ranked
            ]
        elif route_type == "PET_DECISION":
            candidate = dict(context.get("pet_candidate") or {})
            numeric_keys = (
                "pet_level", "growth", "attack_qualification", "defense_qualification",
                "health_qualification", "mana_qualification", "speed_qualification",
                "skill_count",
            )
            known = [key for key in numeric_keys if candidate.get(key) not in (None, "")]
            samples = [
                *[dict(row) for row in context.get("price_records") or []],
                *[dict(row) for row in context.get("market_observations") or []],
            ]
            pet_scores = list(unified.get("pet_scores") or [])
            core_issue = "宝宝价值必须同时比较明确数字、可靠价格样本和当前五开用途"
            if not candidate or not known:
                priorities.append({
                    "project": "先补齐候选宝宝的成长、资质、技能和价格",
                    "reason": "当前没有足够的结构化宝宝数字，不能根据名称或技能印象估价",
                })
            else:
                priorities.append({
                    "project": "先核对候选宝宝结构化数字",
                    "reason": "已读取" + "、".join(known[:8]) + "；未记录字段不参与比较",
                })
            if len(samples) >= 2:
                priorities.append({
                    "project": "使用同服务器同类宝宝的A/B/C级样本形成价格区间",
                    "reason": f"当前命中{len(samples)}条可比价格/观察记录；仍需核对技能、资质和成长相似度",
                })
            else:
                priorities.append({
                    "project": "暂不做精准市场估价",
                    "reason": "当前同类A/B/C级可比价格样本少于2条",
                })
            weakest = min(
                (dict(row) for row in pet_scores),
                key=lambda row: int(row.get("score") or 0),
                default={},
            )
            if weakest:
                priorities.append({
                    "project": f"先与{weakest.get('slot_no')}号当前主宠逐项比较",
                    "reason": "该账号宝宝可比较资料覆盖率最低；这只是核对顺序，不代表候选宝宝一定适配或值得购买",
                })
            not_recommended.insert(0, "没有成长、资质、技能和同类价格样本时，不根据宝宝名称精准估价")
            extra["pet_investment_assessment"] = {
                "candidate_known_fields": known,
                "comparable_price_sample_count": len(samples),
                "team_pet_scores": pet_scores,
                "market_value": "样本不足，无法确定" if len(samples) < 2 else "按可比样本区间核对",
                "team_value": "必须与各账号当前主宠和团队职责比较",
            }
        elif route_type in {"INVESTMENT_ANALYSIS", "INVESTMENT"}:
            amounts = re.findall(r"(\d+(?:\.\d+)?)\s*(亿|万)(?:游戏币)?", str(question or ""))
            budget_wan = None
            if amounts:
                budget_wan = float(amounts[0][0]) * (10000 if amounts[0][1] == "亿" else 1)
            core_issue = "先保护运营现金流，再比较修炼、装备和宝宝的已确认缺口"
            if "ASSET_REFERENCE" in route_modes:
                asset_reference = dict(context.get("asset_reference") or {})
                asset_items = [dict(row) for row in asset_reference.get("items") or []]
                inventory_summaries = [
                    dict(row)
                    for row in asset_reference.get("account_inventory_summaries") or []
                ]
                price_count = int(asset_reference.get("price_reference_count") or 0)
                core_issue = "先确认仓库资产的可用状态和内部适配，再比较备用与出售价值"
                priorities.append({
                    "project": "盘点已登记仓库/备用/待售资产",
                    "reason": (
                        f"结构化资产索引读取到{len(asset_items)}项可引用资产"
                        if asset_items else
                        "当前未读取到BACKUP、STORAGE或SELL状态资产；不能把当前在用装备当仓库库存"
                    ),
                })
                priorities.append({
                    "project": "先内部匹配1、2、3、4、6号，5号只负责库存与变现",
                    "reason": (
                        f"读取到{len(inventory_summaries)}个账号的库存/资源摘要；"
                        "必须先核对角色合法性和当前装备数字"
                    ),
                })
                priorities.append({
                    "project": "价格证据不足的资产暂不估价",
                    "reason": (
                        f"当前命中{price_count}条相关A/B/C级价格或摆摊样本；"
                        "少于2条时只可建议继续观察"
                    ),
                })
                not_recommended.insert(0, "不要把仓库资产视为零成本，也不要在无市场样本时直接出售")
                extra["asset_reference"] = {
                    "asset_count": len(asset_items),
                    "price_reference_count": price_count,
                    "inventory_summary_count": len(inventory_summaries),
                    "asset_ids": [row.get("asset_id") for row in asset_items if row.get("asset_id")],
                }
            team_directions = list(team.get("top_directions") or [])
            if "ASSET_REFERENCE" not in route_modes:
                priorities.append({
                    "project": "修炼：优先使用储备金补最低主修",
                    "reason": (
                        str(team_directions[0].get("reason"))
                        if team_directions else "存在已确认修炼数字时，先补最低项；没有消耗表时不报精确成本"
                    ),
                })
                priorities.append({
                    "project": "装备：只买有明确数字差值的低成本替换",
                    "reason": "比较当前装备、目标装备和非D级价格样本；不能只看名称或等级",
                })
                priorities.append({
                    "project": "宝宝：资料或价格不足时暂缓换宠",
                    "reason": "先确认成长、资质、技能、用途和宠装，再比较账号价值提升",
                })
            not_recommended.insert(
                0,
                f"不要把{budget_wan:g}万游戏币一次性花完" if budget_wan is not None else "不要一次性花完可用游戏币",
            )
            extra["explicit_budget_wan"] = budget_wan
        else:
            selected_ids = {int(row.get("account_id") or 0) for row in context.get("accounts") or []}
            selected = next(
                (row for row in account_rows if int(row.get("account_id") or 0) in selected_ids),
                account_rows[0] if account_rows else {},
            )
            if selected:
                stage = str(selected.get("stage") or stage)
                shortfalls = list(selected.get("shortfalls") or [])
                core_issue = str(shortfalls[0] if shortfalls else selected.get("priority") or core_issue)
                extra["account_profile"] = {
                    "account_id": selected.get("account_id"),
                    "slot_no": selected.get("slot_no"),
                    "character_name": selected.get("character_name"),
                    "position": selected.get("position") or "团队职责未记录",
                    "advantages": list(selected.get("advantages") or []),
                    "shortfalls": shortfalls,
                    "priority": selected.get("priority"),
                }
                cultivation = [
                    row for row in selected.get("cultivation") or []
                    if row.get("current") is not None and row.get("target") is not None
                    and int(row.get("current")) != int(row.get("target"))
                ]
                cultivation.sort(key=lambda row: 0 if row.get("priority") == "高" else 1)
                if cultivation:
                    row = cultivation[0]
                    priorities.append({
                        "project": f"{selected.get('slot_no')}号{row.get('label')} {row.get('current')}→{row.get('target')}",
                        "reason": str(row.get("stage_target") or "当前阶段修炼核对线"),
                    })
                equipment = list(selected.get("equipment") or [])
                if equipment:
                    row = equipment[0]
                    priorities.append({
                        "project": f"核对{row.get('slot') or '当前装备'}",
                        "reason": str(row.get("action") or row.get("direction") or "先补齐数字再比较"),
                    })
                pets = list(selected.get("pets") or [])
                if pets:
                    row = pets[0]
                    priorities.append({
                        "project": f"核对主宠{row.get('name') or ''}",
                        "reason": str(row.get("action") or "先补齐成长、资质和技能再决定是否更换"),
                    })

        if route_type == "TEAM_ANALYSIS":
            maximum = dict(team.get("maximum_shortfall") or {})
            maximum_text = str(maximum.get("reason") or maximum.get("direction") or core_issue)
            if maximum.get("slot_no"):
                maximum_text = (
                    f"{maximum.get('slot_no')}号{maximum.get('account_name') or ''}："
                    + maximum_text
                )
            core_issue = maximum_text
            priorities = [
                {
                    "project": (
                        f"{row.get('slot_no')}号{row.get('account_name') or ''}："
                        f"{row.get('direction') or '继续核对'}"
                    ),
                    "reason": (
                        f"距离建议等级还差{int(row.get('cultivation_gap') or 0)}级，"
                        "并已按账号定位完成归属"
                        if int(row.get("cultivation_gap") or 0) > 0
                        else "这是资料核对顺序，不代表该账号战斗能力最弱"
                    ),
                    "account_slot": row.get("slot_no"),
                    "account_name": row.get("account_name"),
                }
                for row in team.get("top_directions") or []
            ][:3]
            if "DOCUMENT_ADAPTATION_ANALYSIS" in route_modes:
                document_context = dict(context.get("document_adaptation") or {})
                documents = [dict(row) for row in document_context.get("documents") or []]
                main_document = documents[0] if documents else {}
                requirements = list(main_document.get("requirements") or [])
                priorities.insert(0, {
                    "project": "先按方案要求逐项核对当前五开",
                    "reason": (
                        f"已读取document_id:{main_document.get('document_id')}的"
                        f"{len(requirements)}条结构化要求摘要"
                        if main_document.get("document_id") else
                        "没有命中可确认的目标方案文档，不能根据名称猜适配结论"
                    ),
                })
                priorities = priorities[:3]
                extra["document_adaptation"] = {
                    "document_id": main_document.get("document_id"),
                    "title": main_document.get("title"),
                    "requirements": requirements[:6],
                    "policy": "先文档要求、后账号匹配；未发送全文",
                }
            not_recommended.insert(0, str(team.get("stay_level_decision") or "没有攻略依据时不跨等级培养"))

        guide_recommendations = list(
            (context.get("guide_decision") or {}).get("recommendation_layer") or []
        )
        while len(priorities) < 3 and guide_recommendations:
            recommendation = str(guide_recommendations.pop(0))
            priorities.append({"project": "按攻略规则核对", "reason": recommendation})
        while len(priorities) < 3:
            fallback_projects = (
                ("先确认当前关键数字", "只补缺失字段，不把资料缺失当成账号缺陷"),
                ("保留运营游戏币", "没有明确成本和数字提升前暂不采购"),
                ("更新后重新分析", "事实变化后清理缓存并按最新快照重算优先级"),
            )
            project, why = fallback_projects[len(priorities)]
            priorities.append({"project": project, "reason": why})

        behavior_summary = dict(context.get("confirmed_user_behavior_profile") or {})
        priorities = self.behavior_profile_service.apply_advice_ordering(
            priorities, behavior_summary
        )
        evidence = sorted(self._allowed_evidence_ids(context))
        for row in (extra.get("activity_recommendation") or {}).get("results") or []:
            if row.get("source_document_id"):
                evidence.append(f"document_id:{row['source_document_id']}")
        evidence = list(dict.fromkeys(evidence))
        draft = {
            "route_type": route_type,
            "stage": stage,
            "core_issue": core_issue,
            "priorities": priorities[:3],
            "not_recommended": list(dict.fromkeys(not_recommended))[:4],
            "evidence": evidence,
            "china_user_decision_profile": dict(
                context.get("china_user_decision_profile") or {}
            ),
            "decision_style_context": dict(
                context.get("decision_style_context") or {}
            ),
            "confirmed_user_behavior_profile": behavior_summary,
            **extra,
        }
        return self.advisor_decision_engine.build(
            route_type=route_type,
            question=question,
            account_facts=[
                *[dict(row) for row in context.get("accounts") or []],
                *[dict(row) for row in context.get("auxiliary_accounts") or []],
            ],
            guide_rules=(context.get("guide_decision") or {}),
            investment_records=[dict(row) for row in context.get("investments") or []],
            task_rules=(extra.get("activity_recommendation") or {}),
            confirmed_formulas=[
                dict(row)
                for row in (context.get("formula_database") or {}).get("confirmed_formulas") or []
            ],
            draft=draft,
        )

    @classmethod
    def _advisor_decision_section(cls, context: Mapping[str, Any]) -> str:
        seed = dict(context.get("advisor_decision_seed") or {})
        return AdvisorDecisionEngine.render(seed)

    @classmethod
    def _ensure_advisor_decision_output(
        cls, response: str, context: Mapping[str, Any]
    ) -> str:
        text = str(response or "").strip()
        if not bool(context.get("advisor_decision_output_required")):
            return text
        decision = cls._advisor_decision_section(context)
        if "【决策引擎】" in text and ADVISOR_DECISION_ENGINE_VERSION in text:
            return text
        # The decision engine always owns the first and authoritative section.
        # Keep model prose only when it contains actual advice rather than a
        # database-field dump.
        action_signals = sum(
            token in text
            for token in ("建议", "优先", "暂缓", "适合", "不推荐", "风险", "原因：")
        )
        if action_signals >= 2:
            return decision + "\n\n【AI补充分析】\n" + text[:6000]
        return decision

    @classmethod
    def _advisor_decision_fallback(
        cls,
        context: Mapping[str, Any],
        *,
        reason: str,
        model_id: str,
    ) -> str:
        route_type = str((context.get("query_route") or {}).get("primary_type") or "")
        decision = cls._advisor_decision_section(context)
        investment = route_type in {
            "TEAM_ANALYSIS", "INVESTMENT", "INVESTMENT_ANALYSIS", "EQUIPMENT_DECISION",
            "PET_DECISION",
        }
        investment_block = ""
        if investment:
            budget = (context.get("advisor_decision_seed") or {}).get("explicit_budget_wan")
            budget_text = f"{float(budget):g}万游戏币为可用上限" if budget is not None else "当前精确预算未记录"
            investment_block = (
                "\n\n方案A：零人民币方案\n优先储备金、现有游戏币和经比较后决定变现的仓库资产。"
                "\n方案B：低成本游戏币投入方案\n按上方第一优先项分段验证，保护运营资金。"
                "\n方案C：高投入方案\n当前暂缓；现金投入方案（非优先）。"
                "\n【资金来源】储备金、五开自产游戏币、确认可出售的仓库资产。"
                f"\n【游戏币成本】{budget_text}；没有明确消耗表或报价时不编造具体支出。"
                "\n【提升效果】只确认补齐已记录短板；没有公式和前后数字时不报提升百分比。"
                "\n【周期】日常产出与消耗未完整记录时，周期无法确定。"
                "\n【替代方案】先补资料、使用储备金或暂缓购买。"
                "\n【回本逻辑】以效率、账号完整度和未来出售价值为目标，不把预测当真实收益。"
            )
        fact_lines: list[str] = []
        for account in [
            *(context.get("accounts") or []),
            *(context.get("auxiliary_accounts") or []),
        ][:6]:
            character = dict(account.get("character") or {})
            equipment = list(account.get("equipment") or account.get("equipment_summary") or [])
            pets = list(account.get("pets") or account.get("pet_summary") or [])
            pet_equipment = list(account.get("pet_equipment") or [])
            cultivation = dict(account.get("cultivation") or {})
            fact_lines.extend([
                f"{account.get('slot_no')}号 {account.get('character_name') or '未命名'} "
                f"snapshot_id:{account.get('snapshot_id')}",
                "人物：" + (
                    "、".join(
                        f"{key}={character[key]}"
                        for key in ("level", "hp", "damage", "spell_damage", "defense", "speed")
                        if character.get(key) not in (None, "")
                    ) or "关键数字未记录"
                ),
                f"装备：已记录{len(equipment)}件",
                f"宝宝：已记录{len(pets)}只",
                f"宠物装备：已记录{len(pet_equipment)}件",
                "修炼：" + (
                    "、".join(
                        f"{key}={value}" for key, value in cultivation.items()
                        if value not in (None, "")
                    ) or "未记录"
                ),
            ])
        fact_text = "\n".join(fact_lines) or "当前未读取到可列出的账号事实。"
        route_modes = cls._route_modes(context.get("query_route") or {})
        if "DOCUMENT_ADAPTATION_ANALYSIS" in route_modes:
            document_rows = list(
                (context.get("document_adaptation") or {}).get("documents") or []
            )[:2]
            document_lines = []
            for row in document_rows:
                document_lines.append(
                    f"document_id:{row.get('document_id')}｜{row.get('title') or '未命名方案'}"
                )
                document_lines.extend(
                    f"- 要求：{value}"
                    for value in list(row.get("requirements") or [])[:6]
                )
            fact_text += (
                "\n文档适配要求：\n" + "\n".join(document_lines)
                if document_lines else
                "\n文档适配要求：没有命中可确认的目标方案文档。"
            )
        if "ASSET_REFERENCE" in route_modes:
            asset_reference = dict(context.get("asset_reference") or {})
            asset_lines = []
            for row in list(asset_reference.get("items") or [])[:12]:
                attributes = dict(row.get("attributes") or {})
                attr_text = "、".join(
                    f"{key}={value}" for key, value in attributes.items()
                    if value not in (None, "")
                )
                asset_lines.append(
                    f"asset_id:{row.get('asset_id')}｜{row.get('combat_status')}｜"
                    f"{row.get('canonical_name') or row.get('slot_code') or '未命名资产'}"
                    + (f"｜{attr_text}" if attr_text else "")
                )
            fact_text += (
                "\n仓库资产：\n" + "\n".join(asset_lines)
                if asset_lines else
                "\n仓库资产：未读取到BACKUP、STORAGE或SELL状态资产。"
            )
            fact_text += (
                "\n价格参考：命中"
                f"{int(asset_reference.get('price_reference_count') or 0)}条相关A/B/C级样本；"
                "少于2条时不估价。"
            )
        return (
            decision
            + "\n\n【结论】\n已将当前事实转换为可执行的优先顺序；模型失败不会让回答退化为字段清单。"
            + "\n\n【已知事实】\n当前已读取账号、装备、宝宝、修炼和攻略规则；"
            + "只使用上方列出的最新快照、攻略、价格、投资或公式编号。\n"
            + fact_text
            + "\n\n【分析】\n顾问结论由现有五开成长建议、活动规则、投资规划和装备兼容能力按当前问题组合生成。"
            + "\n\n【分析推测】\n未记录的数值、价格和收益均未推测。"
            + f"\n\n【风险】\n{reason}；确定性建议只能覆盖当前已确认数据。"
            + "\n\n【建议】\n按前三项顺序核对和投入；事实更新后重新分析，不需要维护每日任务。"
            + "\n\n【建议方案】\n先处理确认收益更明确且不挤占运营现金流的项目。"
            + investment_block
            + "\n\n【计算依据】\n仅使用已审核公式；本次没有完整前后数字时不执行公式计算。"
            + "\n\n【计算结果】\n没有满足计算条件的项目显示为未计算。"
            + f"\n\n【模型状态】\n{model_id or '未记录'}未提供可用顾问正文，或原正文没有提供可追溯的本地依据编号；"
            + "已使用本地确定性决策规则。"
        )

    @staticmethod
    def _append_model_trace(
        response: str, *, requested_model: str, actual_model: str
    ) -> str:
        text = str(response or "").rstrip()
        requested = str(requested_model or "未记录")
        actual = str(actual_model or "未返回")
        if "requested_model:" in text and "actual_model:" in text:
            return text
        return (
            text
            + "\n\n【模型调用记录】"
            + f"\nrequested_model: {requested}"
            + f"\nactual_model: {actual}"
        )

    @classmethod
    def _team_analysis_fallback(
        cls,
        context: Mapping[str, Any],
        *,
        reason: str,
        model_id: str,
    ) -> str:
        return cls._advisor_decision_fallback(
            context, reason=reason, model_id=model_id
        )

    @staticmethod
    def _candidate_equipment_from_question(question: str) -> dict[str, Any]:
        """Extract only explicit compatibility fields; never guess attributes."""
        text = str(question or "")
        weapon_types = (
            "双短剑", "斧钺", "飘带", "环圈", "魔棒", "法杖",
            "枪", "剑", "扇", "鞭", "爪", "锤", "刀",
        )
        categories = ("女衣", "男衣", "铠甲", "头盔", "发钗", "项链", "腰带", "鞋子", "灵饰")
        weapon_type = next((item for item in weapon_types if item in text), "")
        category = next((item for item in categories if item in text), "")
        if not weapon_type and not category and "武器" not in text and "装备" not in text:
            return {}
        level_match = re.search(r"(?<!\d)(\d{2,3})\s*级?", text)
        result: dict[str, Any] = {
            "object_type": "装备",
            "slot": "武器" if weapon_type or "武器" in text else category,
            "equipment_category": category,
            "weapon_type": weapon_type,
            "item_level": int(level_match.group(1)) if level_match else None,
            "source": "用户问题中明确写出的兼容字段",
        }
        numeric_fields = {
            "damage_stat": ("伤害", "伤"),
            "hit_stat": ("命中",),
            "defense_stat": ("防御", "防"),
            "hp_stat": ("气血", "血"),
            "mp_stat": ("魔法",),
            "spirit_stat": ("灵力", "灵"),
            "speed_stat": ("速度", "敏捷"),
            "spell_damage_stat": ("法伤",),
        }
        for field, labels in numeric_fields.items():
            for label in labels:
                match = re.search(rf"{re.escape(label)}\s*[:：]?\s*(\d+(?:\.\d+)?)", text)
                if match:
                    result[field] = float(match.group(1))
                    break
        gem_match = re.search(r"(\d{1,2})\s*锻\s*([^，。；\s]{1,8})", text)
        if gem_match:
            result["gem_level"] = int(gem_match.group(1))
            result["gem_type"] = gem_match.group(2)
        for field, label in (("special_skill", "特技"), ("special_effect", "特效")):
            match = re.search(
                rf"{label}\s*[:：]?\s*([\u4e00-\u9fffA-Za-z0-9·]{{2,12}})", text
            )
            if match:
                result[field] = match.group(1)
        price_match = re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:万|[Ww])", text)
        if price_match:
            result["price_wan"] = float(price_match.group(1))
        socket_match = re.search(r"([一二三四五六1-6])\s*孔", text)
        if socket_match:
            socket_map = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
            result["socket_count"] = socket_map.get(
                socket_match.group(1), int(socket_match.group(1)) if socket_match.group(1).isdigit() else None
            )
        return result

    @staticmethod
    def _numeric_formula_source(source: Mapping[str, Any]) -> dict[str, float]:
        aliases = {
            "damage": ("damage", "damage_stat", "base_damage", "weapon_damage", "伤害"),
            "hit": ("hit", "hit_stat", "命中"),
            "defense": ("defense", "defense_stat", "防御"),
            "hp": ("hp", "hp_stat", "气血"),
            "mp": ("mp", "mp_stat", "魔法"),
            "spirit": ("spirit", "spirit_stat", "灵力"),
            "speed": ("speed", "speed_stat", "速度"),
            "spell_damage": ("spell_damage", "spell_damage_stat", "法伤"),
            "growth": ("growth", "成长"),
            "attack_qualification": ("attack_qualification", "攻击资质"),
            "defense_qualification": ("defense_qualification", "防御资质"),
            "health_qualification": ("health_qualification", "体力资质"),
            "mana_qualification": ("mana_qualification", "法力资质"),
            "speed_qualification": ("speed_qualification", "速度资质"),
            "attack_cultivation": ("attack_cultivation", "攻修"),
            "spell_cultivation": ("spell_cultivation", "法修"),
            "defense_cultivation": ("defense_cultivation", "防修"),
            "resistance_cultivation": ("resistance_cultivation", "抗法"),
        }
        result: dict[str, float] = {}
        for canonical, names in aliases.items():
            value = next((source.get(name) for name in names if source.get(name) not in (None, "")), None)
            if value is None:
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            result[canonical] = numeric
            for name in names:
                result[name] = numeric
        return result

    def _preview_formula_calculations(
        self,
        formulas: Sequence[Mapping[str, Any]],
        accounts: Sequence[Mapping[str, Any]],
        attachment_context: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        if self.formula_repository is None:
            return []
        target_rows = [
            dict(item.get("structured_data") or {})
            for item in attachment_context
            if item.get("attachment_kind") == "IMAGE" and item.get("structured_data")
        ]
        target = target_rows[0] if target_rows else {}
        current: dict[str, Any] = {}
        if accounts:
            account = accounts[0]
            current.update(account.get("character") or {})
            current.update(account.get("cultivation") or {})
            equipment = account.get("equipment") or []
            pets = account.get("pets") or []
            if target.get("object_type") == "装备" and equipment:
                slot = str(target.get("slot") or "")
                selected = next((item for item in equipment if not slot or item.get("slot") == slot), equipment[0])
                # The same variable name can exist on the character and on the
                # equipment.  For an equipment comparison, the equipment value
                # must win; character damage is not weapon base damage.
                current = dict(selected)
            elif target.get("object_type") == "宝宝" and pets:
                current = dict(pets[0])
        sources = {
            "current": self._numeric_formula_source(current),
            "target": self._numeric_formula_source(target),
        }
        previews: list[dict[str, Any]] = []
        for formula in formulas:
            expression = str(formula.get("expression") or "").strip()
            if not expression:
                continue
            variable_names = list((formula.get("variables") or {}).keys())
            if not variable_names:
                variable_names = [
                    name for name in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", expression)
                    if name not in {"min", "max", "round", "abs"}
                ]
            row: dict[str, Any] = {
                "formula_id": formula.get("formula_id"),
                "formula_name": formula.get("formula_name"),
                "source_reference": formula.get("source_reference"),
                "required_variables": variable_names,
                "results": {},
            }
            for source_name, values in sources.items():
                if not variable_names or any(name not in values for name in variable_names):
                    continue
                preview = self.formula_repository.preview_calculate(
                    int(formula["formula_id"]), {name: values[name] for name in variable_names}
                )
                row["results"][source_name] = preview
            current_result = (row["results"].get("current") or {}).get("result_value")
            target_result = (row["results"].get("target") or {}).get("result_value")
            if current_result is not None and target_result is not None:
                row["difference"] = float(target_result) - float(current_result)
            if row["results"]:
                previews.append(row)
        return previews

    def _ensure_live_freshness(self, group_id: int) -> dict[str, Any] | None:
        """Throttle filesystem scans; synchronize only when the source manifest changed."""
        if self.live_sync_service is None:
            return None
        now = time.monotonic()
        if self._last_live_check is not None and now - self._last_live_check_at < 60.0:
            return dict(self._last_live_check)
        detected = self.live_sync_service.detect_changes()
        if detected.get("needs_sync"):
            report = self.live_sync_service.ensure_current(int(group_id)).as_dict()
        else:
            report = {
                "status": "CURRENT",
                "scanned_files": detected.get("scanned_files", 0),
                "needs_sync": False,
            }
        self._last_live_check_at = now
        self._last_live_check = dict(report)
        return report

    def _collect_context(
        self,
        group_id: int,
        question: str,
        question_type: str,
        *,
        conversation_id: str,
        memory_bundle: Mapping[str, Any],
        attachments: Sequence[Mapping[str, Any]] = (),
        query_route: Mapping[str, Any] | None = None,
        structured_bundle: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build a small evidence packet from structured memory and on-demand indexes."""
        account_facts = dict(memory_bundle.get("account_facts") or {})
        structured_accounts = [dict(item) for item in (structured_bundle or {}).get("accounts") or []]
        all_accounts = structured_accounts or [
            dict(item) for item in account_facts.get("accounts") or []
        ]
        working = self.memory_manager.load_working_memory(
            conversation_id, str(memory_bundle.get("source_signature") or "")
        )
        route_type = str((query_route or {}).get("primary_type") or "")
        route_modes = self._route_modes(query_route)
        route_needs_model = bool((query_route or {}).get("needs_model", True))
        analytical_tokens = ("建议", "提升", "培养", "怎么", "短板", "分析", "对比", "比较", "适合", "更换")
        fact_lookup_only = (route_type == "ACCOUNT" and not route_needs_model) or (question_type == "账号分析" and any(
            token in question for token in ("账号属性", "人物属性", "已有数据", "账号资料", "现在多少", "当前属性")
        ) and not any(token in question for token in analytical_tokens))
        explicit = [item for item in all_accounts if self._account_matches_question(item, question)]
        if route_type in {
            "TEAM_ANALYSIS", "ACTIVITY_RECOMMENDATION", "INVESTMENT_ANALYSIS",
            "EQUIPMENT_DECISION", "PET_DECISION",
        }:
            focused = [
                item for item in all_accounts
                if "辅助" not in str(item.get("account_type") or "")
                and int(item.get("slot_no") or 0) != 5
            ]
        elif explicit:
            focused = explicit
        elif fact_lookup_only:
            # A generic fact request such as “我的账号属性” means the complete
            # roster.  The auxiliary account is still an account fact, even
            # though it must never be evaluated as a combat character.
            focused = all_accounts
        elif working and any(token in question for token in ("继续", "这个", "它", "他", "刚才", "再看")):
            focus_ids = {int(value) for value in working.get("focus_account_ids") or []}
            focused = [item for item in all_accounts if int(item.get("account_id") or 0) in focus_ids]
        else:
            focused = [
                item for item in all_accounts
                if "辅助" not in str(item.get("account_type") or "")
                and int(item.get("slot_no") or 0) != 5
            ]
        if not focused:
            focused = all_accounts

        detailed = (
            fact_lookup_only
            or len(focused) <= 2
            or question_type in {"装备分析", "宝宝分析", "价格分析", "投资判断"}
            or route_type in {
                "TEAM_ANALYSIS", "ACCOUNT", "INVESTMENT", "INVESTMENT_ANALYSIS",
                "ACTIVITY_RECOMMENDATION", "EQUIPMENT_DECISION", "PET_DECISION",
            }
        )
        accounts = [self._compact_account(item, detailed=detailed) for item in focused]
        auxiliary_accounts = [
            self._compact_account(item, detailed=True)
            for item in all_accounts
            if "辅助" in str(item.get("account_type") or "")
            or int(item.get("slot_no") or 0) == 5
        ]
        current_ids = [
            int(item["snapshot_id"])
            for item in [*accounts, *auxiliary_accounts]
            if item.get("snapshot_id")
        ]
        group = dict(account_facts.get("group") or {})
        query_count = 1
        knowledge_search_count = 0
        level_context = {
            "levels": [], "structured_guides": [],
            "policy": "等级生态库未接入，禁止给确定培养路线。",
        }
        if self.level_strategy_repository is not None and not fact_lookup_only:
            self.level_strategy_repository.synchronize()
            level_context = self.level_strategy_repository.context_for_accounts(
                accounts, question, limit_per_level=5
            )
            query_count += 3
            knowledge_search_count += 1
        elif not fact_lookup_only:
            # Lightweight test/custom repository compatibility. Production always
            # uses the persistent level strategy database above.
            levels = sorted(
                {
                    int((item.get("character") or {}).get("level"))
                    for item in accounts
                    if (item.get("character") or {}).get("level") not in (None, "")
                }
            )
            try:
                fallback_guides = self.knowledge_repository.search_knowledge(question, limit=5)
            except Exception:
                fallback_guides = []
            level_context = {
                "levels": [
                    {
                        "level": level, "is_mainstream": level in {69, 109, 129, 159, 175},
                        "ecosystem": f"{level}级成熟生态" if level in {69, 109, 129, 159, 175} else "非主流等级",
                    }
                    for level in levels
                ],
                "structured_guides": [
                    {
                        "document_id": item.get("document_id"),
                        "title": item.get("document_title") or item.get("file_name"),
                        "category": item.get("category"), "tags": item.get("tags"),
                        "source_position": item.get("source_position") or item.get("location"),
                        "source_excerpt": item.get("snippet") or item.get("content_summary"),
                        "applicable_level": levels[0] if len(levels) == 1 else None,
                    }
                    for item in fallback_guides
                ],
                "policy": "自定义知识仓库兼容模式",
            }
            knowledge_search_count += 1
            query_count += 1
        guides = [
            {
                "document_id": item.get("document_id"),
                "title": item.get("title"),
                "category": item.get("category"),
                "tags": item.get("tags"),
                "location": item.get("source_position"),
                "snippet": item.get("source_excerpt"),
                "applicable_level": item.get("applicable_level"),
                "core_rules": item.get("core_rules") or [],
                "recommended_routes": item.get("recommended_routes") or [],
                "prohibited_items": item.get("prohibited_items") or [],
            }
            for item in level_context.get("structured_guides") or []
        ]
        guide_decision: dict[str, Any] = {}
        if self.guide_decision_engine is not None and not fact_lookup_only:
            try:
                guide_decision = self.guide_decision_engine.analyze_question(
                    int(group_id), question, limit=10
                )
                known_ids = {str(item.get("document_id") or "") for item in guides}
                for source in guide_decision.get("source_documents") or []:
                    document_id = str(source.get("document_id") or "")
                    if not document_id or document_id in known_ids:
                        continue
                    guides.append({
                        "document_id": document_id,
                        "title": source.get("title"),
                        "category": source.get("topic"),
                        "tags": "",
                        "location": source.get("source") or source.get("published_at"),
                        "snippet": source.get("retrieval_summary"),
                        "applicable_level": account_facts.get("common_level"),
                        "core_rules": [],
                        "recommended_routes": [],
                        "prohibited_items": [],
                    })
                    known_ids.add(document_id)
                knowledge_search_count += 1
            except Exception as exc:
                guide_decision = {
                    "guide_count": 0,
                    "error": f"攻略理解层暂不可用：{type(exc).__name__}: {exc}",
                    "safety": "不因攻略理解层异常而编造建议。",
                }

        document_adaptation: dict[str, Any] = {}
        if "DOCUMENT_ADAPTATION_ANALYSIS" in route_modes:
            document_adaptation, guides = self._document_adaptation_context(
                question, guides
            )
            knowledge_search_count += 1
            query_count += 1

        price_records: list[dict[str, Any]] = []
        observations: list[dict[str, Any]] = []
        required_sources = {
            str(value) for value in (query_route or {}).get("required_sources") or []
        }
        price_needed = (
            "price_samples" in required_sources
            or question_type in {"价格分析", "投资判断"}
            or any(
            token in question for token in ("价格", "多少钱", "万", "购买", "买", "卖", "成本")
            )
        )
        if price_needed:
            rows = self.analysis_repository.list_price_records(
                server_name=str(group.get("server_name") or ""), limit=40
            )
            observations = self.analysis_repository.list_market_observations(
                server_name=str(group.get("server_name") or ""), limit=20
            )
            rows = [item for item in rows if str(item.get("credibility_grade") or "C") != "D"]
            rows, observations = self._filter_relevant_price_samples(question, rows, observations)
            price_records = [dict(item) for item in rows[:12]]
            observations = [dict(item) for item in observations[:8]]
            query_count += 2

        investments: list[dict[str, Any]] = []
        if (
            question_type in {"账号分析", "投资判断", "培养路线"}
            or route_type in {
                "INVESTMENT", "INVESTMENT_ANALYSIS", "EQUIPMENT_DECISION", "PET_DECISION"
            }
            or "投资" in question
        ) and not fact_lookup_only:
            investments = [dict(item) for item in self.repository.list_investments(int(group_id))[:12]]
            query_count += 1

        personal: list[dict[str, Any]] = []
        module_keys = modules_for_advisor_query(
            question,
            route_type=route_type,
            question_type=question_type,
            route_modes=route_modes,
        )
        if not fact_lookup_only and module_keys:
            try:
                compact_terms = compact_search_terms(question)
                seen_personal: set[int] = set()
                for module_key in module_keys:
                    rows = self._cached_search(
                        (
                            "personal-module", int(group_id), module_key,
                            compact_terms.casefold(), 3,
                        ),
                        lambda key=module_key: self.knowledge_repository.list_personal_by_module(
                            key,
                            compact_terms,
                            linked_group_id=int(group_id),
                            include_historical=False,
                            limit=3,
                        ),
                    )
                    if not rows and compact_terms:
                        rows = self._cached_search(
                            ("personal-module-latest", int(group_id), module_key, 2),
                            lambda key=module_key: self.knowledge_repository.list_personal_by_module(
                                key,
                                linked_group_id=int(group_id),
                                include_historical=False,
                                limit=2,
                            ),
                        )
                    for item in rows:
                        document_id = int(item.get("personal_document_id") or 0)
                        if not document_id or document_id in seen_personal:
                            continue
                        seen_personal.add(document_id)
                        personal.append(self._personal_item(item))
                        if len(personal) >= 8:
                            break
                    if len(personal) >= 8:
                        break
                query_count += len(module_keys)
                knowledge_search_count += len(module_keys)
            except Exception:
                personal = []
        if any(token in question for token in ("历史方案", "DeepSeek", "过去方案", "以前建议")):
            try:
                historical = self._cached_search(
                    ("personal-history", int(group_id), question.casefold(), 4),
                    lambda: self.knowledge_repository.search_personal(
                        question, linked_group_id=int(group_id), include_old_versions=False, limit=4
                    ),
                )
                known = {int(item.get("personal_document_id") or 0) for item in personal}
                personal.extend(
                    self._personal_item(item)
                    for item in historical
                    if int(item.get("personal_document_id") or 0) not in known
                )
                personal = personal[:8]
                query_count += 1
                knowledge_search_count += 1
            except Exception:
                pass

        rules = {"database": "未接入", "relevant_rules": []}
        if self.game_rule_repository is not None and (
            question_type in {"装备分析", "宝宝分析"}
            or route_type in {"EQUIPMENT_DECISION", "PET_DECISION"}
        ):
            rules = {
                "database": "game_rule_database",
                "relevant_rules": self.game_rule_repository.relevant_rules(question, limit=8),
            }
            query_count += 1

        formulas: list[dict[str, Any]] = []
        if self.formula_repository is not None and (
            question_type in {"装备分析", "宝宝分析", "培养路线", "投资判断"}
            or route_type in {"INVESTMENT_ANALYSIS", "EQUIPMENT_DECISION", "PET_DECISION"}
        ):
            formulas = self.formula_repository.relevant_confirmed(question, limit=8)
            query_count += 1

        history: list[dict[str, Any]] = []
        if any(token in question for token in ("历史", "变化", "之前", "以前", "对比快照")):
            for account in focused[:2]:
                history.append(
                    {
                        "account_id": account.get("account_id"),
                        "character_name": account.get("character_name"),
                        "versions": self.repository.list_snapshots(int(account["account_id"]))[:3],
                    }
                )
                query_count += 1

        horizontal_source = [
            self._compact_account(item, detailed=False)
            for item in all_accounts
            if "辅助" not in str(item.get("account_type") or "")
            and int(item.get("slot_no") or 0) != 5
        ]
        horizontal_comparison = [
            {
                "account_id": item.get("account_id"), "slot_no": item.get("slot_no"),
                "character_name": item.get("character_name"), "sect": item.get("sect"),
                "snapshot_id": item.get("snapshot_id"), "role_position": item.get("role_position"),
                "team_duty": item.get("team_duty") or (item.get("identity") or {}).get("team_duty"),
                "core_attributes": item.get("character") or {},
                "equipment_count": len(item.get("equipment") or item.get("equipment_summary") or []),
                "pet_count": len(item.get("pets") or item.get("pet_summary") or []),
                "cultivation": item.get("cultivation") or {},
            }
            for item in horizontal_source
        ]
        vertical_changes = [
            {
                "account_id": item.get("account_id"),
                "character_name": item.get("character_name"),
                "versions": item.get("versions") or [],
            }
            for item in history
        ]
        cycle_accounts = [
            {
                "account": item,
                "latest_snapshot": {
                    "snapshot_id": item.get("snapshot_id"),
                    "resources": item.get("resources") or {},
                },
            }
            for item in accounts
        ]
        game_coin_cycle = build_game_coin_cycle_context(
            cycle_accounts, [], strategic_goal=str(group.get("strategic_goal") or "SELL_GROWTH")
        )

        team_role_summary = [
            {
                "account_id": item.get("account_id"),
                "slot_no": item.get("slot_no"),
                "character_name": item.get("character_name"),
                "sect": item.get("sect"),
                "team_duty": item.get("team_duty") or (item.get("identity") or {}).get("team_duty") or "未记录",
                "role_position": item.get("role_position") or "未记录",
                "snapshot_id": item.get("snapshot_id"),
            }
            for item in horizontal_source
        ]

        game_version = (
            self.game_rule_repository.current_game_version()
            if self.game_rule_repository is not None else None
        )
        user_decisions = self.analysis_repository.list_user_decisions(int(group_id), limit=20)
        behavior_profile_summary = self.behavior_profile_service.analysis_context_summary(
            int(group_id)
        )
        query_count += 1
        combat_asset_context = self.account_api.get_relevant_combat_assets(
            int(group_id), question, limit=80
        )
        team_assets = list(combat_asset_context.get("items") or [])
        asset_reference = {
            "mode": "ASSET_REFERENCE",
            "requested": "ASSET_REFERENCE" in route_modes,
            "source": "StructuredAccountAPI.get_relevant_combat_assets",
            "inventory_statuses": ["BACKUP", "STORAGE", "SELL"],
            "items": self._compact_asset_reference(team_assets),
            "account_inventory_summaries": [
                {
                    "account_id": row.get("account_id"),
                    "slot_no": row.get("slot_no"),
                    "character_name": row.get("character_name"),
                    "inventory": self._team_pick(
                        dict(row.get("resources") or {}),
                        (
                            "warehouse_summary", "inventory_summary",
                            "available_resources", "game_coin", "game_coin_wan",
                        ),
                    ),
                }
                for row in [*accounts, *auxiliary_accounts]
                if self._team_pick(
                    dict(row.get("resources") or {}),
                    (
                        "warehouse_summary", "inventory_summary",
                        "available_resources", "game_coin", "game_coin_wan",
                    ),
                )
            ],
        }
        asset_reference["count"] = len(asset_reference["items"])
        asset_reference["price_reference_count"] = (
            len(price_records) + len(observations)
        )
        asset_reference["policy"] = (
            "仅列出当前已登记仓库/备用/待售资产；价格样本不足时不得估价"
        )
        query_count += 1
        if self.runtime_repository is not None:
            # The V2 combat index is authoritative for account/warehouse assets.
            # Keep the legacy runtime pool only as a bounded compatibility fallback.
            if not team_assets:
                team_assets = self.runtime_repository.list_team_assets(int(group_id), limit=40)
            approved_public_knowledge = self.runtime_repository.approved_knowledge_context(limit=12)
            document_matches = self.runtime_repository.search_knowledge_documents(
                question, limit=8
            )
            by_document = {str(item.get("document_id") or ""): item for item in document_matches}
            for item in approved_public_knowledge:
                match = by_document.get(str(item.get("document_id") or ""))
                if match:
                    item["matched_chunk"] = match.get("content")
                    item["matched_heading"] = match.get("heading")
                    item["context_chunks"] = match.get("context_chunks") or []
                    item["source_url"] = match.get("source_url")
            query_count += 1
        else:
            team_assets = []
            approved_public_knowledge = []

        planner_context: dict[str, Any] = {}
        if bool((query_route or {}).get("planner_required")):
            planner_context = self.investment_planner.build(
                question,
                accounts=accounts,
                investments=investments,
                price_records=price_records,
                team_assets=team_assets,
                game_version=game_version,
            )
            planner_context["complex_planning_run_id"] = self.analysis_repository.add_complex_planning_run(
                {
                    "group_id": int(group_id),
                    "question": question,
                    "route_type": route_type or "INVESTMENT",
                    "game_version_code": str((game_version or {}).get("version_code") or ""),
                    **planner_context,
                }
            )
            query_count += 1

        attachment_context = self.attachment_service.compact_context(attachments)
        equipment_candidate: dict[str, Any] = {}
        if question_type == "装备分析" or route_type == "EQUIPMENT_DECISION":
            equipment_candidate = next(
                (
                    dict(item.get("structured_data") or {})
                    for item in attachment_context
                    if item.get("structured_data")
                    and str((item.get("structured_data") or {}).get("object_type") or "") == "装备"
                ),
                {},
            )
            if not equipment_candidate:
                equipment_candidate = self._candidate_equipment_from_question(question)
        pet_candidate: dict[str, Any] = {}
        if question_type == "宝宝分析" or route_type == "PET_DECISION":
            pet_candidate = next(
                (
                    dict(item.get("structured_data") or {})
                    for item in attachment_context
                    if item.get("structured_data")
                    and str((item.get("structured_data") or {}).get("object_type") or "")
                    in {"宝宝", "召唤兽", "宠物"}
                ),
                {},
            )
        compatibility_checks: list[dict[str, Any]] = []
        if self.game_rule_repository is not None and equipment_candidate:
            for account in accounts:
                character_identity = {
                    **dict(account.get("identity") or {}),
                    **dict(account.get("character") or {}),
                }
                compatibility_checks.append(
                    {
                        "account_id": account.get("account_id"),
                        "slot_no": account.get("slot_no"),
                        "character_name": account.get("character_name"),
                        "snapshot_id": account.get("snapshot_id"),
                        "result": self.game_rule_repository.check_equipment_compatibility(
                            character_identity, equipment_candidate
                        ),
                    }
                )
        equipment_allocation_audit: list[dict[str, Any]] = []
        if "EQUIPMENT_REALLOCATION" in route_modes:
            numeric_fields = (
                "hit", "hit_stat", "damage_stat", "defense_stat", "hp_stat",
                "mp_stat", "spirit_stat", "speed_stat", "spell_damage_stat",
                "strength_stat", "magic_stat", "constitution_stat",
                "endurance_stat", "agility_stat", "gem_level", "rune_socket_count",
            )
            for account in accounts:
                identity = {
                    **dict(account.get("identity") or {}),
                    **dict(account.get("character") or {}),
                }
                item_rows: list[dict[str, Any]] = []
                for item in list(account.get("equipment") or [])[:12]:
                    current = dict(item)
                    calculated_effects = self.equipment_effect_calculator.calculate_item(
                        current,
                        character=dict(account.get("character") or {}),
                        account=account,
                    )
                    compatibility = (
                        self.game_rule_repository.check_equipment_compatibility(identity, current)
                        if self.game_rule_repository is not None
                        else {"status": "UNCHECKED", "conclusion": "当前未加载角色装备规则"}
                    )
                    known_numeric = [
                        field for field in numeric_fields
                        if current.get(field) not in (None, "")
                    ]
                    compatible_slots: list[int] = []
                    blocked_slots: list[int] = []
                    unknown_slots: list[int] = []
                    if self.game_rule_repository is not None:
                        for target in accounts:
                            target_identity = {
                                **dict(target.get("identity") or {}),
                                **dict(target.get("character") or {}),
                            }
                            target_result = self.game_rule_repository.check_equipment_compatibility(
                                target_identity, current
                            )
                            target_slot = int(target.get("slot_no") or 0)
                            target_status = str(target_result.get("status") or "UNKNOWN")
                            if target_status == "ALLOWED":
                                compatible_slots.append(target_slot)
                            elif target_status == "BLOCKED":
                                blocked_slots.append(target_slot)
                            else:
                                unknown_slots.append(target_slot)
                    item_rows.append(
                        {
                            "slot": current.get("slot"),
                            "item_name": current.get("item_name"),
                            "item_level": current.get("item_level"),
                            "known_numeric_fields": known_numeric,
                            "attributes": self._team_pick(
                                current,
                                numeric_fields + (
                                    "gem_type", "gem_level", "gem_summary",
                                    "rune_combination", "special_skill",
                                    "special_effect", "special_effects", "set_effect",
                                ),
                            ),
                            "calculated_effects": calculated_effects,
                            "compatibility": compatibility,
                            "compatible_target_slots": compatible_slots,
                            "blocked_target_slots": blocked_slots,
                            "unknown_target_slots": unknown_slots,
                        }
                    )
                equipment_allocation_audit.append(
                    {
                        "account_id": account.get("account_id"),
                        "slot_no": account.get("slot_no"),
                        "character_name": account.get("character_name"),
                        "role_position": account.get("role_position"),
                        "sect": account.get("sect"),
                        "recorded_count": len(account.get("equipment") or []),
                        "loadout_calculation": self.equipment_effect_calculator.calculate_loadout(
                            list(account.get("equipment") or []),
                            character=dict(account.get("character") or {}),
                            account=account,
                        ),
                        "items": item_rows,
                    }
                )
        formula_calculations = self._preview_formula_calculations(
            formulas, accounts, attachment_context
        )
        equipment_baseline: dict[str, Any] = {}
        if self.equipment_knowledge_service is not None and equipment_candidate:
            evaluated_candidate = dict(equipment_candidate)
            comparable_prices: list[float] = []
            comparable_ids: list[str] = []
            for row in price_records:
                value = row.get("game_coin_amount_wan")
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number > 0:
                    comparable_prices.append(number)
                    comparable_ids.append(f"price:{row.get('price_record_id')}")
            for row in observations:
                value = row.get("game_coin_price_wan")
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number > 0:
                    comparable_prices.append(number)
                    comparable_ids.append(f"observation:{row.get('market_observation_id')}")
            if len(comparable_prices) >= 2:
                ordered = sorted(comparable_prices)
                middle = len(ordered) // 2
                median = (
                    ordered[middle]
                    if len(ordered) % 2
                    else (ordered[middle - 1] + ordered[middle]) / 2
                )
                evaluated_candidate["market_median_wan"] = median
                evaluated_candidate["market_reference_ids"] = comparable_ids
            equipment_baseline = self.equipment_knowledge_service.evaluate(evaluated_candidate)
        game_knowledge_catalog = (
            self.game_knowledge_catalog_service.ai_context(question, limit=10)
            if self.game_knowledge_catalog_service is not None else {}
        )
        try:
            ai_advisor_context = self.advisor_context_service.build(
                int(group_id), question=question, route_type=route_type
            )
            query_count += 1
        except Exception as exc:
            ai_advisor_context = {
                "context_type": AI_ADVISOR_CONTEXT_VERSION,
                "error": f"统一顾问上下文暂不可用：{type(exc).__name__}: {exc}",
                "safety_policy": {"read_only": True, "facts_mutated": False},
            }
        context = {
            "question": question,
            "question_type": question_type,
            "fact_lookup_only": fact_lookup_only,
            "group": group,
            "user_rules": memory_bundle.get("user_rules") or {},
            "long_term_goal": memory_bundle.get("long_term_goal") or {},
            "accounts": accounts,
            "auxiliary_accounts": [
                {
                    **dict(item),
                    "policy": "辅助账号：只允许仓库资产、摆摊、历史价格和物品变现分析",
                }
                for item in auxiliary_accounts
            ],
            "all_snapshot_ids": current_ids,
            "combat_snapshot_ids": current_ids,
            "fact_priority_policy": "最新确认事实快照优先；历史版本和历史AI方案不得覆盖当前事实",
            "structured_numeric_policy": {
                "priority": "人物、装备、宝宝和宠装的结构化数字字段优先于摘要文字",
                "comparison": "只有当前值和目标值都有明确数字时才计算差值",
                "missing": "缺失字段显示未记录，不根据名称猜数字",
            },
            "level_strategy": level_context,
            "guides": guides,
            "guide_decision": guide_decision,
            "document_adaptation": document_adaptation,
            "personal_library": personal,
            "personal_policy": "AI历史方案仅供参考，不能作为当前账号事实",
            "price_records": price_records,
            "market_observations": observations,
            "price_policy": "A真实成交>B摆摊观察>C历史估值；D预算排除；少于2条只可显示观察信息",
            "investments": investments,
            "snapshot_history": history,
            "horizontal_account_comparison": horizontal_comparison,
            "team_role_summary": team_role_summary,
            "vertical_snapshot_changes": vertical_changes,
            "game_coin_cycle": game_coin_cycle,
            "game_version": game_version,
            "user_decision_memory": user_decisions,
            "user_decision_policy": "只用于理解已执行、暂缓或拒绝的偏好；不得覆盖账号事实。",
            "confirmed_user_behavior_profile": behavior_profile_summary,
            "user_behavior_profile_policy": (
                "只使用已确认ACTIVE画像；候选、拒绝和撤销画像不影响分析。"
                "画像只能调整建议排序、表达方式和提醒优先级。"
            ),
            "team_asset_pool": team_assets,
            "combat_asset_context": combat_asset_context,
            "asset_reference": asset_reference,
            "approved_public_knowledge": approved_public_knowledge,
            "public_knowledge_policy": "仅CONFIRMED候选可用；按S>A>B>C优先并显示来源名称与时间。",
            "complex_investment_planner": planner_context,
            "game_rule_database": rules,
            "equipment_candidate": equipment_candidate,
            "pet_candidate": pet_candidate,
            "equipment_compatibility": compatibility_checks,
            "equipment_allocation_audit": equipment_allocation_audit,
            "equipment_baseline": equipment_baseline,
            "game_knowledge_catalog": game_knowledge_catalog,
            "game_knowledge_catalog_policy": (
                "只使用已确认、带来源的游戏实体；覆盖缺口不得由模型补猜。"
            ),
            "formula_database": {
                "confirmed_formulas": formulas,
                "calculation_previews": formula_calculations,
                "available": self.formula_repository is not None,
                "policy": (
                    "公式已自动审核；只允许CONFIRMED参与计算，"
                    "REJECTED/CONFLICTED仅保留审计依据"
                ),
            },
            "chat_attachments": attachment_context,
            "attachment_policy": "临时读取；图片识别必须经用户确认；未经确认不进入任何正式数据库",
            "memory_stats": {
                "long_term_memory_hit": bool(memory_bundle.get("memory_hit")),
                "working_memory_hit": bool(working),
                "knowledge_search_count": knowledge_search_count,
                "database_query_count": query_count,
                "source_signature": memory_bundle.get("source_signature"),
                "guide_decision_cache_hit": bool(guide_decision.get("cache_hit")),
            },
            "rule_version": CHAT_RULE_VERSION,
            "ai_advisor_context": ai_advisor_context,
            "query_route": dict(query_route or {}),
            "structured_account_api": {
                "used": bool(structured_accounts),
                "api_chain": list((structured_bundle or {}).get("api_chain") or []),
                "combat_asset_api_chain": list((structured_bundle or {}).get("combat_asset_api_chain") or []),
                "combat_asset_selective_loading": bool(combat_asset_context.get("selective")),
                "combat_asset_categories": list(combat_asset_context.get("categories") or []),
                "combat_asset_statuses": list(combat_asset_context.get("statuses") or []),
            },
        }
        context["advisor_decision_output_required"] = self._decision_output_required(
            route_type, question
        )
        context["china_user_decision_profile"] = self.china_user_decision_profile.build(
            question=question,
            context=context,
        )
        context["decision_style_context"] = dict(
            context["china_user_decision_profile"].get("decision_style_context") or {}
        )
        if context["advisor_decision_output_required"]:
            context["advisor_decision_seed"] = self._build_advisor_decision_seed(
                int(group_id), route_type, question, context
            )
        self.memory_manager.save_working_memory(
            conversation_id,
            int(group_id),
            [int(item["account_id"]) for item in focused if item.get("account_id")],
            {
                "question_type": question_type,
                "account_names": [item.get("character_name") for item in focused],
                "attachment_hashes": [item.get("content_hash") for item in attachments],
            },
            str(memory_bundle.get("source_signature") or ""),
        )
        return context

    @staticmethod
    def _trim_context_for_route(context: dict[str, Any]) -> dict[str, Any]:
        route_type = str((context.get("query_route") or {}).get("primary_type") or "INVESTMENT")
        keep_by_route = {
            "TEAM_ANALYSIS": {
                "question", "question_type", "group", "accounts", "auxiliary_accounts",
                "all_snapshot_ids", "fact_priority_policy", "structured_numeric_policy",
                "level_strategy", "guides", "investments", "game_coin_cycle",
                "guide_decision", "document_adaptation",
                "snapshot_history", "vertical_snapshot_changes",
                "horizontal_account_comparison", "personal_library", "personal_policy",
                "team_role_summary", "game_version", "user_decision_memory", "combat_asset_context",
                "user_decision_policy", "team_asset_pool", "complex_investment_planner",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "user_rules", "long_term_goal",
                "memory_stats", "query_route", "rule_version", "structured_account_api",
                "advisor_decision_output_required", "advisor_decision_seed",
            },
            "ACCOUNT": {
                "question", "question_type", "fact_lookup_only", "group", "accounts",
                "auxiliary_accounts", "all_snapshot_ids", "fact_priority_policy",
                "structured_numeric_policy", "user_rules", "long_term_goal", "memory_stats",
                "query_route", "rule_version", "chat_attachments", "attachment_policy",
                "game_version", "user_decision_memory", "user_decision_policy",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "advisor_decision_output_required", "advisor_decision_seed", "combat_asset_context",
            },
            "INVESTMENT_ANALYSIS": {
                "question", "question_type", "group", "accounts", "auxiliary_accounts",
                "all_snapshot_ids", "fact_priority_policy", "structured_numeric_policy",
                "level_strategy", "guides", "guide_decision", "investments",
                "price_records", "market_observations", "price_policy", "game_coin_cycle",
                "horizontal_account_comparison", "team_role_summary", "team_asset_pool", "combat_asset_context",
                "asset_reference",
                "complex_investment_planner", "formula_database", "game_version",
                "memory_stats", "query_route", "rule_version", "structured_account_api",
                "advisor_decision_output_required", "advisor_decision_seed",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
            },
            "ACTIVITY_RECOMMENDATION": {
                "question", "question_type", "group", "accounts", "auxiliary_accounts",
                "all_snapshot_ids", "fact_priority_policy", "structured_numeric_policy",
                "level_strategy", "guides", "guide_decision", "investments",
                "team_role_summary", "game_version", "memory_stats", "query_route", "combat_asset_context",
                "rule_version", "structured_account_api", "advisor_decision_output_required",
                "advisor_decision_seed",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
            },
            "EQUIPMENT_DECISION": {
                "question", "question_type", "group", "accounts", "all_snapshot_ids",
                "fact_priority_policy", "structured_numeric_policy", "level_strategy",
                "guides", "guide_decision", "price_records", "market_observations",
                "price_policy", "investments", "game_coin_cycle", "game_rule_database",
                "equipment_candidate", "equipment_compatibility",
                "equipment_allocation_audit", "equipment_baseline",
                "team_asset_pool", "asset_reference", "formula_database",
                "horizontal_account_comparison", "team_role_summary", "game_version", "combat_asset_context",
                "memory_stats", "query_route", "rule_version", "structured_account_api",
                "advisor_decision_output_required", "advisor_decision_seed",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
            },
            "PET_DECISION": {
                "question", "question_type", "group", "accounts", "all_snapshot_ids",
                "fact_priority_policy", "structured_numeric_policy", "level_strategy",
                "guides", "guide_decision", "price_records", "market_observations",
                "price_policy", "investments", "game_coin_cycle", "game_rule_database",
                "pet_candidate", "formula_database", "horizontal_account_comparison",
                "team_role_summary", "game_version", "combat_asset_context", "memory_stats",
                "query_route", "rule_version", "structured_account_api",
                "advisor_decision_output_required", "advisor_decision_seed",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
                "confirmed_user_behavior_profile", "user_behavior_profile_policy",
            },
            "PRICE": {
                "question", "question_type", "group", "accounts", "price_records",
                "market_observations", "price_policy", "level_strategy", "guides", "all_snapshot_ids", "user_rules",
                "guide_decision",
                "long_term_goal", "memory_stats", "query_route", "rule_version",
                "chat_attachments", "attachment_policy", "game_rule_database",
                "equipment_candidate", "equipment_compatibility", "structured_account_api",
                "game_version", "user_decision_memory", "team_asset_pool", "combat_asset_context",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
            },
            "CALCULATION": {
                "question", "question_type", "group", "accounts", "formula_database",
                "game_rule_database", "level_strategy", "guides", "all_snapshot_ids", "structured_numeric_policy",
                "guide_decision",
                "user_rules", "long_term_goal", "memory_stats", "query_route", "rule_version",
                "chat_attachments", "attachment_policy",
                "game_version", "user_decision_memory",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
            },
            "KNOWLEDGE": {
                "question", "question_type", "group", "level_strategy", "guides",
                "guide_decision",
                "game_rule_database",
                "memory_stats", "query_route", "rule_version", "game_version",
                "approved_public_knowledge", "public_knowledge_policy",
                "game_knowledge_catalog", "game_knowledge_catalog_policy",
            },
        }
        keep_by_route["KNOWLEDGE_QUERY"] = keep_by_route["KNOWLEDGE"]
        keep = keep_by_route.get(route_type)
        if not keep or (route_type == "ACCOUNT" and not context.get("fact_lookup_only")):
            return context
        keep = set(keep) | {
            "china_user_decision_profile", "decision_style_context", "ai_advisor_context",
            "personal_library", "personal_policy",
        }
        return {key: value for key, value in context.items() if key in keep}

    @staticmethod
    def _context_gaps(context: Mapping[str, Any], question_type: str) -> list[str]:
        gaps: list[str] = []
        route_type = str((context.get("query_route") or {}).get("primary_type") or "")
        route_modes = AdvisorChatService._route_modes(context.get("query_route") or {})
        equipment_reallocation = "EQUIPMENT_REALLOCATION" in route_modes
        if route_type in {"KNOWLEDGE", "KNOWLEDGE_QUERY"}:
            has_catalog = bool((context.get("game_knowledge_catalog") or {}).get("matches"))
            has_public = bool(context.get("approved_public_knowledge"))
            has_guides = bool(context.get("guides"))
            has_personal = bool(context.get("personal_library"))
            return [] if (has_catalog or has_public or has_guides or has_personal) else ["已确认的相关知识来源"]
        accounts = context.get("accounts") or []
        if not accounts:
            return ["当前账号最新确认快照"]
        level_rows = (context.get("level_strategy") or {}).get("levels") or []
        level_required = route_type not in {"PRICE", "ACCOUNT"}
        if not level_rows and not context.get("fact_lookup_only") and level_required:
            gaps.append("账号等级数字")
        elif level_rows and level_required and all(not item.get("is_mainstream") for item in level_rows):
            gaps.append("对应69/109/129/159/175成熟等级生态")
        if (
            question_type in {"账号分析", "装备分析", "宝宝分析", "培养路线", "任务规划", "投资判断"}
            and not context.get("fact_lookup_only")
            and not equipment_reallocation
        ):
            if not context.get("guides"):
                gaps.append("当前账号同等级的已确认攻略")
        if question_type == "装备分析" and not any(item.get("equipment") for item in accounts):
            gaps.append("当前装备结构化数字")
        if question_type == "宝宝分析" and not any(item.get("pets") for item in accounts):
            gaps.append("当前宝宝数字或宝宝明细")
        if question_type == "价格分析" and (
            len(context.get("price_records") or []) + len(context.get("market_observations") or []) < 2
        ):
            gaps.append("至少2条与当前物品明确可比的A/B/C级价格样本")
        question_text = str(context.get("question") or "")
        formula_needed = any(
            token.lower() in question_text.lower()
            for token in (
                "公式", "计算", "提升多少", "预计伤害", "总伤", "属性折算",
                "提升百分比", "收益率", "ROI", "回本周期", "估值增加",
            )
        ) or bool((context.get("advisor_decision_seed") or {}).get("formula_action_required"))
        if formula_needed and (context.get("formula_database") or {}).get("available") and question_type in {"装备分析", "宝宝分析", "培养路线"} and not (
            (context.get("formula_database") or {}).get("confirmed_formulas")
        ):
            gaps.append("已审核的对应游戏公式（公式候选需先审核）")
        elif formula_needed and question_type in {"装备分析", "宝宝分析", "培养路线"} and (
            (context.get("formula_database") or {}).get("confirmed_formulas")
            and not (context.get("formula_database") or {}).get("calculation_previews")
        ):
            gaps.append("已审核公式所需的当前值与目标值数字")
        return list(dict.fromkeys(gaps))

    @staticmethod
    def _partial_information_answer(context: Mapping[str, Any], gaps: Sequence[str]) -> str:
        known: list[str] = []
        for item in context.get("accounts") or []:
            character = item.get("character") or {}
            person_values = [
                f"{key}={character[key]}" for key in (
                    "level", "hp", "mp", "damage", "spell_damage", "defense",
                    "spell_defense", "speed", "strength", "magic", "constitution",
                    "endurance", "agility",
                )
                if character.get(key) not in (None, "")
            ]
            skill_levels = character.get("skill_levels_json") or character.get("skills") or {}
            if isinstance(skill_levels, str):
                try:
                    skill_levels = json.loads(skill_levels)
                except (TypeError, ValueError):
                    skill_levels = {}
            equipment = item.get("equipment") or item.get("equipment_summary") or []
            equipment_values = [
                f"{entry.get('slot') or '未记录部位'}={entry.get('item_name') or '未记录名称'}"
                + (
                    "（" + "、".join(
                        f"{key}={entry[key]}" for key in (
                            "item_level", "hit", "damage_stat", "defense_stat", "hp_stat",
                            "mp_stat", "spirit_stat", "speed_stat", "spell_damage_stat",
                            "gem_level", "rune_socket_count",
                        ) if entry.get(key) not in (None, "")
                    ) + "）"
                    if any(entry.get(key) not in (None, "") for key in (
                        "item_level", "hit", "damage_stat", "defense_stat", "hp_stat",
                        "mp_stat", "spirit_stat", "speed_stat", "spell_damage_stat",
                        "gem_level", "rune_socket_count",
                    )) else ""
                )
                for entry in equipment
            ]
            pets = item.get("pets") or item.get("pet_summary") or []
            pet_values = [
                f"{entry.get('pet_name') or '未记录名称'}"
                + (
                    "（" + "、".join(
                        f"{key}={entry[key]}" for key in (
                            "pet_level", "growth", "attack_qualification",
                            "defense_qualification", "health_qualification",
                            "mana_qualification", "speed_qualification", "skill_count",
                        ) if entry.get(key) not in (None, "")
                    ) + "）"
                    if any(entry.get(key) not in (None, "") for key in (
                        "pet_level", "growth", "attack_qualification", "defense_qualification",
                        "health_qualification", "mana_qualification", "speed_qualification",
                        "skill_count",
                    )) else ""
                )
                + (f"｜技能={entry.get('skill_names') or entry.get('skills_summary')}" if entry.get('skill_names') or entry.get('skills_summary') else "")
                for entry in pets
            ]
            pet_equipment = item.get("pet_equipment") or []
            cultivation = item.get("cultivation") or {}
            cultivation_values = [
                f"{key}={value}" for key, value in cultivation.items()
                if value not in (None, "", [], {}) and key != "snapshot_id"
            ]
            known.append(
                f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}："
                f"snapshot_id:{item.get('snapshot_id')}\n"
                + "人物：" + ("、".join(person_values) if person_values else "人物数字未记录")
                + "\n技能：" + (
                    "、".join(f"{key}={value}" for key, value in dict(skill_levels or {}).items())
                    if isinstance(skill_levels, Mapping) and skill_levels else "未记录"
                )
                + "\n装备：" + ("；".join(equipment_values) if equipment_values else "未记录")
                + "\n宝宝：" + ("；".join(pet_values) if pet_values else "未记录")
                + f"\n宠物装备：已读取{len(pet_equipment)}件"
                + "\n修炼：" + ("、".join(cultivation_values) if cultivation_values else "未记录")
            )
        guide_ids = [
            f"document_id:{item['document_id']}" for item in context.get("guides") or [] if item.get("document_id")
        ]
        if guide_ids:
            known.append("同等级攻略：" + "、".join(guide_ids))
        missing = "；".join(gaps) or "无"
        return (
            "【结论】\n当前资料不足，无法确定。现有资料仍可确认以下账号事实。\n\n"
            "【依据】\n【已知事实】\n" + ("\n".join(known) if known else "尚无可核对账号事实。") + "\n\n"
            "【已有信息】\n" + ("\n".join(known) if known else "尚无。") + "\n\n"
            "【缺失信息】\n" + missing + "\n\n"
            "【分析】\n仅依据上述快照和同等级攻略，不按等级、门派或装备名称猜数字。\n\n"
            "【分析推测】\n缺失部分不作推测；历史AI方案不作为当前事实。\n\n"
            "【风险】\n缺少关键数据或同等级攻略时，装备差值、价格区间和培养路线都可能失真。\n\n"
            "【建议】\n【建议方案】\n先补齐缺失资料，再进行同等级攻略约束下的比较分析。\n\n"
            "【建议补充】\n" + missing + "\n\n"
            "【计算依据】\n当前没有足够的已审核公式或完整输入，未执行计算。\n\n"
            "【计算结果】\n未计算；禁止使用未经审核公式或猜测数字。"
        )

    @staticmethod
    def _account_fact_answer(context: Mapping[str, Any]) -> str:
        known_lines: list[str] = []
        missing_lines: list[str] = []
        for item in context.get("accounts") or []:
            character = item.get("character") or {}
            identity = (
                f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}｜"
                f"{item.get('sect') or '门派未记录'}｜snapshot_id:{item.get('snapshot_id')}"
            )
            character_values = [
                f"{label}{character.get(key)}"
                for key, label in (
                    ("level", "等级"), ("hp", "气血"), ("mp", "魔法"),
                    ("damage", "伤害"), ("spell_damage", "法伤"),
                    ("defense", "防御"), ("spell_defense", "法防"), ("speed", "速度"),
                )
                if character.get(key) not in (None, "")
            ]
            equipment = item.get("equipment") or item.get("equipment_summary") or []
            equipment_values = []
            for equipment_item in equipment:
                numbers = [
                    f"{label}{equipment_item.get(key)}"
                    for key, label in (
                        ("item_level", "等级"), ("damage_stat", "伤害"),
                        ("spirit_stat", "灵力"), ("defense_stat", "防御"),
                        ("speed_stat", "速度"), ("gem_level", "宝石"),
                        ("rune_socket_count", "孔数"),
                    )
                    if equipment_item.get(key) not in (None, "")
                ]
                equipment_values.append(
                    f"{equipment_item.get('slot') or '未记录部位'}={equipment_item.get('item_name') or '未记录名称'}"
                    + ("（" + "、".join(numbers) + "）" if numbers else "")
                )
            pets = item.get("pets") or item.get("pet_summary") or []
            pet_values = []
            for pet in pets:
                numbers = [
                    f"{label}{pet.get(key)}"
                    for key, label in (
                        ("pet_level", "等级"), ("growth", "成长"),
                        ("attack_qualification", "攻资"), ("defense_qualification", "防资"),
                        ("speed_qualification", "速资"), ("skill_count", "技能数"),
                    )
                    if pet.get(key) not in (None, "")
                ]
                pet_values.append(
                    f"{pet.get('pet_name') or '未记录名称'}" + ("（" + "、".join(numbers) + "）" if numbers else "")
                )
            cultivation = item.get("cultivation") or {}
            cultivation_values = [
                f"{key}={value}" for key, value in cultivation.items()
                if value not in (None, "", [], {}) and key != "snapshot_id"
            ]
            known_lines.append(
                identity + "\n人物：" + ("、".join(character_values) or "没有已记录数字")
                + "\n装备：" + ("；".join(equipment_values) or "未记录")
                + "\n宝宝：" + ("；".join(pet_values) or "未记录")
                + "\n修炼：" + ("、".join(cultivation_values) or "未记录")
            )
            missing = [
                label for key, label in (
                    ("hp", "气血"), ("damage", "伤害"), ("defense", "防御"), ("speed", "速度")
                ) if character.get(key) in (None, "")
            ]
            if not equipment:
                missing.append("装备数字")
            if not pets:
                missing.append("宝宝数字")
            if not cultivation_values:
                missing.append("修炼")
            missing_lines.append(f"{item.get('slot_no')}号：" + ("、".join(missing) or "核心字段无明显缺失"))
        known_text = "\n\n".join(known_lines) or "尚无当前确认账号事实。"
        missing_text = "\n".join(missing_lines) or "当前没有可检查账号。"
        return (
            "【结论】\n已直接读取当前确认账号事实；以下数字来自结构化数据库，没有加载普通知识库。\n\n"
            "【依据】\n【已知事实】\n" + known_text + "\n\n"
            "【已有信息】\n" + known_text + "\n\n"
            "【缺失信息】\n" + missing_text + "\n\n"
            "【分析】\n本次是账号事实查询，只展示已确认字段，不进行门派、等级或装备名称推断。\n\n"
            "【分析推测】\n无；未把历史AI方案或攻略文字当作当前事实。\n\n"
            "【风险】\n“未记录”只表示当前结构化字段缺失，不表示账号实际没有该属性或物品。\n\n"
            "【建议】\n【建议方案】\n如需补齐，可导入对应人物、装备、宝宝或修炼资料；确认后更新当前状态。\n\n"
            "【建议补充】\n" + missing_text + "\n\n"
            "【计算依据】\n本次仅查询事实，没有执行公式计算。\n\n"
            "【计算结果】\n未计算。"
        )

    @staticmethod
    def _knowledge_query_answer(
        question: str, results: Sequence[Mapping[str, Any]]
    ) -> tuple[str, bool]:
        if not results:
            return (
                "【结论】\n当前本地已确认知识中没有找到与该实体直接匹配的资料。\n\n"
                "【依据】\n【已知事实】\n检索结果为0；没有用无关攻略补位，也没有读取账号快照。\n\n"
                "【分析】\n本次属于资料查询；知识实体未命中时停止，不把模型常识当作本地事实。\n\n"
                "【分析推测】\n无。\n\n"
                "【风险】\n本地知识可能尚未收录该资料，或实体名称与资料中的正式名称不同。\n\n"
                "【建议】\n【建议方案】\n可补充正式名称后重试，或通过现有知识缺口搜索流程查找官方资料。\n\n"
                "【计算依据】\n本次未执行公式计算。\n\n"
                "【计算结果】\n未计算。",
                True,
            )
        top = dict(results[0])
        excerpt = str(top.get("entity_excerpt") or top.get("snippet") or "").strip()
        source_lines = [
            f"来源：{item.get('document_title') or item.get('file_name')}｜"
            f"{item.get('source_position') or '原文位置未记录'}"
            for item in results[:3]
            if item.get("document_id")
        ]
        entity = str(top.get("matched_entity") or question).strip()
        return (
            f"【结论】\n{excerpt or f'已找到“{entity}”的本地资料，但原文片段为空。'}\n\n"
            "【依据】\n【已知事实】\n" + "\n".join(source_lines) + "\n\n"
            f"【分析】\n本次按实体“{entity}”检索标题、标签、正文和分类；"
            "只使用已确认知识，不读取人物、装备、宝宝、修炼或投资快照。\n\n"
            "【分析推测】\n无；上面的技能或规则说明直接来自所列原文。\n\n"
            "【风险】\n游戏规则可能随版本调整；当前结果代表本地资料记录的版本，需结合来源时间核对。\n\n"
            "【建议】\n【建议方案】\n如需判断该知识与你账号是否适配，请另行提出账号分析问题，届时再读取当前账号事实。\n\n"
            "【计算依据】\n本次为资料查询，没有执行公式计算。\n\n"
            "【计算结果】\n未计算。",
            False,
        )

    @staticmethod
    def _account_diagnostic_answer(report: Mapping[str, Any]) -> str:
        labels = {
            "level": "等级", "sect": "门派", "hp": "气血", "mp": "魔法",
            "damage": "伤害", "spell_damage": "法伤", "defense": "防御",
            "spell_defense": "法防", "speed": "速度", "strength": "力量",
            "magic": "魔力", "constitution": "体质", "endurance": "耐力",
            "agility": "敏捷", "skill_levels_json": "人物技能等级",
            "equipment_records": "装备清单", "pet_records": "宝宝清单",
            "pet_equipment_records": "宠物装备清单", "item_level": "等级",
            "hit": "命中", "damage_stat": "伤害", "defense_stat": "防御",
            "hp_stat": "气血", "mp_stat": "魔法", "spirit_stat": "灵力",
            "speed_stat": "速度", "spell_damage_stat": "法伤", "gem_level": "宝石等级",
            "rune_socket_count": "开孔数", "pet_level": "等级", "growth": "成长",
            "attack_qualification": "攻击资质", "defense_qualification": "防御资质",
            "health_qualification": "体力资质", "mana_qualification": "法力资质",
            "speed_qualification": "速度资质", "skill_count": "技能数量",
            "skills": "技能名称", "attack_cultivation": "攻修",
            "spell_cultivation": "法修", "defense_cultivation": "防修",
            "resistance_cultivation": "抗法修", "pet_attack_cultivation": "宝宝攻修",
            "pet_spell_cultivation": "宝宝法修", "pet_defense_cultivation": "宝宝防修",
            "pet_resistance_cultivation": "宝宝抗法修",
        }

        def translated(values: Sequence[Any]) -> str:
            return "、".join(labels.get(str(value), str(value)) for value in values) or "无"

        sections: list[str] = []
        confirmed_snapshot_count = 0
        for item in report.get("accounts") or []:
            snapshot_id = item.get("snapshot_id")
            if snapshot_id:
                confirmed_snapshot_count += 1
            person = item.get("person") or {}
            skills = item.get("skills") or {}
            equipment = item.get("equipment") or {}
            pets = item.get("pets") or {}
            pet_equipment = item.get("pet_equipment") or {}
            cultivation = item.get("cultivation") or {}
            equipment_missing = [
                f"{detail.get('slot')}·{detail.get('item_name')}缺{translated(detail.get('missing_fields') or [])}"
                for detail in equipment.get("details") or [] if detail.get("missing_fields")
            ]
            pet_missing = [
                f"{detail.get('pet_name')}缺{translated(detail.get('missing_fields') or [])}"
                for detail in pets.get("details") or [] if detail.get("missing_fields")
            ]
            pet_equipment_missing = [
                f"{detail.get('equipment_type')}·{detail.get('item_name')}缺{translated(detail.get('missing_fields') or [])}"
                for detail in pet_equipment.get("details") or [] if detail.get("missing_fields")
            ]
            missing_parts = [
                "人物：" + translated(person.get("missing_fields") or []),
                "技能：" + translated(skills.get("missing_fields") or []),
                "装备：" + (
                    "；".join(equipment_missing)
                    or translated(equipment.get("missing_fields") or [])
                    or "无明显缺失"
                ),
                "宝宝：" + (
                    "；".join(pet_missing) or translated(pets.get("missing_fields") or []) or "无明显缺失"
                ),
                "宠物装备：" + (
                    "；".join(pet_equipment_missing)
                    or translated(pet_equipment.get("missing_fields") or [])
                    or "无明显缺失"
                ),
                "修炼：" + translated(cultivation.get("missing_fields") or []),
            ]
            sections.append(
                f"{item.get('slot_no')}号 {item.get('character_name') or '未命名'}｜"
                f"{item.get('read_status')}｜"
                f"AI可读取{item.get('ai_readable_percent', 0)}%\n"
                f"已有：人物[{translated(person.get('known_fields') or [])}]；"
                f"技能[{translated(skills.get('known_fields') or [])}]；"
                f"装备{equipment.get('count', 0)}件；宝宝{pets.get('count', 0)}只；"
                f"宠物装备{pet_equipment.get('count', 0)}件；"
                f"修炼[{translated(cultivation.get('known_fields') or [])}]\n"
                "缺失：" + "；".join(missing_parts)
            )
        detail = "\n\n".join(sections) or "当前组合没有可诊断账号。"
        return (
            f"【结论】\n已完成{int(report.get('account_count') or 0)}个账号的结构化资料诊断；"
            f"平均AI可读取比例为{report.get('average_readable_percent', 0)}%。\n\n"
            "【依据】\n【已知事实】\n"
            + (f"已读取{confirmed_snapshot_count}个账号的最新确认快照。" if confirmed_snapshot_count else "没有当前确认快照")
            + "\n\n"
            "【已有信息】\n" + detail + "\n\n"
            "【缺失信息】\n以上每个账号的“缺失”清单即当前结构化字段缺口。\n\n"
            "【分析】\n本报告由AccountDataDiagnosticService逐字段生成，没有调用大模型，"
            "也没有把攻略或历史AI方案当作账号事实。\n\n"
            "【分析推测】\n无；资料完整度只表示字段是否已记录，不代表账号强弱或资产价值。\n\n"
            "【风险】\n字段显示缺失不等于游戏内不存在；只表示当前最新确认快照没有该字段。\n\n"
            "【建议】\n【建议方案】\n优先补充会影响后续判断的数字字段；辅助账号只需按摆摊、库存、价格和变现用途补充。\n\n"
            "【计算依据】\n仅计算已记录字段占诊断字段的比例，没有执行游戏公式。\n\n"
            "【计算结果】\n" + f"平均AI可读取比例：{report.get('average_readable_percent', 0)}%。"
        )

    @staticmethod
    def _account_missing_summary_answer(report: Mapping[str, Any]) -> str:
        """Answer the user's simple 'which accounts are not filled' question.

        This intentionally does not expand equipment, pet and cultivation
        diagnostics.  Those details remain available through the existing
        detailed diagnostic question.
        """

        labels = {
            "level": "等级", "hp": "气血", "mp": "魔法", "damage": "伤害",
            "spell_damage": "法伤", "defense": "防御", "spell_defense": "法防",
            "speed": "速度", "strength": "力量", "magic": "魔力",
            "constitution": "体质", "endurance": "耐力", "agility": "敏捷",
            "sect": "门派",
        }
        incomplete: list[tuple[dict[str, Any], list[str]]] = []
        complete: list[dict[str, Any]] = []
        for raw in report.get("accounts") or []:
            item = dict(raw)
            missing = [
                labels.get(str(field), str(field))
                for field in (item.get("person") or {}).get("missing_fields") or []
            ]
            if missing:
                incomplete.append((item, missing))
            else:
                complete.append(item)

        if not incomplete:
            return "【直接结论】\n当前所有账号的人物属性字段都已补齐。"

        lines = [
            "【直接结论】",
            f"还有{len(incomplete)}个账号没有补齐人物属性：",
        ]
        for item, missing in incomplete:
            lines.append(
                f"- {item.get('slot_no')}号{item.get('character_name') or ''}："
                + "、".join(missing)
            )
        if complete:
            lines.extend(
                [
                    "",
                    "已补齐人物属性："
                    + "、".join(
                        f"{item.get('slot_no')}号{item.get('character_name') or ''}"
                        for item in complete
                    )
                    + "。",
                ]
            )
        lines.extend(
            [
                "",
                "这里只检查人物面板；如需装备、宝宝、修炼的逐项缺口，再问“详细检查账号资料”。",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _concise_team_shortfall_answer(
        dashboard: Mapping[str, Any],
        diagnostic_report: Mapping[str, Any],
    ) -> str:
        """Render a short, account-bound team shortfall answer without an LLM."""

        account_rows = [
            dict(row) for row in dashboard.get("account_growth_advice") or []
            if not bool(row.get("auxiliary"))
        ]
        shortfalls: list[dict[str, Any]] = []
        role_unconfirmed: list[dict[str, Any]] = []
        for row in account_rows:
            primary_field = str(row.get("primary_cultivation_field") or "")
            if not primary_field:
                role_unconfirmed.append(row)
                continue
            cultivation = next(
                (
                    dict(item) for item in row.get("cultivation") or []
                    if str(item.get("field") or "") == primary_field
                ),
                {},
            )
            current = cultivation.get("current")
            target = cultivation.get("target")
            if current is None or target is None or int(target) <= int(current):
                continue
            shortfalls.append(
                {
                    "slot_no": int(row.get("slot_no") or 0),
                    "account_name": row.get("character_name") or "",
                    "label": cultivation.get("label") or "主修",
                    "current": int(current),
                    "target": int(target),
                    "gap": int(target) - int(current),
                }
            )
        shortfalls.sort(key=lambda row: (-int(row["gap"]), int(row["slot_no"])))

        missing_panel: list[dict[str, Any]] = []
        complete_panel: list[dict[str, Any]] = []
        for raw in diagnostic_report.get("accounts") or []:
            item = dict(raw)
            if int(item.get("slot_no") or 0) == 5:
                continue
            if (item.get("person") or {}).get("missing_fields"):
                missing_panel.append(item)
            else:
                complete_panel.append(item)

        lines = ["【直接结论】"]
        if shortfalls:
            lines.append("当前能确认的主修短板（按差值排序）：")
            for index, row in enumerate(shortfalls[:3], 1):
                lines.append(
                    f"{index}. {row['slot_no']}号{row['account_name']}："
                    f"{row['label']}{row['current']}→{row['target']}，差{row['gap']}级。"
                )
        else:
            lines.append("当前确认数据中，没有能按角色定位直接排序的主修差值。")

        if role_unconfirmed:
            labels = "、".join(
                f"{row.get('slot_no')}号{row.get('character_name') or ''}"
                for row in role_unconfirmed
            )
            lines.extend(
                [
                    "",
                    "【没有强行排名的账号】",
                    labels
                    + "属于固伤、治疗、辅助或输出定位未确认；不能把法修数字直接当成第一短板。",
                ]
            )
        if missing_panel:
            labels = "、".join(
                f"{row.get('slot_no')}号{row.get('character_name') or ''}"
                for row in missing_panel
            )
            lines.extend(
                [
                    "",
                    "【影响完整比较的资料缺口】",
                    labels + "的人物面板尚未补齐，所以当前只能确认修炼层短板，不能冒充完整战力排名。",
                ]
            )
        lines.extend(["", "5号辅助/摆摊账号已排除，不参与战斗短板排序。"])
        return "\n".join(lines)

    def _finish_local_answer(
        self,
        *,
        group_id: int,
        conversation_id: str,
        question: str,
        question_type: str,
        query_route: Mapping[str, Any],
        response: str,
        context: Mapping[str, Any],
        attachments: Sequence[Mapping[str, Any]],
        started_at: float,
        blocked: bool,
        progress: Callable[[str], None],
    ) -> dict[str, Any]:
        context = dict(context)
        analysis_debug = self._analysis_debug(context)
        context["analysis_debug"] = analysis_debug
        evidence = sorted(self._allowed_evidence_ids(context))
        self.memory_manager.append_message(
            conversation_id, "user", question, question_type=question_type,
            attachments=[dict(item) for item in attachments],
        )
        self.memory_manager.append_message(
            conversation_id, "assistant", response, question_type=question_type,
            evidence=evidence,
        )
        self.analysis_repository.record_query_route(
            group_id=group_id,
            question=question,
            route=dict(query_route),
            conversation_id=conversation_id,
            used_sources=list(query_route.get("required_sources") or []),
            model_called=False,
        )
        elapsed_ms = int((time.monotonic() - started_at) * 1000)
        stats = context.get("memory_stats") or {}
        self.memory_manager.record_metric(
            {
                "conversation_id": conversation_id, "group_id": group_id,
                "question_type": question_type, "cache_hit": 0,
                "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                "working_memory_hit": 0,
                "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                "database_query_count": int(stats.get("database_query_count") or 1),
                "raw_context_chars": len(json.dumps(context, ensure_ascii=False, default=str)),
                "prompt_chars": 0, "completion_chars": len(response), "elapsed_ms": elapsed_ms,
            }
        )
        progress("资料读取完成；本次未调用大模型。")
        return {
            "question_type": question_type, "response": response, "blocked": bool(blocked),
            "context": context, "conversation_id": conversation_id, "cache_hit": False,
            "usage": {"api_calls": 0}, "elapsed_ms": elapsed_ms,
            "analysis_debug": analysis_debug,
        }

    @staticmethod
    def _allowed_evidence_ids(context: Mapping[str, Any]) -> set[str]:
        allowed = {f"snapshot_id:{value}" for value in context.get("all_snapshot_ids", [])}
        allowed.update(
            f"document_id:{item['document_id']}"
            for item in context.get("guides", [])
            if item.get("document_id")
        )
        allowed.update(
            f"price_record_id:{item['price_record_id']}"
            for item in context.get("price_records", [])
            if item.get("price_record_id")
        )
        allowed.update(
            f"market_observation_id:{item['market_observation_id']}"
            for item in context.get("market_observations", [])
            if item.get("market_observation_id")
        )
        allowed.update(
            f"investment_id:{item['investment_id']}"
            for item in context.get("investments", [])
            if item.get("investment_id")
        )
        allowed.update(
            str(item.get("rule_id"))
            for item in (context.get("game_rule_database") or {}).get("relevant_rules", [])
            if item.get("rule_id")
        )
        allowed.update(
            str(evidence.get("rule_id"))
            for check in context.get("equipment_compatibility", [])
            for evidence in (check.get("result") or {}).get("evidence", [])
            if evidence.get("rule_id")
        )
        allowed.update(
            f"knowledge_candidate_id:{item['knowledge_candidate_id']}"
            for item in context.get("approved_public_knowledge", [])
            if item.get("knowledge_candidate_id")
        )
        allowed.update(
            f"formula_id:{item['formula_id']}"
            for item in (context.get("formula_database") or {}).get("confirmed_formulas", [])
            if item.get("formula_id")
        )
        allowed.update(
            f"document_id:{item['source_document_id']}"
            for item in (
                ((context.get("advisor_decision_seed") or {}).get("activity_recommendation") or {}).get("results")
                or []
            )
            if item.get("source_document_id")
        )
        model_library = (
            (context.get("ai_advisor_context") or {}).get("model_design_library") or {}
        )
        allowed.update(
            f"document_id:{value}"
            for value in model_library.get("document_ids") or []
            if value
        )
        allowed.update(
            f"document_id:{item['document_id']}"
            for item in model_library.get("rules") or []
            if item.get("document_id")
        )
        return allowed

    @staticmethod
    def _evidence_registry(context: Mapping[str, Any]) -> dict[str, Any]:
        registry: dict[str, Any] = {}
        for item in [
            *(context.get("accounts") or []),
            *(context.get("auxiliary_accounts") or []),
        ]:
            snapshot = item.get("latest_snapshot")
            if snapshot and snapshot.get("snapshot_id"):
                registry[f"snapshot_id:{snapshot['snapshot_id']}"] = snapshot
            elif item.get("snapshot_id"):
                # TEAM_ANALYSIS uses the stable structured API and does not
                # wrap the current row in ``latest_snapshot``.  Register the
                # complete row so character/equipment/pet numbers can be
                # validated against their snapshot instead of being falsely
                # treated as invented.
                registry[f"snapshot_id:{item['snapshot_id']}"] = dict(item)
        for history in context.get("snapshot_history", []):
            for snapshot in history.get("versions", []):
                if snapshot.get("snapshot_id"):
                    registry.setdefault(f"snapshot_id:{snapshot['snapshot_id']}", snapshot)
        for item in context.get("guides", []):
            if item.get("document_id"):
                registry[f"document_id:{item['document_id']}"] = item
        model_library = (
            (context.get("ai_advisor_context") or {}).get("model_design_library") or {}
        )
        for item in model_library.get("rules") or []:
            if item.get("document_id"):
                registry[f"document_id:{item['document_id']}"] = item
        for document_id in model_library.get("document_ids") or []:
            registry.setdefault(
                f"document_id:{document_id}",
                {"document_id": document_id, "library_type": "AI_MODEL_DESIGN_LIBRARY"},
            )
        for item in context.get("price_records", []):
            if item.get("price_record_id"):
                registry[f"price_record_id:{item['price_record_id']}"] = item
        for item in context.get("market_observations", []):
            if item.get("market_observation_id"):
                registry[f"market_observation_id:{item['market_observation_id']}"] = item
        for item in context.get("investments", []):
            if item.get("investment_id"):
                registry[f"investment_id:{item['investment_id']}"] = item
        for item in (context.get("game_rule_database") or {}).get("relevant_rules", []):
            if item.get("rule_id"):
                registry[str(item["rule_id"])] = item
        for check in context.get("equipment_compatibility", []):
            for evidence in (check.get("result") or {}).get("evidence", []):
                if evidence.get("rule_id"):
                    registry[str(evidence["rule_id"])] = {
                        **dict(evidence),
                        "compatibility_result": check.get("result"),
                        "account_id": check.get("account_id"),
                        "snapshot_id": check.get("snapshot_id"),
                    }
        for item in context.get("approved_public_knowledge", []):
            if item.get("knowledge_candidate_id"):
                registry[f"knowledge_candidate_id:{item['knowledge_candidate_id']}"] = item
        for item in (context.get("formula_database") or {}).get("confirmed_formulas", []):
            if item.get("formula_id"):
                formula_evidence = dict(item)
                formula_evidence["calculation_previews"] = [
                    preview
                    for preview in (context.get("formula_database") or {}).get("calculation_previews", [])
                    if int(preview.get("formula_id") or 0) == int(item["formula_id"])
                ]
                registry[f"formula_id:{item['formula_id']}"] = formula_evidence
        for item in (
            ((context.get("advisor_decision_seed") or {}).get("activity_recommendation") or {}).get("results")
            or []
        ):
            if item.get("source_document_id"):
                registry[f"document_id:{item['source_document_id']}"] = item
        return registry

    @staticmethod
    def _analysis_debug(context: Mapping[str, Any]) -> dict[str, Any]:
        account_rows: list[dict[str, Any]] = []
        all_sources: set[str] = set()
        total_fields = 0
        for item in context.get("accounts") or []:
            if item.get("person") is not None and isinstance(item.get("equipment"), Mapping):
                section_counts = {
                    "人物": len((item.get("person") or {}).get("known_fields") or []),
                    "技能": len((item.get("skills") or {}).get("known_fields") or []),
                    "装备": sum(
                        len(detail.get("known_fields") or [])
                        for detail in (item.get("equipment") or {}).get("details") or []
                    ),
                    "宝宝": sum(
                        len(detail.get("known_fields") or [])
                        for detail in (item.get("pets") or {}).get("details") or []
                    ),
                    "宠装": sum(
                        len(detail.get("known_fields") or [])
                        for detail in (item.get("pet_equipment") or {}).get("details") or []
                    ),
                    "修炼": len((item.get("cultivation") or {}).get("known_fields") or []),
                    "资源": 0,
                }
            else:
                section_counts = {
                    "人物": StructuredAccountAPI._confirmed_field_count(item.get("character") or {}),
                    "装备": StructuredAccountAPI._confirmed_field_count(
                        item.get("equipment") or item.get("equipment_summary") or []
                    ),
                    "宝宝": StructuredAccountAPI._confirmed_field_count(
                        item.get("pets") or item.get("pet_summary") or []
                    ),
                    "宠装": StructuredAccountAPI._confirmed_field_count(item.get("pet_equipment") or []),
                    "修炼": StructuredAccountAPI._confirmed_field_count(item.get("cultivation") or {}),
                    "资源": StructuredAccountAPI._confirmed_field_count(item.get("resources") or {}),
                }
            field_count = sum(section_counts.values())
            total_fields += field_count
            sources = []
            for source in item.get("source_links") or []:
                path = str(source.get("source_file_path") or source.get("source_file_name") or "").strip()
                if path:
                    sources.append(path)
                    all_sources.add(path)
            account_rows.append(
                {
                    "account_id": item.get("account_id"),
                    "slot_no": item.get("slot_no"),
                    "character_name": item.get("character_name"),
                    "snapshot_id": item.get("snapshot_id"),
                    "field_count": field_count,
                    "section_field_counts": section_counts,
                    "asset_count": (
                        int((item.get("equipment") or {}).get("count") or 0)
                        + int((item.get("pets") or {}).get("count") or 0)
                        + int((item.get("pet_equipment") or {}).get("count") or 0)
                        if item.get("person") is not None and isinstance(item.get("equipment"), Mapping)
                        else len(item.get("equipment") or item.get("equipment_summary") or [])
                        + len(item.get("pets") or item.get("pet_summary") or [])
                        + len(item.get("pet_equipment") or [])
                    ),
                    "updated_at": item.get("snapshot_updated_at"),
                    "sources": sources,
                }
            )
        return {
            "route": str((context.get("query_route") or {}).get("primary_type") or ""),
            "analysis_modes": list(
                (context.get("query_route") or {}).get("analysis_modes") or []
            ),
            "structured_api_used": bool((context.get("structured_account_api") or {}).get("used")),
            "api_chain": list((context.get("structured_account_api") or {}).get("api_chain") or []),
            "accounts_read": account_rows,
            "account_count": len(account_rows),
            "snapshot_ids": [row["snapshot_id"] for row in account_rows if row.get("snapshot_id")],
            "total_field_count": total_fields,
            "source_count": len(all_sources),
            "sources": sorted(all_sources),
            "guide_count": len(context.get("guides") or []),
            "document_ids": [
                item.get("document_id") for item in context.get("guides") or [] if item.get("document_id")
            ],
            "price_sample_count": len(context.get("price_records") or [])
            + len(context.get("market_observations") or []),
            "investment_count": len(context.get("investments") or []),
            "planner_called": bool(context.get("complex_investment_planner")),
            "planner_required": bool(
                (context.get("query_route") or {}).get("planner_required")
            ),
            "document_adaptation_ids": list(
                (context.get("document_adaptation") or {}).get("matched_document_ids") or []
            ),
            "asset_reference_count": int(
                (context.get("asset_reference") or {}).get("count") or 0
            ),
            "asset_price_reference_count": int(
                (context.get("asset_reference") or {}).get("price_reference_count") or 0
            ),
            "analysis_context_summary": dict(
                context.get("analysis_context_stats") or {}
            ),
            "decision_profile_version": str(
                (context.get("china_user_decision_profile") or {}).get("version") or ""
            ),
        }

    @staticmethod
    def _sanitize_unsupported_numbers(
        response: str, context: Mapping[str, Any]
    ) -> tuple[str, list[str]]:
        """Remove only unsupported numeric tokens; never reject the whole answer."""
        text = str(response or "")
        registry_text = json.dumps(
            AdvisorChatService._evidence_registry(context), ensure_ascii=False, default=str
        ) + "\n" + str(context.get("question") or "")
        evidence_pattern = re.compile(
            r"(?:snapshot_id|document_id|price_record_id|market_observation_id|investment_id|"
            r"knowledge_candidate_id|formula_id|weapon_rule_id|weapon_type_rule_id|equipment_rule_id|equipment_knowledge_id):"
            r"[A-Za-z0-9_-]+"
        )
        protected: list[str] = []

        def protect(match: re.Match[str]) -> str:
            protected.append(match.group(0))
            return f"__EVIDENCE_{len(protected) - 1}__"

        body = evidence_pattern.sub(protect, text)
        removed: list[str] = []

        def replace_number(match: re.Match[str]) -> str:
            token = match.group(0)
            if re.search(rf"(?<!\d){re.escape(token)}(?!\d)", registry_text):
                return token
            removed.append(token)
            return "未确认（无本地数字来源）"

        body = re.sub(r"(?<![A-Za-z_\d])\d+(?:\.\d+)?(?![A-Za-z_\d])", replace_number, body)
        for index, evidence_id in enumerate(protected):
            body = body.replace(f"__EVIDENCE_{index}__", evidence_id)
        return body, list(dict.fromkeys(removed))

    @staticmethod
    def _validate_response(response: str, context: Mapping[str, Any]) -> list[str]:
        errors, _self_check = validate_text_response(
            response,
            question_type=str(context.get("question_type") or "账号分析"),
            question=str(context.get("question") or ""),
        )
        if bool(context.get("advisor_decision_output_required")):
            for heading in ADVISOR_DECISION_HEADINGS:
                if heading not in response:
                    errors.append(f"顾问决策输出缺少：{heading}")
            priority_section = response.split("【当前优先事项】", 1)[-1].split(
                "【暂不建议】", 1
            )[0]
            item_count = priority_section.count("资料补充") + priority_section.count("提升建议")
            if item_count < 3 or priority_section.count("原因：") < 3:
                errors.append("顾问决策输出没有列满三项“资料补充/提升建议”")
            if priority_section.count("建议可靠程度：") < 3:
                errors.append("顾问决策输出没有逐项标明建议可靠程度")
        allowed = AdvisorChatService._allowed_evidence_ids(context)
        cited = set(
            re.findall(
                r"(?:snapshot_id|document_id|price_record_id|market_observation_id|investment_id|knowledge_candidate_id|formula_id|weapon_rule_id|weapon_type_rule_id|equipment_rule_id|equipment_knowledge_id):[A-Za-z0-9_-]+",
                response,
            )
        )
        invalid = cited - allowed
        if invalid:
            errors.append("引用了上下文中不存在的依据：" + "、".join(sorted(invalid)))
        visible_guide_sources = [
            item for item in context.get("guides", [])
            if str(item.get("document_title") or item.get("file_name") or item.get("title") or "").strip()
            and str(item.get("document_title") or item.get("file_name") or item.get("title") or "").strip() in response
        ]
        if not cited and not visible_guide_sources:
            errors.append("没有提供可追溯的本地依据编号")
        if (cited and not invalid) or visible_guide_sources:
            registry = AdvisorChatService._evidence_registry(context)
            referenced_text = "\n".join(
                json.dumps(registry[item], ensure_ascii=False, default=str)
                for item in cited
                if item in registry
            )
            referenced_text += "\n" + "\n".join(
                json.dumps(item, ensure_ascii=False, default=str)
                for item in visible_guide_sources
            )
            referenced_text += "\n" + str(context.get("question") or "")
            response_without_ids = re.sub(
                r"(?:snapshot_id|document_id|price_record_id|market_observation_id|investment_id|knowledge_candidate_id|formula_id|weapon_rule_id|weapon_type_rule_id|equipment_rule_id|equipment_knowledge_id):[A-Za-z0-9_-]+",
                "",
                response,
            )
            numeric_tokens = re.findall(r"(?<![A-Za-z_])\d+(?:\.\d+)?", response_without_ids)
            for token in numeric_tokens:
                if not re.search(rf"(?<!\d){re.escape(token)}(?!\d)", referenced_text):
                    errors.append(f"回答中的数字“{token}”无法在所引来源或用户问题中核对")
        if context.get("guides") and not any(
            item.startswith("document_id:") for item in cited
        ) and not visible_guide_sources:
            errors.append("没有引用已检索到的攻略来源")
        question_type = context.get("question_type")
        if question_type == "价格分析":
            if not any(
                item.startswith(("price_record_id:", "market_observation_id:"))
                for item in cited
            ):
                errors.append("价格判断没有引用价格样本")
            if not any(item.startswith("snapshot_id:") for item in cited):
                errors.append("购买适配判断没有引用当前账号快照")
        elif question_type in {
            "账号分析", "装备分析", "宝宝分析", "培养路线", "任务规划", "投资判断"
        }:
            if not any(item.startswith("snapshot_id:") for item in cited):
                errors.append("账号判断没有引用当前账号快照")
        formula_action_required = bool(
            (context.get("advisor_decision_seed") or {}).get("formula_action_required")
        )
        legacy_formula_required = (
            not bool(context.get("advisor_decision_output_required"))
            and bool((context.get("formula_database") or {}).get("confirmed_formulas"))
            and question_type in {"装备分析", "宝宝分析", "培养路线"}
        )
        if formula_action_required or legacy_formula_required:
            if not any(item.startswith("formula_id:") for item in cited):
                errors.append("C级计算建议没有引用已审核公式")
        team_question = str(context.get("question") or "")
        require_full_team_sections = any(
            token in team_question
            for token in ("逐个", "每个账号", "分别分析", "1、2、3、4、6", "1号、2号")
        ) or "MULTI_ACCOUNT_PRIORITY" in AdvisorChatService._route_modes(
            context.get("query_route") or {}
        )
        if (
            str((context.get("query_route") or {}).get("primary_type") or "") == "TEAM_ANALYSIS"
            and require_full_team_sections
        ):
            if "五开整体" not in response:
                errors.append("五开整体分析缺少团队总览")
            combat_slots = {
                int(item.get("slot_no") or 0)
                for item in context.get("accounts") or []
                if int(item.get("slot_no") or 0) in {1, 2, 3, 4, 6}
            }
            missing_slots = [slot for slot in sorted(combat_slots) if f"{slot}号" not in response]
            if missing_slots:
                errors.append(
                    "没有在同一次回答中逐个分析："
                    + "、".join(f"{slot}号" for slot in missing_slots)
                )
            auxiliary_slots = {
                int(item.get("slot_no") or 0)
                for item in context.get("auxiliary_accounts") or []
            }
            if 5 in auxiliary_slots and "5号" not in response:
                errors.append("缺少5号辅助账号的摆摊、仓库、市场或变现说明")
        return list(dict.fromkeys(errors))

    def _cache_rule_version(self, route_type: str, question: str) -> str:
        output_version = AI_SOLUTION_GENERATOR_VERSION
        if route_type == "TEAM_ANALYSIS":
            return (
                f"{CHAT_RULE_VERSION}:{ANALYSIS_CONTEXT_SUMMARY_VERSION}:"
                f"{CHINA_USER_DECISION_PROFILE_VERSION}:{ADVISOR_DECISION_OUTPUT_VERSION}:"
                f"{V52_ROUTE_CONTEXT_VERSION}:{output_version}"
            )
        if self._decision_output_required(route_type, question):
            return (
                f"{CHAT_RULE_VERSION}:{CHINA_USER_DECISION_PROFILE_VERSION}:"
                f"{ADVISOR_DECISION_OUTPUT_VERSION}:{V52_ROUTE_CONTEXT_VERSION}:"
                f"{output_version}"
            )
        return f"{CHAT_RULE_VERSION}:{V52_ROUTE_CONTEXT_VERSION}:{output_version}"

    def ask(
        self,
        group_id: int | None,
        question: str,
        *,
        conversation: Sequence[Mapping[str, str]] = (),
        conversation_id: str | None = None,
        attachments: Sequence[Mapping[str, Any]] = (),
        progress_callback: Callable[[str], None] | None = None,
        stream_callback: Callable[[str], None] | None = None,
        model_preference: str = "AUTO",
        output_mode: str = OUTPUT_MODE_LEGACY,
    ) -> dict[str, Any]:
        """Run the existing advisor chain, then apply the optional V1 output layer.

        ``LEGACY`` remains the programmatic compatibility default for existing
        service callers.  The formal chat UI explicitly passes ``BOSS`` as its
        user default.  No fact, route, model or decision calculation is changed.
        """

        normalized_mode = normalize_output_mode(output_mode)
        result = self._ask_internal(
            group_id,
            question,
            conversation=conversation,
            conversation_id=conversation_id,
            attachments=attachments,
            progress_callback=progress_callback,
            stream_callback=stream_callback,
            model_preference=model_preference,
            cache_variant=normalized_mode,
        )
        context = dict(result.get("context") or {})
        if not context.get("query_route"):
            context["query_route"] = self.query_router.route(question).as_dict()
        if bool(result.get("partial")) or bool(result.get("blocked")):
            context["_solution_partial"] = True
            if not context.get("unconfirmed_data_gaps"):
                context["unconfirmed_data_gaps"] = [
                    "影响当前问题的关键账号事实或可靠依据"
                ]
        if (
            bool(result.get("cache_hit"))
            and str(context.get("solution_generator_version") or "")
            == AI_SOLUTION_GENERATOR_VERSION
            and str(context.get("solution_output_mode") or "") == normalized_mode
        ):
            result.update(
                {
                    "solution_details": str(context.get("solution_details") or ""),
                    "output_mode": normalized_mode,
                    "solution_generator_version": AI_SOLUTION_GENERATOR_VERSION,
                }
            )
            return result
        try:
            case_reference = self.expert_case_library.method_reference(question)
        except Exception:
            case_reference = None
        if case_reference:
            context["expert_case_reference"] = case_reference
            result["context"] = context
        raw_response = str(result.get("response") or "").strip()
        if normalized_mode == OUTPUT_MODE_LEGACY or not AISolutionGenerator.supports(context):
            result["output_mode"] = normalized_mode
            return result

        packet = AISolutionGenerator().generate(
            question=question,
            context=context,
            model_response=raw_response,
            mode=normalized_mode,
        )
        result.update(
            {
                "response": packet.response,
                "raw_response": raw_response,
                "solution_details": packet.details,
                "output_mode": packet.mode,
                "solution_generator_version": AI_SOLUTION_GENERATOR_VERSION,
                "expert_case_reference": case_reference,
            }
        )
        saved_conversation_id = str(result.get("conversation_id") or conversation_id or "")
        if saved_conversation_id and packet.response != raw_response:
            try:
                self.memory_manager.replace_latest_message_content(
                    saved_conversation_id,
                    role="assistant",
                    content=packet.response,
                )
            except Exception:
                # Presentation must never make an otherwise valid analysis fail.
                pass
        source_signature = str(
            (context.get("memory_stats") or {}).get("source_signature") or ""
        )
        if group_id is not None and source_signature:
            try:
                route_type = str(
                    (context.get("query_route") or {}).get("primary_type") or ""
                )
                cache_rule_version = self._cache_rule_version(route_type, question)
                attachment_hashes = [
                    str(item.get("content_hash") or "")
                    for item in attachments
                    if item.get("content_hash")
                ]
                cache_key = self.memory_manager.response_cache_key(
                    int(group_id),
                    f"{result.get('question_type')}:{route_type}:{cache_rule_version}:"
                    f"{model_preference or 'AUTO'}:{normalized_mode}",
                    question,
                    source_signature,
                    attachment_hashes,
                )
                cache_summary = {
                    "solution_generator_version": AI_SOLUTION_GENERATOR_VERSION,
                    "solution_output_mode": normalized_mode,
                    "solution_details": packet.details,
                    "query_route": context.get("query_route") or {},
                    "blocked": bool(result.get("blocked")),
                    "partial": bool(result.get("partial")),
                    "analysis_debug": result.get("analysis_debug") or {},
                    "model_name": result.get("model_name") or "",
                    "requested_model_name": result.get("requested_model_name") or "",
                    "actual_model_name": result.get("actual_model_name") or "",
                    "provider_content_received": bool(result.get("provider_content_received")),
                    "final_answer_source": result.get("final_answer_source") or "CACHE",
                    "model_routing": result.get("model_routing") or {},
                }
                self.memory_manager.save_cached_response(
                    cache_key,
                    int(group_id),
                    str(result.get("question_type") or ""),
                    question,
                    source_signature,
                    packet.response,
                    cache_summary,
                    int(result.get("prompt_chars") or 0),
                )
            except Exception:
                # A presentation-cache refresh is optional and must not make a
                # valid advisor answer fail.
                pass
        return result

    def _ask_internal(
        self,
        group_id: int | None,
        question: str,
        *,
        conversation: Sequence[Mapping[str, str]] = (),
        conversation_id: str | None = None,
        attachments: Sequence[Mapping[str, Any]] = (),
        progress_callback: Callable[[str], None] | None = None,
        stream_callback: Callable[[str], None] | None = None,
        model_preference: str = "AUTO",
        cache_variant: str = OUTPUT_MODE_LEGACY,
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        progress = progress_callback or (lambda _message: None)
        question = str(question or "").strip()
        if not question:
            raise ValueError("请先输入问题")
        question_type = classify_question(question)
        query_route = self.query_router.route(question).as_dict()
        if group_id is None:
            response = _blocked_answer(
                "没有选中五开组合，也没有可读取的当前账号快照。",
                "请先导入或选择五开账号资料，再重新提问。",
            )
            return {"question_type": question_type, "response": response, "blocked": True, "context": {}}

        unconfirmed = unconfirmed_images(attachments)
        if unconfirmed:
            response = self._partial_information_answer(
                {"accounts": [], "guides": []},
                ["请先确认图片识别结果：" + "、".join(unconfirmed)],
            )
            return {
                "question_type": question_type, "response": response, "blocked": True,
                "context": {"unconfirmed_images": unconfirmed},
            }

        group_id = int(group_id)
        self.account_api.begin_request()
        conversation_id = conversation_id or self.memory_manager.latest_or_create_conversation(group_id)
        route_type = str(query_route.get("primary_type") or "")
        cache_rule_version = self._cache_rule_version(route_type, question)
        if route_type == "KNOWLEDGE_QUERY":
            progress("正在检索已确认知识与规则……")
            equipment_answer = (
                self.equipment_knowledge_service.answer_query(question)
                if self.equipment_knowledge_service is not None else None
            )
            if equipment_answer is not None:
                response = str(equipment_answer["response"])
                context = {
                    "question": question,
                    "question_type": "资料查询",
                    "accounts": [],
                    "all_snapshot_ids": [],
                    "guides": [],
                    "equipment_knowledge": {
                        "used": True,
                        "equipment_knowledge_ids": equipment_answer.get("equipment_knowledge_ids") or [],
                        "matched_count": len(equipment_answer.get("matches") or []),
                    },
                    "query_route": query_route,
                    "rule_version": CHAT_RULE_VERSION,
                    "knowledge_context_policy": "只读取用户已审核装备基础属性库；不加载账号快照",
                    "memory_stats": {
                        "knowledge_search_count": 1,
                        "database_query_count": 1,
                        "long_term_memory_hit": False,
                    },
                }
                return self._finish_local_answer(
                    group_id=group_id, conversation_id=conversation_id, question=question,
                    question_type="资料查询", query_route=query_route, response=response,
                    context=context, attachments=attachments, started_at=started_at,
                    blocked=False, progress=progress,
                )
            catalog_answer = (
                self.game_knowledge_catalog_service.answer_query(question)
                if self.game_knowledge_catalog_service is not None else None
            )
            if catalog_answer is not None:
                response = str(catalog_answer["response"])
                context = {
                    "question": question,
                    "question_type": "资料查询",
                    "accounts": [],
                    "all_snapshot_ids": [],
                    "guides": [],
                    "game_knowledge_catalog": {
                        "used": True,
                        "matched_count": len(catalog_answer.get("matches") or []),
                    },
                    "query_route": query_route,
                    "rule_version": CHAT_RULE_VERSION,
                    "knowledge_context_policy": "只读取已确认来源绑定游戏知识；不加载账号快照",
                    "memory_stats": {
                        "knowledge_search_count": 1,
                        "database_query_count": 1,
                        "long_term_memory_hit": False,
                    },
                }
                return self._finish_local_answer(
                    group_id=group_id, conversation_id=conversation_id, question=question,
                    question_type="资料查询", query_route=query_route, response=response,
                    context=context, attachments=attachments, started_at=started_at,
                    blocked=False, progress=progress,
                )
            search = getattr(self.knowledge_repository, "search_knowledge_query", None)
            if callable(search):
                results = [dict(item) for item in search(question, limit=8)]
            else:
                # Compatibility for small custom repositories. Production uses
                # the entity-aware method above.
                results = [dict(item) for item in self.knowledge_repository.search_knowledge(question, limit=8)]
            if self.guide_decision_engine is not None and hasattr(
                self.guide_decision_engine, "search_knowledge_entity"
            ):
                entities = knowledge_query_entities(question)
                if entities and results:
                    v4_results = [
                        dict(item)
                        for item in self.guide_decision_engine.search_knowledge_entity(
                            entities[0], limit=4
                        )
                    ]
                    merged: list[dict[str, Any]] = []
                    seen: set[tuple[str, str]] = set()
                    # Entity-aware repository hits carry an explicit
                    # KnowledgeMatchScore.  V4 guide snippets are only
                    # supplementary and must never outrank a verified
                    # definition/effect hit.
                    for item in [*results, *v4_results]:
                        key = (
                            str(item.get("document_id") or ""),
                            str(item.get("entity_excerpt") or item.get("snippet") or "")[:240],
                        )
                        if key in seen:
                            continue
                        seen.add(key)
                        merged.append(item)
                    results = merged[:8]
            response, blocked = self._knowledge_query_answer(question, results)
            context = {
                "question": question,
                "question_type": "资料查询",
                "accounts": [],
                "all_snapshot_ids": [],
                "guides": results,
                "query_route": query_route,
                "rule_version": CHAT_RULE_VERSION,
                "knowledge_context_policy": "只读取已确认知识与规则；不加载账号快照",
                "memory_stats": {
                    "knowledge_search_count": 1,
                    "database_query_count": 1,
                    "long_term_memory_hit": False,
                },
            }
            return self._finish_local_answer(
                group_id=group_id, conversation_id=conversation_id, question=question,
                question_type="资料查询", query_route=query_route, response=response,
                context=context, attachments=attachments, started_at=started_at,
                blocked=blocked, progress=progress,
            )

        if route_type == "ACCOUNT_DIAGNOSTIC":
            progress("正在逐字段诊断当前账号资料……")
            live_sync_report = self._ensure_live_freshness(group_id)
            report = self.account_diagnostic_service.diagnose_group(group_id)
            route_modes = self._route_modes(query_route)
            response = (
                self._account_missing_summary_answer(report)
                if "MISSING_ACCOUNT_SUMMARY" in route_modes
                else self._account_diagnostic_answer(report)
            )
            snapshot_ids = [
                int(item["snapshot_id"]) for item in report.get("accounts") or []
                if item.get("snapshot_id")
            ]
            context = {
                "question": question,
                "question_type": "账号诊断",
                "accounts": list(report.get("accounts") or []),
                "all_snapshot_ids": snapshot_ids,
                "diagnostic_report": report,
                "query_route": query_route,
                "rule_version": CHAT_RULE_VERSION,
                "memory_stats": {
                    "knowledge_search_count": 0,
                    "database_query_count": 1 + len(report.get("accounts") or []),
                    "long_term_memory_hit": False,
                },
            }
            if live_sync_report is not None:
                context["live_sync"] = live_sync_report
            return self._finish_local_answer(
                group_id=group_id, conversation_id=conversation_id, question=question,
                question_type="账号诊断", query_route=query_route, response=response,
                context=context, attachments=attachments, started_at=started_at,
                blocked=False, progress=progress,
            )

        if (
            route_type == "TEAM_ANALYSIS"
            and "CONCISE_TEAM_SHORTFALL" in self._route_modes(query_route)
        ):
            progress("正在读取最新确认快照并排序当前短板……")
            live_sync_report = self._ensure_live_freshness(group_id)
            dashboard = self.daily_decision_service.build(group_id)
            report = self.account_diagnostic_service.diagnose_group(group_id)
            response = self._concise_team_shortfall_answer(dashboard, report)
            snapshot_ids = [
                int(item["snapshot_id"])
                for item in report.get("accounts") or []
                if item.get("snapshot_id")
            ]
            context = {
                "question": question,
                "question_type": "五开短板查看",
                "accounts": list(report.get("accounts") or []),
                "all_snapshot_ids": snapshot_ids,
                "diagnostic_report": report,
                "team_growth_advice": dashboard.get("team_growth_advice") or {},
                "account_growth_advice": dashboard.get("account_growth_advice") or [],
                "query_route": query_route,
                "rule_version": CHAT_RULE_VERSION,
                "memory_stats": {
                    "knowledge_search_count": 0,
                    "database_query_count": 2 + len(report.get("accounts") or []),
                    "long_term_memory_hit": False,
                },
            }
            if live_sync_report is not None:
                context["live_sync"] = live_sync_report
            return self._finish_local_answer(
                group_id=group_id, conversation_id=conversation_id, question=question,
                question_type="五开短板查看", query_route=query_route, response=response,
                context=context, attachments=attachments, started_at=started_at,
                blocked=False, progress=progress,
            )

        progress("正在检查最新账号资料……")
        live_sync_report = self._ensure_live_freshness(group_id)
        if live_sync_report and str(live_sync_report.get("status")) not in {"CURRENT", "COMPLETED"}:
            response = self._partial_information_answer(
                {"accounts": [], "guides": []},
                ["实时资料同步状态异常，请先检查威海卫资料目录"],
            )
            return {
                "question_type": question_type, "response": response, "blocked": True,
                "context": {"live_sync": live_sync_report}, "live_sync": live_sync_report,
            }

        progress("正在读取账号长期记忆……")
        memory_bundle = self.memory_manager.ensure_long_term_memory(group_id)
        structured_bundle: dict[str, Any] = {}
        if route_type in {
            "ACCOUNT", "TEAM_ANALYSIS", "INVESTMENT", "INVESTMENT_ANALYSIS",
            "ACTIVITY_RECOMMENDATION", "EQUIPMENT_DECISION",
        }:
            progress("正在读取当前结构化账号事实……")
            structured_bundle = self.account_api.get_team_bundle(group_id)
        attachment_hashes = [
            str(item.get("content_hash") or "") for item in attachments if item.get("content_hash")
        ]
        cache_key = self.memory_manager.response_cache_key(
            group_id,
            f"{question_type}:{route_type}:{cache_rule_version}:{model_preference or 'AUTO'}:"
            f"{normalize_output_mode(cache_variant)}",
            question,
            str(memory_bundle.get("source_signature") or ""), attachment_hashes,
        )
        cached = self.memory_manager.get_cached_response(cache_key)
        if cached:
            cached_summary = dict(cached.get("context_summary") or {})
            cached_blocked = bool(cached_summary.get("blocked"))
            cached_degraded = bool(
                cached_summary.get("degraded") or cached_blocked
            )
            self.memory_manager.append_message(
                conversation_id, "user", question, question_type=question_type,
                attachments=[dict(item) for item in attachments],
            )
            self.memory_manager.append_message(
                conversation_id, "assistant", str(cached["response_text"]),
                question_type=question_type,
            )
            elapsed_ms = int((time.monotonic() - started_at) * 1000)
            self.memory_manager.record_metric(
                {
                    "conversation_id": conversation_id, "group_id": group_id,
                    "question_type": question_type, "cache_hit": 1,
                    "long_term_memory_hit": int(bool(memory_bundle.get("memory_hit"))),
                    "working_memory_hit": 1, "knowledge_search_count": 0,
                    "database_query_count": 3, "raw_context_chars": 0,
                    "prompt_chars": 0, "completion_chars": len(str(cached["response_text"])),
                    "elapsed_ms": elapsed_ms,
                }
            )
            progress("已从对话记忆快速生成回答。")
            return {
                "question_type": question_type,
                "response": str(cached["response_text"]),
                # A deterministic advisor fallback is degraded because the
                # provider response was unavailable, but it is not blocked:
                # the local decision engine has already removed unsupported
                # claims and produced a safe action plan.  Keeping these two
                # states separate prevents the presentation layer from
                # replacing a useful fallback with a generic data-gap card.
                "blocked": cached_blocked,
                "partial": bool(cached_summary.get("partial")),
                "degraded": cached_degraded,
                "context": cached_summary,
                "conversation_id": conversation_id,
                "cache_hit": True,
                "usage": {"cached": True, "api_calls": 0},
                "elapsed_ms": elapsed_ms,
                "live_sync": live_sync_report,
                "analysis_debug": cached_summary.get("analysis_debug") or {},
                "model_name": cached_summary.get("model_name") or "",
                "requested_model_name": cached_summary.get("requested_model_name") or "",
                "actual_model_name": cached_summary.get("actual_model_name") or cached_summary.get("model_name") or "",
                "requested_model": cached_summary.get("requested_model_name") or "",
                "actual_model": cached_summary.get("actual_model_name") or cached_summary.get("model_name") or "",
                "provider_content_received": bool(cached_summary.get("provider_content_received")),
                "final_answer_source": cached_summary.get("final_answer_source") or "CACHE",
                "model_routing": cached_summary.get("model_routing") or {},
            }

        progress("正在按等级检索相关攻略与必要资料……")
        decision_action = self.growth_task_service.record_decision_from_text(
            group_id, question, conversation
        )
        context = self._collect_context(
            group_id, question, question_type,
            conversation_id=conversation_id,
            memory_bundle=memory_bundle,
            attachments=attachments,
            query_route=query_route,
            structured_bundle=structured_bundle,
        )
        context = self._trim_context_for_route(context)
        source_context_chars = len(json.dumps(context, ensure_ascii=False, default=str))
        compact_decision_context = bool(context.get("advisor_decision_output_required"))
        prompt_context = (
            self._build_team_analysis_context(
                context,
                max_chars=(
                    TEAM_ANALYSIS_CONTEXT_MAX_CHARS
                    if route_type == "TEAM_ANALYSIS"
                    else ADVISOR_DECISION_CONTEXT_MAX_CHARS
                ),
            )
            if compact_decision_context
            else context
        )
        raw_context = json.dumps(prompt_context, ensure_ascii=False, default=str)
        if compact_decision_context:
            context["analysis_context_stats"] = {
                "version": ANALYSIS_CONTEXT_SUMMARY_VERSION,
                "route": route_type,
                "source_context_chars": source_context_chars,
                "prompt_context_chars": len(raw_context),
                "max_chars": (
                    TEAM_ANALYSIS_CONTEXT_MAX_CHARS
                    if route_type == "TEAM_ANALYSIS"
                    else ADVISOR_DECISION_CONTEXT_MAX_CHARS
                ),
                "full_database_sent": False,
                "guide_full_text_sent": False,
                "target_tokens": 10000,
            }
        if route_type == "TEAM_ANALYSIS":
            context["team_analysis_context_stats"] = {
                "version": ANALYSIS_CONTEXT_SUMMARY_VERSION,
                "compatibility_version": TEAM_ANALYSIS_CONTEXT_VERSION,
                "source_context_chars": source_context_chars,
                "prompt_context_chars": len(raw_context),
                "max_chars": TEAM_ANALYSIS_CONTEXT_MAX_CHARS,
                "full_equipment_lists_sent": False,
                "guide_full_text_sent": False,
                "debug_payload_sent": False,
                "approved_public_knowledge_sent": False,
            }
        analysis_debug = self._analysis_debug(context)
        if route_type == "TEAM_ANALYSIS":
            analysis_debug["team_context"] = dict(
                context.get("team_analysis_context_stats") or {}
            )
        context["analysis_debug"] = analysis_debug
        self.analysis_repository.record_query_route(
            group_id=group_id,
            question=question,
            route=query_route,
            conversation_id=conversation_id,
            used_sources=query_route.get("required_sources") or [],
            model_called=False,
        )
        if live_sync_report is not None:
            context["live_sync"] = live_sync_report
        if context.get("fact_lookup_only"):
            response = self._account_fact_answer(context)
            evidence = sorted(self._allowed_evidence_ids(context))
            self.memory_manager.append_message(
                conversation_id, "user", question, question_type=question_type,
                attachments=[dict(item) for item in attachments],
            )
            self.memory_manager.append_message(
                conversation_id, "assistant", response, question_type=question_type, evidence=evidence,
            )
            self.memory_manager.save_cached_response(
                cache_key, group_id, question_type, question,
                str(memory_bundle.get("source_signature") or ""), response,
                {"fact_lookup_only": True, "snapshot_ids": context.get("all_snapshot_ids") or []},
                len(raw_context),
            )
            elapsed_ms = int((time.monotonic() - started_at) * 1000)
            stats = context.get("memory_stats") or {}
            self.memory_manager.record_metric(
                {
                    "conversation_id": conversation_id, "group_id": group_id,
                    "question_type": question_type, "cache_hit": 0,
                    "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                    "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                    "knowledge_search_count": 0,
                    "database_query_count": int(stats.get("database_query_count") or 0),
                    "raw_context_chars": len(raw_context), "prompt_chars": 0,
                    "completion_chars": len(response), "elapsed_ms": elapsed_ms,
                }
            )
            progress("账号事实读取完成；本次未调用大模型。")
            return {
                "question_type": question_type, "response": response, "blocked": False,
                "context": context, "conversation_id": conversation_id,
                "cache_hit": False, "usage": {"api_calls": 0}, "elapsed_ms": elapsed_ms,
                "live_sync": live_sync_report,
                "analysis_debug": analysis_debug,
            }
        gaps = self._context_gaps(context, question_type)
        soft_gap_routes = {
            "TEAM_ANALYSIS", "INVESTMENT", "INVESTMENT_ANALYSIS",
            "ACTIVITY_RECOMMENDATION", "EQUIPMENT_DECISION", "PET_DECISION",
        }
        soft_account_gap = route_type == "ACCOUNT" and (
            question_type == "账号分析"
            or bool(context.get("advisor_decision_output_required"))
        )
        if gaps and (route_type in soft_gap_routes or soft_account_gap) and context.get("accounts"):
            context["unconfirmed_data_gaps"] = list(gaps)
            prompt_context = (
                self._build_team_analysis_context(
                    context,
                    max_chars=(
                        TEAM_ANALYSIS_CONTEXT_MAX_CHARS
                        if route_type == "TEAM_ANALYSIS"
                        else ADVISOR_DECISION_CONTEXT_MAX_CHARS
                    ),
                )
                if compact_decision_context
                else context
            )
            raw_context = json.dumps(prompt_context, ensure_ascii=False, default=str)
            if route_type == "TEAM_ANALYSIS":
                context["team_analysis_context_stats"]["prompt_context_chars"] = len(
                    raw_context
                )
                analysis_debug["team_context"] = dict(
                    context.get("team_analysis_context_stats") or {}
                )
        elif gaps:
            response = self._partial_information_answer(context, gaps)
            self.memory_manager.append_message(
                conversation_id, "user", question, question_type=question_type,
                attachments=[dict(item) for item in attachments],
            )
            self.memory_manager.append_message(
                conversation_id, "assistant", response, question_type=question_type,
                evidence=sorted(self._allowed_evidence_ids(context)),
            )
            self.memory_manager.save_cached_response(
                cache_key, group_id, question_type, question,
                str(memory_bundle.get("source_signature") or ""), response,
                {"partial": True, "gaps": list(gaps), "snapshot_ids": context.get("all_snapshot_ids") or []},
                len(raw_context),
            )
            elapsed_ms = int((time.monotonic() - started_at) * 1000)
            stats = context.get("memory_stats") or {}
            self.memory_manager.record_metric(
                {
                    "conversation_id": conversation_id, "group_id": group_id,
                    "question_type": question_type, "cache_hit": 0,
                    "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                    "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                    "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                    "database_query_count": int(stats.get("database_query_count") or 0),
                    "raw_context_chars": len(raw_context), "prompt_chars": len(raw_context),
                    "completion_chars": len(response), "elapsed_ms": elapsed_ms,
                }
            )
            progress("分析完成；已列出现有信息和需要补充的资料。")
            return {
                "question_type": question_type, "response": response, "blocked": True,
                "partial": True, "context": context, "conversation_id": conversation_id,
                "cache_hit": False, "usage": {"api_calls": 0}, "elapsed_ms": elapsed_ms,
                "live_sync": live_sync_report,
                "analysis_debug": analysis_debug,
            }

        default_profile = self.analysis_repository.get_model_profile()
        if default_profile is None:
            response = self._partial_information_answer(
                context, ["默认大模型配置；请到“设置 → 模型配置”完成配置"]
            )
            return {
                "question_type": question_type, "response": response, "blocked": True,
                "context": context, "analysis_debug": analysis_debug,
            }
        preference = str(model_preference or "AUTO").strip() or "AUTO"
        if (
            preference.upper() == "AUTO"
            and route_type != "TEAM_ANALYSIS"
            and hasattr(
            self.analysis_repository, "get_model_routing_settings"
            )
        ):
            routing_settings = self.analysis_repository.get_model_routing_settings()
            if str(routing_settings.get("selection_mode") or "AUTO").upper() == "MANUAL":
                setting_profile = routing_settings.get("manual_model_profile_id")
                setting_model = str(routing_settings.get("manual_model_id") or "").strip()
                if setting_profile and setting_model:
                    preference = f"{int(setting_profile)}:{setting_model}"
        available_models = (
            self.analysis_repository.list_available_models()
            if hasattr(self.analysis_repository, "list_available_models")
            else []
        )
        model_selection = self.model_router.select(
            question=question,
            route=query_route,
            available_models=available_models,
            default_profile=default_profile,
            preference=preference,
        )
        profile = default_profile
        if model_selection.model_profile_id and int(
            default_profile.get("model_profile_id") or 0
        ) != int(model_selection.model_profile_id):
            alternate = self.analysis_repository.get_model_profile(
                model_selection.model_profile_id
            )
            if alternate is not None:
                profile = alternate
        profile = dict(profile)
        profile["model_name"] = model_selection.model_id
        if "reasoning" not in {
            str(tag).casefold() for tag in model_selection.capability_tags
        }:
            # A profile can advertise both chat and reasoning models.  Do not
            # forward thinking-only parameters to the low-cost chat model.
            profile["reasoning_effort"] = ""
            profile["thinking_mode"] = "disabled"
        if compact_decision_context:
            # Keep PRO routing but bound the request.  V4 rules and the local
            # decision engine already provide the heavy deterministic work;
            # the model's job is to turn it into a concise visible answer.
            profile["reasoning_effort"] = ""
            profile["thinking_mode"] = "disabled"
            profile["max_output_tokens"] = min(
                1800, int(profile.get("max_output_tokens") or 1800)
            )
            profile["timeout_seconds"] = min(
                ADVISOR_DECISION_TIMEOUT_SECONDS,
                int(
                    profile.get("timeout_seconds")
                    or ADVISOR_DECISION_TIMEOUT_SECONDS
                ),
            )
            profile["retry_count"] = 0
        api_key = self.analysis_repository.get_model_api_key(profile["current_version_id"])
        fallback_selection = self.model_router.select_fallback(
            question=question,
            route=query_route,
            available_models=available_models,
            default_profile=default_profile,
            failed_model_id=model_selection.model_id,
        )
        fallback_profile: dict[str, Any] | None = None
        fallback_api_key = ""
        if fallback_selection is not None:
            fallback_base = self.analysis_repository.get_model_profile(
                fallback_selection.model_profile_id
            ) if fallback_selection.model_profile_id else default_profile
            if fallback_base is not None:
                fallback_profile = dict(fallback_base)
                fallback_profile["model_name"] = fallback_selection.model_id
                if "reasoning" not in {
                    str(tag).casefold() for tag in fallback_selection.capability_tags
                }:
                    fallback_profile["reasoning_effort"] = ""
                    fallback_profile["thinking_mode"] = "disabled"
                if compact_decision_context:
                    fallback_profile["reasoning_effort"] = ""
                    fallback_profile["thinking_mode"] = "disabled"
                    fallback_profile["max_output_tokens"] = min(
                        1800, int(fallback_profile.get("max_output_tokens") or 1800)
                    )
                    fallback_profile["timeout_seconds"] = min(
                        ADVISOR_DECISION_TIMEOUT_SECONDS,
                        int(
                            fallback_profile.get("timeout_seconds")
                            or ADVISOR_DECISION_TIMEOUT_SECONDS
                        ),
                    )
                    fallback_profile["retry_count"] = 0
                try:
                    fallback_api_key = self.analysis_repository.get_model_api_key(
                        fallback_profile["current_version_id"]
                    )
                except Exception:
                    fallback_profile = None
        session_context = self.memory_manager.build_session_context(
            conversation_id,
            str(memory_bundle.get("source_signature") or ""),
            window=8,
        )
        stored_history = list(session_context.get("recent_messages") or [])
        history = [
            {"role": str(item["role"]), "content": str(item["content"])}
            for item in [*stored_history, *conversation][-6:]
            if item.get("role") in {"user", "assistant"} and item.get("content")
        ]
        if compact_decision_context:
            history = self._compact_team_history(history)
        allowed_evidence_ids = sorted(self._allowed_evidence_ids(context))
        evidence_instructions = (
            "\n本次允许引用的本地依据编号如下（只能引用此列表中的编号）：\n"
            + "、".join(allowed_evidence_ids)
            + "\n引用时必须逐字使用“snapshot_id:数字”“document_id:编号”"
            "“price_record_id:数字”“market_observation_id:数字”“investment_id:数字”或“formula_id:数字”的格式，"
            "编号与冒号之间不得留空格。每个账号判断至少紧跟对应snapshot_id。\n"
            "严禁补算或猜测证据中没有的血量、防御、速度、提升百分比、回本周期、市场价和收益；"
            "缺少时写“未记录”或“当前资料不足，无法确定。”。"
        )
        decision_instructions = ""
        if bool(context.get("advisor_decision_output_required")):
            decision_route_modes = self._route_modes(query_route)
            if "EQUIPMENT_REALLOCATION" in decision_route_modes:
                decision_instructions = (
                    "\n本题只做现有装备审计与跨号调配，不是购买或投资题。回答必须简短、具体，"
                    "不得重复整队名单，不得输出三套资金方案。必须包含【结论】【已知事实】"
                    "【分析】【分析推测】【建议】【建议方案】【风险】【依据】【计算依据】【计算结果】。"
                    "优先列明确不合理项和可执行调配；每条写清原账号、部位、目标账号和数字依据。"
                    "若某件不能确定，只标记该件待确认，不能把整题改成‘资料不足’。"
                )
            else:
                decision_instructions = (
                    "\n本题是顾问决策题。结构化数据只能作为依据，禁止连续罗列数据库字段。"
                    "最终必须给行动建议，并原样包含【结论】【当前情况】【核心问题】"
                    "【推荐方案】【优先方案】【风险提醒】【风险】【暂不建议】【依据】。"
                    "为满足真实性审计，还必须在【当前情况】后写【已知事实】，在【核心问题】后写"
                    "【分析】和【分析推测】，并在【优先方案】后写【建议】和【建议方案】；"
                    "这些小节不能省略，也不能用相近标题代替。"
                    "【优先方案】必须恰好列出第一、第二、第三三项，每项分别写“项目：”和“原因：”。"
                    "每项还必须区分建议可信等级：A级为当前事实直接支持，B级为已审核攻略共识支持，"
                    "C级为必须使用已审核公式和完整前后数字的计算建议。A/B级建议不得因没有公式而被拒绝；"
                    "C级条件不足时只能写等待公式，不能生成数字收益。"
                    "请优先采用advisor_decision_seed中的确定性排序；若数据不足，行动可以是补齐"
                    "具体字段或暂缓购买，但不能只回复资料不足。"
                )
            if route_type in {
                "TEAM_ANALYSIS", "INVESTMENT_ANALYSIS", "EQUIPMENT_DECISION",
                "PET_DECISION",
            } and "EQUIPMENT_REALLOCATION" not in decision_route_modes:
                decision_instructions += (
                    "本题涉及培养、投资或装备决策，必须明确写出方案A：零人民币方案、"
                    "方案B：低成本游戏币投入方案、方案C：高投入方案，并逐项写"
                    "【资金来源】【游戏币成本】【提升效果】【周期】【替代方案】【回本逻辑】；"
                    "说明对未来账号出售价值的影响。没有可靠数字时写未记录，禁止猜测。"
                )
        preserved_facts = list(session_context.get("preserved_facts") or [])
        user_corrections = list(session_context.get("user_corrections") or [])
        if compact_decision_context:
            preserved_facts = [
                self._team_value(str(item), text_limit=240)
                for item in preserved_facts[:4]
            ]
            user_corrections = [
                self._team_value(str(item), text_limit=240)
                for item in user_corrections[:4]
            ]

        def build_messages(
            context_text: str,
            *,
            include_history: bool,
            retry_instruction: str = "",
        ) -> list[dict[str, str]]:
            local_history = history if include_history else []
            context_label = (
                "以下是顾问决策摘要；没有发送完整装备列表、攻略全文、调试信息或重复公共知识。"
                if compact_decision_context
                else "请严格使用以下本地证据回答："
            )
            decision_profile_prompt = self.china_user_decision_profile.system_prompt(
                context.get("china_user_decision_profile") or {
                    "version": CHINA_USER_DECISION_PROFILE_VERSION
                }
            )
            system_prompt = (
                COMPACT_ADVISOR_SYSTEM_PROMPT
                if compact_decision_context
                else SYSTEM_PROMPT
            )
            return [
                {"role": "system", "content": system_prompt + decision_profile_prompt},
                *local_history,
                {
                    "role": "user",
                    "content": (
                        f"用户问题：{question}\n"
                        f"识别类型：{question_type}\n"
                        + (
                            "用户决策记忆："
                            + json.dumps(decision_action, ensure_ascii=False)
                            + "\n"
                            if decision_action
                            else ""
                        )
                        + context_label
                        + "\n"
                        + context_text
                        + "\n会话压缩记忆（只保留数字、投资和用户更正）：\n"
                        + json.dumps(
                            {
                                "preserved_facts": preserved_facts,
                                "user_corrections": user_corrections,
                            },
                            ensure_ascii=False,
                        )
                        + evidence_instructions
                        + decision_instructions
                        + ("\n" + retry_instruction if retry_instruction else "")
                    ),
                },
            ]

        messages = build_messages(
            raw_context,
            include_history=not compact_decision_context,
        )
        prompt_chars_before_call = sum(
            len(str(item.get("content") or "")) for item in messages
        )
        # Chinese model tokenizers are commonly close to one token per Han
        # character.  Treat character count as a conservative upper bound
        # instead of the former /2 estimate that understated real usage.
        estimated_prompt_tokens = prompt_chars_before_call
        if compact_decision_context and estimated_prompt_tokens > 9000:
            prompt_context = self._build_team_analysis_context(
                context, max_chars=TEAM_ANALYSIS_RETRY_MAX_CHARS
            )
            raw_context = json.dumps(prompt_context, ensure_ascii=False, default=str)
            messages = build_messages(raw_context, include_history=False)
            prompt_chars_before_call = sum(
                len(str(item.get("content") or "")) for item in messages
            )
            estimated_prompt_tokens = prompt_chars_before_call
            context["analysis_context_stats"].update(
                {
                    "prompt_context_chars": len(raw_context),
                    "auto_recompressed_before_call": True,
                }
            )
            if route_type == "TEAM_ANALYSIS":
                context["team_analysis_context_stats"].update(
                    {
                        "prompt_context_chars": len(raw_context),
                        "auto_recompressed_before_call": True,
                    }
                )
        if compact_decision_context:
            context["analysis_context_stats"].update(
                {
                    "prompt_chars": prompt_chars_before_call,
                    "estimated_prompt_tokens_upper_bound": estimated_prompt_tokens,
                }
            )
            analysis_debug["analysis_context_summary"] = dict(
                context.get("analysis_context_stats") or {}
            )
        if route_type == "TEAM_ANALYSIS":
            context["team_analysis_context_stats"].update(
                {
                    "prompt_chars": prompt_chars_before_call,
                    "estimated_prompt_tokens_upper_bound": estimated_prompt_tokens,
                    "target_tokens": 10000,
                }
            )
            analysis_debug["team_context"] = dict(
                context.get("team_analysis_context_stats") or {}
            )
        self.memory_manager.append_message(
            conversation_id, "user", question, question_type=question_type,
            attachments=[dict(item) for item in attachments],
        )
        progress(f"正在生成回答（{model_selection.model_name}）……")
        client = self.client_factory()
        chat_kwargs: dict[str, Any] = {}
        if stream_callback is not None:
            try:
                if "on_delta" in inspect.signature(client.chat).parameters:
                    chat_kwargs["on_delta"] = stream_callback
            except (TypeError, ValueError):
                pass
        provider_call_count = 0
        last_actual_model_id = ""
        provider_usage_records: list[dict[str, Any]] = []
        failover_used = False

        def call_provider(
            request_messages: Sequence[Mapping[str, str]],
            *,
            allow_stream: bool,
            request_profile: Mapping[str, Any] | None = None,
        ) -> dict[str, Any]:
            nonlocal provider_call_count, last_actual_model_id, failover_used
            provider_call_count += 1
            call_started = time.monotonic()
            active_profile = dict(request_profile or profile)
            try:
                output = client.chat(
                    active_profile,
                    api_key,
                    request_messages,
                    **(chat_kwargs if allow_stream else {}),
                )
            except Exception as exc:
                last_actual_model_id = str(
                    getattr(exc, "response_model", "") or ""
                )
                call_latency_ms = int((time.monotonic() - call_started) * 1000)
                provider_usage_records.append(
                    {
                        "call_no": provider_call_count,
                        "requested_model": str(
                            active_profile.get("model_name")
                            or model_selection.model_id
                        ),
                        "actual_model": last_actual_model_id,
                        "success": False,
                        "usage": dict(getattr(exc, "usage", {}) or {}),
                        "latency_ms": call_latency_ms,
                    }
                )
                if hasattr(self.analysis_repository, "record_model_usage"):
                    try:
                        self.analysis_repository.record_model_usage(
                            {
                                "conversation_id": conversation_id,
                                "group_id": group_id,
                                "task_type": route_type or question_type,
                                "complexity": model_selection.complexity,
                                "model_profile_id": model_selection.model_profile_id,
                                "model_id": model_selection.model_id,
                                "requested_provider": str(profile.get("provider_name") or ""),
                                "actual_provider": "",
                                "requested_model_id": model_selection.model_id,
                                "actual_model_id": last_actual_model_id,
                                "selection_mode": model_selection.selection_mode,
                                "selection_reason": model_selection.reason,
                                "usage": dict(getattr(exc, "usage", {}) or {}),
                                "latency_ms": call_latency_ms,
                                "success": False,
                                "error_text": str(exc),
                            }
                        )
                    except Exception:
                        pass
                can_failover = (
                    not failover_used
                    # Empty/length-truncated content is handled by the existing
                    # compact-context retry below.  It is not evidence that the
                    # selected model is unavailable, so do not switch models.
                    and not isinstance(exc, ModelContentUnavailableError)
                    and fallback_selection is not None
                    and fallback_profile is not None
                    and fallback_api_key
                    and str(active_profile.get("model_name") or "")
                    != str(fallback_selection.model_id)
                )
                if not can_failover:
                    raise
                failover_used = True
                progress(
                    f"主模型暂时不可用，正在切换备用模型（{fallback_selection.model_name}）……"
                )
                fallback_started = time.monotonic()
                provider_call_count += 1
                try:
                    output = client.chat(
                        fallback_profile,
                        fallback_api_key,
                        request_messages,
                        **(chat_kwargs if allow_stream else {}),
                    )
                except Exception as fallback_error:
                    fallback_latency = int((time.monotonic() - fallback_started) * 1000)
                    provider_usage_records.append(
                        {
                            "call_no": provider_call_count,
                            "requested_model": fallback_selection.model_id,
                            "actual_model": str(
                                getattr(fallback_error, "response_model", "") or ""
                            ),
                            "success": False,
                            "usage": dict(getattr(fallback_error, "usage", {}) or {}),
                            "latency_ms": fallback_latency,
                            "failover": True,
                        }
                    )
                    if hasattr(self.analysis_repository, "record_model_failover"):
                        try:
                            self.analysis_repository.record_model_failover(
                                {
                                "conversation_id": conversation_id,
                                "group_id": group_id,
                                "task_type": route_type or question_type,
                                "requested_model_id": model_selection.model_id,
                                "failed_model_id": str(active_profile.get("model_name") or model_selection.model_id),
                                "fallback_model_id": fallback_selection.model_id,
                                "failure_reason": (
                                    f"主模型：{type(exc).__name__}: {exc}; "
                                    f"备用模型：{type(fallback_error).__name__}: {fallback_error}"
                                ),
                                "fallback_success": False,
                                "actual_model_id": "",
                                "latency_ms": call_latency_ms + fallback_latency,
                                }
                            )
                        except Exception:
                            pass
                    raise fallback_error from exc
                fallback_latency = int((time.monotonic() - fallback_started) * 1000)
                last_actual_model_id = str(
                    output.get("response_model") or fallback_selection.model_id
                )
                provider_usage_records.append(
                    {
                        "call_no": provider_call_count,
                        "requested_model": fallback_selection.model_id,
                        "actual_model": last_actual_model_id,
                        "success": True,
                        "usage": dict(output.get("usage") or {}),
                        "latency_ms": fallback_latency,
                        "failover": True,
                    }
                )
                if hasattr(self.analysis_repository, "record_model_usage"):
                    try:
                        self.analysis_repository.record_model_usage(
                            {
                                "conversation_id": conversation_id,
                                "group_id": group_id,
                                "task_type": route_type or question_type,
                                "complexity": fallback_selection.complexity,
                                "model_profile_id": fallback_selection.model_profile_id,
                                "model_id": last_actual_model_id,
                                "requested_provider": str(
                                    fallback_profile.get("provider_name") or ""
                                ),
                                "actual_provider": str(
                                    output.get("response_provider")
                                    or fallback_profile.get("provider_name")
                                    or ""
                                ),
                                "requested_model_id": fallback_selection.model_id,
                                "actual_model_id": last_actual_model_id,
                                "selection_mode": "AUTO_FAILOVER",
                                "selection_reason": fallback_selection.reason,
                                "usage": output.get("usage") or {},
                                "latency_ms": fallback_latency,
                                "success": True,
                            }
                        )
                    except Exception:
                        pass
                if hasattr(self.analysis_repository, "record_model_failover"):
                    try:
                        self.analysis_repository.record_model_failover(
                            {
                            "conversation_id": conversation_id,
                            "group_id": group_id,
                            "task_type": route_type or question_type,
                            "requested_model_id": model_selection.model_id,
                            "failed_model_id": str(active_profile.get("model_name") or model_selection.model_id),
                            "fallback_model_id": fallback_selection.model_id,
                            "failure_reason": f"{type(exc).__name__}: {exc}",
                            "fallback_success": True,
                            "actual_model_id": last_actual_model_id,
                            "latency_ms": call_latency_ms + fallback_latency,
                            }
                        )
                    except Exception:
                        pass
                output["failover"] = {
                    "used": True,
                    "failed_model": str(active_profile.get("model_name") or model_selection.model_id),
                    "fallback_model": fallback_selection.model_id,
                    "reason": str(exc),
                }
                return output
            last_actual_model_id = str(
                output.get("response_model") or model_selection.model_id
            )
            call_latency_ms = int((time.monotonic() - call_started) * 1000)
            provider_usage_records.append(
                {
                    "call_no": provider_call_count,
                    "requested_model": str(
                        active_profile.get("model_name") or model_selection.model_id
                    ),
                    "actual_model": last_actual_model_id,
                    "success": True,
                    "usage": dict(output.get("usage") or {}),
                    "latency_ms": call_latency_ms,
                }
            )
            if hasattr(self.analysis_repository, "record_model_usage"):
                try:
                    self.analysis_repository.record_model_usage(
                        {
                            "conversation_id": conversation_id,
                            "group_id": group_id,
                            "task_type": route_type or question_type,
                            "complexity": model_selection.complexity,
                            "model_profile_id": model_selection.model_profile_id,
                            "model_id": str(
                                output.get("response_model")
                                or model_selection.model_id
                            ),
                            "requested_provider": str(profile.get("provider_name") or ""),
                            "actual_provider": str(
                                output.get("response_provider")
                                or profile.get("provider_name")
                                or ""
                            ),
                            "requested_model_id": model_selection.model_id,
                            "actual_model_id": str(
                                output.get("response_model")
                                or model_selection.model_id
                            ),
                            "selection_mode": model_selection.selection_mode,
                            "selection_reason": model_selection.reason,
                            "usage": output.get("usage") or {},
                            "latency_ms": call_latency_ms,
                            "success": True,
                        }
                    )
                except Exception:
                    pass
            return output

        def provider_failure_result(
            reason: str,
            *,
            usage: Mapping[str, Any] | None = None,
            retry_count: int = 0,
        ) -> dict[str, Any]:
            safe = self._advisor_decision_fallback(
                context,
                reason=str(reason or "模型调用失败"),
                model_id=model_selection.model_id,
            )
            safe = self._append_model_trace(
                safe,
                requested_model=model_selection.model_id,
                actual_model=last_actual_model_id,
            )
            evidence = sorted(self._allowed_evidence_ids(context))
            self.memory_manager.append_message(
                conversation_id,
                "assistant",
                safe,
                question_type=question_type,
                evidence=evidence,
            )
            self.memory_manager.save_cached_response(
                cache_key,
                group_id,
                question_type,
                question,
                str(memory_bundle.get("source_signature") or ""),
                safe,
                {
                    "degraded": True,
                    "fallback_reason": str(reason or "模型调用失败"),
                    "snapshot_ids": context.get("all_snapshot_ids") or [],
                    "analysis_debug": analysis_debug,
                    "model_name": model_selection.model_id,
                    "model_routing": model_selection.as_dict(),
                },
                attempted_prompt_chars,
            )
            elapsed_ms = int((time.monotonic() - started_at) * 1000)
            stats = context.get("memory_stats") or {}
            self.memory_manager.record_metric(
                {
                    "conversation_id": conversation_id,
                    "group_id": group_id,
                    "question_type": question_type,
                    "cache_hit": 0,
                    "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                    "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                    "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                    "database_query_count": int(stats.get("database_query_count") or 0),
                    "raw_context_chars": len(raw_context),
                    "prompt_chars": attempted_prompt_chars,
                    "completion_chars": len(safe),
                    "elapsed_ms": elapsed_ms,
                }
            )
            progress("模型调用异常；已使用本地事实与攻略规则生成顾问建议。")
            return {
                "question_type": question_type,
                "response": safe,
                "blocked": False,
                "provider_blocked": True,
                "degraded": True,
                "context": context,
                "model_name": model_selection.model_id,
                "requested_model_name": model_selection.model_id,
                "actual_model_name": last_actual_model_id,
                "requested_model": model_selection.model_id,
                "actual_model": last_actual_model_id,
                "provider_content_received": False,
                "final_answer_source": "DETERMINISTIC_PROVIDER_FAILURE_FALLBACK",
                "model_routing": model_selection.as_dict(),
                "usage": {
                    "api_calls": provider_call_count,
                    "fallback": True,
                    "calls": list(provider_usage_records),
                    **dict(usage or {}),
                },
                "safety_rule_version": CHAT_RULE_VERSION,
                "safety_self_check": validate_text_response(
                    safe, question_type=question_type, question=question
                )[1],
                "retry_count": int(retry_count),
                "conversation_id": conversation_id,
                "cache_hit": False,
                "elapsed_ms": elapsed_ms,
                "prompt_chars": attempted_prompt_chars,
                "analysis_debug": analysis_debug,
                "live_sync": live_sync_report,
            }

        self.analysis_repository.record_query_route(
            group_id=group_id,
            question=question,
            route=query_route,
            conversation_id=conversation_id,
            used_sources=query_route.get("required_sources") or [],
            model_called=True,
        )
        content_retry_count = 0
        empty_content_attempt: dict[str, Any] = {}
        validation_base_messages = messages
        validation_profile: Mapping[str, Any] = profile
        attempted_prompt_chars = sum(
            len(str(item.get("content") or "")) for item in messages
        )
        try:
            result = call_provider(messages, allow_stream=True)
        except ModelContentUnavailableError as first_empty:
            if not bool(context.get("advisor_decision_output_required")):
                raise
            content_retry_count = 1
            empty_content_attempt = {
                "finish_reason": first_empty.finish_reason,
                "usage": dict(first_empty.usage),
                "reasoning_chars": first_empty.reasoning_chars,
                "streamed": first_empty.streamed,
            }
            progress("模型输出达到长度上限，正在使用更精简上下文重试……")
            retry_prompt_context = (
                self._build_team_analysis_context(
                    context, max_chars=TEAM_ANALYSIS_RETRY_MAX_CHARS
                )
                if compact_decision_context
                else context
            )
            retry_raw_context = json.dumps(
                retry_prompt_context, ensure_ascii=False, default=str
            )
            empty_retry_messages = build_messages(
                retry_raw_context,
                include_history=False,
                retry_instruction=(
                    "上一次模型在生成公开正文前达到输出长度上限。"
                    "本次关闭隐藏思考，只输出最终可见答案；不得复述内部推理过程。"
                ),
            )
            attempted_prompt_chars += sum(
                len(str(item.get("content") or ""))
                for item in empty_retry_messages
            )
            retry_profile = dict(profile)
            retry_profile["thinking_mode"] = "disabled"
            retry_profile["reasoning_effort"] = ""
            # The first request proved that the provider consumed the entire
            # 4K completion budget before producing public content.  Expand
            # only this one recovery request; ordinary calls keep their
            # configured budget and cost profile.
            if compact_decision_context:
                retry_profile["max_output_tokens"] = min(
                    1800, int(retry_profile.get("max_output_tokens") or 1800)
                )
                retry_profile["timeout_seconds"] = min(
                    30, int(retry_profile.get("timeout_seconds") or 30)
                )
                retry_profile["retry_count"] = 0
            else:
                retry_profile["max_output_tokens"] = max(
                    8192, int(retry_profile.get("max_output_tokens") or 0)
                )
            if route_type == "TEAM_ANALYSIS":
                context["team_analysis_context_stats"].update(
                    {
                        "empty_content_retry": True,
                        "first_finish_reason": first_empty.finish_reason,
                        "first_reasoning_chars": first_empty.reasoning_chars,
                        "retry_prompt_context_chars": len(retry_raw_context),
                        "retry_thinking_mode": "disabled",
                        "retry_max_output_tokens": retry_profile["max_output_tokens"],
                    }
                )
                analysis_debug["team_context"] = dict(
                    context.get("team_analysis_context_stats") or {}
                )
            try:
                result = call_provider(
                    empty_retry_messages,
                    allow_stream=False,
                    request_profile=retry_profile,
                )
                validation_base_messages = empty_retry_messages
                validation_profile = retry_profile
            except ModelContentUnavailableError as retry_empty:
                reason = (
                    "模型两次均未返回公开正文"
                    f"（首次finish_reason={first_empty.finish_reason or '未提供'}；"
                    f"重试finish_reason={retry_empty.finish_reason or '未提供'}）"
                )
                safe = self._advisor_decision_fallback(
                    context,
                    reason=reason,
                    model_id=model_selection.model_id,
                )
                safe = self._append_model_trace(
                    safe,
                    requested_model=model_selection.model_id,
                    actual_model=last_actual_model_id,
                )
                evidence = sorted(self._allowed_evidence_ids(context))
                self.memory_manager.append_message(
                    conversation_id,
                    "assistant",
                    safe,
                    question_type=question_type,
                    evidence=evidence,
                )
                elapsed_ms = int((time.monotonic() - started_at) * 1000)
                stats = context.get("memory_stats") or {}
                self.memory_manager.record_metric(
                    {
                        "conversation_id": conversation_id,
                        "group_id": group_id,
                        "question_type": question_type,
                        "cache_hit": 0,
                        "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                        "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                        "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                        "database_query_count": int(stats.get("database_query_count") or 0),
                        "raw_context_chars": len(raw_context),
                        "prompt_chars": attempted_prompt_chars,
                        "completion_chars": len(safe),
                        "elapsed_ms": elapsed_ms,
                    }
                )
                progress("模型生成失败；已保存包含当前事实依据的安全降级回答。")
                return {
                    "question_type": question_type,
                    "response": safe,
                    "blocked": False,
                    "provider_blocked": True,
                    "degraded": True,
                    "context": context,
                    "model_name": model_selection.model_id,
                    "requested_model_name": model_selection.model_id,
                    "actual_model_name": last_actual_model_id,
                    "requested_model": model_selection.model_id,
                    "actual_model": last_actual_model_id,
                    "provider_content_received": False,
                    "final_answer_source": "DETERMINISTIC_EMPTY_CONTENT_FALLBACK",
                    "model_routing": model_selection.as_dict(),
                    "usage": {
                        "api_calls": provider_call_count,
                        "fallback": True,
                        "calls": list(provider_usage_records),
                        "first": dict(first_empty.usage),
                        "retry": dict(retry_empty.usage),
                    },
                    "safety_rule_version": CHAT_RULE_VERSION,
                    "safety_self_check": validate_text_response(
                        safe, question_type=question_type, question=question
                    )[1],
                    "retry_count": content_retry_count,
                    "conversation_id": conversation_id,
                    "cache_hit": False,
                    "elapsed_ms": elapsed_ms,
                    "prompt_chars": attempted_prompt_chars,
                    "analysis_debug": analysis_debug,
                    "live_sync": live_sync_report,
                }
            except Exception as retry_error:
                return provider_failure_result(
                    f"模型精简重试失败：{type(retry_error).__name__}: {retry_error}",
                    retry_count=content_retry_count,
                )
        except Exception as provider_error:
            if not bool(context.get("advisor_decision_output_required")):
                raise
            return provider_failure_result(
                f"模型调用失败：{type(provider_error).__name__}: {provider_error}"
            )
        response = _normalize_safe_response_structure(result["content"])
        response = self._ensure_advisor_decision_output(response, context)
        response, removed_numbers = self._sanitize_unsupported_numbers(response, context)
        errors = self._validate_response(response, context)
        retry_errors: list[str] = []
        if errors:
            retry_messages = [
                *validation_base_messages,
                {"role": "assistant", "content": response},
                {
                    "role": "user",
                    "content": corrective_prompt(errors) + evidence_instructions,
                },
            ]
            attempted_prompt_chars += sum(
                len(str(item.get("content") or "")) for item in retry_messages
            )
            validation_retry_profile = dict(validation_profile)
            if bool(context.get("advisor_decision_output_required")):
                validation_retry_profile["thinking_mode"] = "disabled"
                validation_retry_profile["reasoning_effort"] = ""
                if compact_decision_context:
                    validation_retry_profile["max_output_tokens"] = min(
                        1800,
                        int(validation_retry_profile.get("max_output_tokens") or 1800),
                    )
                    validation_retry_profile["timeout_seconds"] = min(
                        30,
                        int(validation_retry_profile.get("timeout_seconds") or 30),
                    )
                    validation_retry_profile["retry_count"] = 0
                if route_type == "TEAM_ANALYSIS":
                    context["team_analysis_context_stats"].update(
                        {
                            "validation_retry_thinking_mode": "disabled",
                            "validation_retry_max_output_tokens": validation_retry_profile[
                                "max_output_tokens"
                            ],
                        }
                    )
                    analysis_debug["team_context"] = dict(
                        context.get("team_analysis_context_stats") or {}
                    )
            try:
                retry_result = call_provider(
                    retry_messages,
                    allow_stream=False,
                    request_profile=validation_retry_profile,
                )
            except ModelContentUnavailableError as validation_empty:
                if not bool(context.get("advisor_decision_output_required")):
                    raise
                safe = self._advisor_decision_fallback(
                    context,
                    reason=(
                        "模型真实性修正请求未返回公开正文"
                        f"（finish_reason={validation_empty.finish_reason or '未提供'}）"
                    ),
                    model_id=model_selection.model_id,
                )
                safe = self._append_model_trace(
                    safe,
                    requested_model=model_selection.model_id,
                    actual_model=last_actual_model_id,
                )
                evidence = sorted(self._allowed_evidence_ids(context))
                self.memory_manager.append_message(
                    conversation_id,
                    "assistant",
                    safe,
                    question_type=question_type,
                    evidence=evidence,
                )
                elapsed_ms = int((time.monotonic() - started_at) * 1000)
                stats = context.get("memory_stats") or {}
                self.memory_manager.record_metric(
                    {
                        "conversation_id": conversation_id,
                        "group_id": group_id,
                        "question_type": question_type,
                        "cache_hit": 0,
                        "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                        "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                        "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                        "database_query_count": int(stats.get("database_query_count") or 0),
                        "raw_context_chars": len(raw_context),
                        "prompt_chars": attempted_prompt_chars,
                        "completion_chars": len(safe),
                        "elapsed_ms": elapsed_ms,
                    }
                )
                progress("模型修正失败；已保存包含当前事实依据的安全降级回答。")
                return {
                    "question_type": question_type,
                    "response": safe,
                    "blocked": False,
                    "provider_blocked": True,
                    "degraded": True,
                    "context": context,
                    "model_name": model_selection.model_id,
                    "requested_model_name": model_selection.model_id,
                    "actual_model_name": last_actual_model_id,
                    "requested_model": model_selection.model_id,
                    "actual_model": last_actual_model_id,
                    "provider_content_received": True,
                    "final_answer_source": "DETERMINISTIC_SAFETY_FALLBACK",
                    "model_routing": model_selection.as_dict(),
                    "usage": {
                        "api_calls": provider_call_count,
                        "fallback": True,
                        "calls": list(provider_usage_records),
                        "first_response": dict(result.get("usage") or {}),
                        "validation_retry": dict(validation_empty.usage),
                    },
                    "safety_rule_version": CHAT_RULE_VERSION,
                    "safety_self_check": validate_text_response(
                        safe, question_type=question_type, question=question
                    )[1],
                    "validation_errors": list(errors),
                    "retry_count": content_retry_count + 1,
                    "conversation_id": conversation_id,
                    "cache_hit": False,
                    "elapsed_ms": elapsed_ms,
                    "prompt_chars": attempted_prompt_chars,
                    "analysis_debug": analysis_debug,
                    "live_sync": live_sync_report,
                }
            except Exception as validation_error:
                if not bool(context.get("advisor_decision_output_required")):
                    raise
                return provider_failure_result(
                    f"模型真实性修正请求失败：{type(validation_error).__name__}: {validation_error}",
                    usage={"first_response": dict(result.get("usage") or {})},
                    retry_count=content_retry_count + 1,
                )
            retry_response = _normalize_safe_response_structure(retry_result["content"])
            retry_response = self._ensure_advisor_decision_output(
                retry_response, context
            )
            retry_response, retry_removed_numbers = self._sanitize_unsupported_numbers(
                retry_response, context
            )
            removed_numbers.extend(retry_removed_numbers)
            retry_errors = self._validate_response(retry_response, context)
            if retry_errors:
                # V1.0.1: a local validation defect must not discard all
                # verified facts.  Return the deterministic partial packet and
                # keep every failed claim out of the formal answer.
                if bool(context.get("advisor_decision_output_required")):
                    safe = self._advisor_decision_fallback(
                        context,
                        reason=(
                            "模型两次输出未通过真实性与顾问结构校验："
                            + "；".join(retry_errors)
                        ),
                        model_id=model_selection.model_id,
                    )
                    safe = self._append_model_trace(
                        safe,
                        requested_model=model_selection.model_id,
                        actual_model=last_actual_model_id,
                    )
                else:
                    safe = self._partial_information_answer(
                        context,
                        list(context.get("unconfirmed_data_gaps") or [])
                        + ["以下模型表述未通过逐项真实性校验，已从正式建议中移除："]
                        + list(retry_errors),
                    )
                evidence = sorted(self._allowed_evidence_ids(context))
                self.memory_manager.append_message(
                    conversation_id, "assistant", safe,
                    question_type=question_type, evidence=evidence,
                )
                prompt_chars = attempted_prompt_chars
                self.memory_manager.save_cached_response(
                    cache_key, group_id, question_type, question,
                    str(memory_bundle.get("source_signature") or ""), safe,
                    {
                        "safe_fallback": True,
                        "degraded": True,
                        "snapshot_ids": context.get("all_snapshot_ids") or [],
                        "validation_errors": list(retry_errors),
                        "analysis_debug": analysis_debug,
                    },
                    prompt_chars,
                )
                elapsed_ms = int((time.monotonic() - started_at) * 1000)
                stats = context.get("memory_stats") or {}
                self.memory_manager.record_metric(
                    {
                        "conversation_id": conversation_id, "group_id": group_id,
                        "question_type": question_type, "cache_hit": 0,
                        "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                        "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                        "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                        "database_query_count": int(stats.get("database_query_count") or 0),
                        "raw_context_chars": len(raw_context), "prompt_chars": prompt_chars,
                        "completion_chars": len(safe), "elapsed_ms": elapsed_ms,
                    }
                )
                progress("分析完成；未通过校验的内容已移除，并保存安全回退回答。")
                return {
                    "question_type": question_type,
                    "response": safe,
                    "blocked": False,
                    "provider_blocked": True,
                    "degraded": True,
                    "context": context,
                    "model_name": model_selection.model_id,
                    "requested_model_name": model_selection.model_id,
                    "actual_model_name": last_actual_model_id,
                    "requested_model": model_selection.model_id,
                    "actual_model": last_actual_model_id,
                    "provider_content_received": True,
                    "final_answer_source": "DETERMINISTIC_SAFETY_FALLBACK",
                    "model_routing": model_selection.as_dict(),
                    "validation_errors": retry_errors,
                    "first_validation_errors": errors,
                    "retry_count": 1,
                    "conversation_id": conversation_id,
                    "analysis_debug": analysis_debug,
                    "removed_unverified_numbers": list(dict.fromkeys(removed_numbers)),
                    "usage": {
                        "api_calls": provider_call_count,
                        "calls": list(provider_usage_records),
                    },
                    "safety_rule_version": CHAT_RULE_VERSION,
                    "safety_self_check": validate_text_response(
                        safe, question_type=question_type, question=question
                    )[1],
                    "elapsed_ms": elapsed_ms,
                }
            response = retry_response
            result = retry_result
        actual_model_id = str(
            result.get("response_model") or last_actual_model_id or profile["model_name"]
        )
        if model_selection.complexity == "COMPLEX":
            snapshot_ids = [
                int(value) for value in analysis_debug.get("snapshot_ids") or []
            ]
            response = response.rstrip() + (
                "\n\n【本次分析依据】\n"
                f"账号事实：{len(snapshot_ids)}个最新快照"
                + (
                    "（" + "、".join(f"snapshot_id:{value}" for value in snapshot_ids) + "）"
                    if snapshot_ids else "（当前未读取到快照编号）"
                )
                + f"\n相关攻略：{int(analysis_debug.get('guide_count') or 0)}篇"
                + f"\n使用模型：{actual_model_id}"
                + f"\nrequested_model: {model_selection.model_id}"
                + f"\nactual_model: {actual_model_id}"
            )
        evidence = sorted(self._allowed_evidence_ids(context))
        self.memory_manager.append_message(
            conversation_id, "assistant", response, question_type=question_type, evidence=evidence,
        )
        prompt_chars = attempted_prompt_chars
        context_summary = {
            "snapshot_ids": context.get("all_snapshot_ids") or [],
            "document_ids": [item.get("document_id") for item in context.get("guides") or []],
            "memory_stats": context.get("memory_stats") or {},
            "level_strategy": context.get("level_strategy") or {},
            "analysis_debug": analysis_debug,
            "model_name": actual_model_id,
            "requested_model_name": model_selection.model_id,
            "actual_model_name": actual_model_id,
            "requested_model": model_selection.model_id,
            "actual_model": actual_model_id,
            "provider_content_received": True,
            "final_answer_source": "PROVIDER_VALIDATED",
            "model_routing": model_selection.as_dict(),
            "model_failover": dict(result.get("failover") or {}),
        }
        self.memory_manager.save_cached_response(
            cache_key, group_id, question_type, question,
            str(memory_bundle.get("source_signature") or ""), response,
            context_summary, prompt_chars,
        )
        elapsed_ms = int((time.monotonic() - started_at) * 1000)
        stats = context.get("memory_stats") or {}
        self.memory_manager.record_metric(
            {
                "conversation_id": conversation_id, "group_id": group_id,
                "question_type": question_type, "cache_hit": 0,
                "long_term_memory_hit": int(bool(stats.get("long_term_memory_hit"))),
                "working_memory_hit": int(bool(stats.get("working_memory_hit"))),
                "knowledge_search_count": int(stats.get("knowledge_search_count") or 0),
                "database_query_count": int(stats.get("database_query_count") or 0),
                "raw_context_chars": len(raw_context), "prompt_chars": prompt_chars,
                "completion_chars": len(response), "elapsed_ms": elapsed_ms,
            }
        )
        progress("分析完成。")
        result_usage = dict(result.get("usage") or {})
        result_usage["api_calls"] = provider_call_count
        result_usage["calls"] = list(provider_usage_records)
        if empty_content_attempt:
            result_usage["initial_empty_content_call"] = empty_content_attempt
        return {
            "question_type": question_type,
            "response": response,
            "blocked": False,
            "context": context,
            "model_name": actual_model_id,
            "requested_model_name": model_selection.model_id,
            "actual_model_name": actual_model_id,
            "requested_model": model_selection.model_id,
            "actual_model": actual_model_id,
            "provider_content_received": True,
            "final_answer_source": "PROVIDER_VALIDATED",
            "model_routing": model_selection.as_dict(),
            "model_failover": dict(result.get("failover") or {}),
            "usage": result_usage,
            "safety_rule_version": CHAT_RULE_VERSION,
            "safety_self_check": validate_text_response(
                response, question_type=question_type, question=question
            )[1],
            "retry_count": content_retry_count + (1 if errors and not retry_errors else 0),
            "task_action": None,
            "decision_action": decision_action,
            "task_sync": {
                "enabled": False,
                "created": 0,
                "reused": 0,
                "skipped": 0,
            },
            "live_sync": live_sync_report,
            "conversation_id": conversation_id,
            "cache_hit": False,
            "elapsed_ms": elapsed_ms,
            "prompt_chars": prompt_chars,
            "analysis_debug": analysis_debug,
            "removed_unverified_numbers": list(dict.fromkeys(removed_numbers)),
        }
