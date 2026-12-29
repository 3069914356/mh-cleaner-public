from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Callable

from .analysis_repository import AnalysisRepository
from .ai_provider import AIProviderManager, ModelCallError
from .currency import cny_to_game_coin, format_dual_price
from .knowledge_repository import KnowledgeRepository
from .repository import GrowthRepository, ValidationError
from .content_analysis import (
    CONTENT_ANALYSIS_DATABASE,
    ContentAnalysisRepository,
    canonical_json,
)
from .daily_decision import is_combat_account
from .decision_policy import (
    DECISION_RULE_VERSION,
    SELF_CHECK_ITEMS,
    build_game_coin_cycle_context,
    corrective_prompt,
)
from .investment_analysis import rank_combat_accounts_for_investment


PROMPT_RULE_VERSION = DECISION_RULE_VERSION
REQUIRED_PLAN_TITLES = {
    "A": "零人民币方案",
    "B": "低成本游戏币投入方案",
    "C": "高投入方案",
}

SYSTEM_RULES = """你不是聊天助手。你是“梦幻账号成长投资顾问”。

强制规则：
1. 必须先使用提供的五开账号真实快照，不得遗漏任何一个角色。
2. 必须查看个人资料和历史记录；历史AI方案只能作为参考，不能当成事实。
3. 必须使用攻略证据和已确认价格记录；没有价格记录时写“待询价”，不得编造。D级预算不得参与购买建议。
3.1 必须读取账号价值变化和历史投资效果；没有记录时明确说明缺失。
4. 不得编造装备价格、宝宝价格、收益、属性或任务收益。
5. 每个建议都必须提供来源ID、风险和可信度。
5.1 每个建议至少引用一个document_id攻略来源，并说明当前问题。
6. 必须按顺序输出A、B、C三个可比较方案：A零人民币方案，B低成本游戏币投入方案，C高投入方案。A、B不得新增人民币投入；C如包含人民币，必须标注“现金投入方案（非优先）”。
7. 不得提出自动修改账号数据库或自动保存投资记录。
8. 所有数字必须能在所引用的证据原文中找到；没有数字证据时使用定性描述。
9. 所有价格和投入必须先写“万游戏币”，再用括号显示“约多少元”；人民币只作辅助。
9.1 如果原始记录是人民币，必须按本次证据中的exchange_rate_id换算并标注人民币来源。
9.2 人物、装备、宝宝和宠装分析必须优先使用快照里的结构化数字字段；摘要文字只作补充。
9.3 只有当前值与目标值都有明确数字时才能计算提升差值；缺少任一数值必须写“未记录”，禁止按名称、等级、套装或历史AI方案猜测。
9.4 数据优先级固定为：最新确认账号属性版本 > 历史账号快照 > 其他账号资料 > 攻略 > 历史AI方案。
9.5 价格等级固定为A真实成交、B摆摊观察、C历史估值、D预算；优先A，D不得作为市场价格依据。
9.6 每个购买或投资步骤必须说明资金来源、游戏币成本、提升效果、周期、低成本替代、回本逻辑、失败风险、运营资金影响和账号出售价值影响。
9.7 五开投资排序只比较参战账号1、2、3、4、6号，并服从当前五开战略目标；辅助账号不参与战斗分析。
9.8 当前默认不投入人民币。资金优先顺序为当前游戏币、储备金、仓库资产变现、日常游戏产出；仓库不是免费资源，必须比较自用价值与出售价值。
9.9 不得只追求战斗力；必须同时考虑运营效率、账号完整度和未来可出售价值。
9.10 输出前必须完成七项自检，任一失败必须从证据重新分析，不得输出正式方案。
10. 严格输出JSON，不要使用Markdown代码块，不要输出JSON以外的说明。

JSON结构必须为：
{
  "user_goal": "与用户目标完全一致",
  "account_coverage_snapshot_ids": [全部五个snapshot_id数字],
  "historical_ai_treatment": "仅供参考，未作为事实",
  "conclusion": "直接结论",
  "basis": "依据概述",
  "known_facts": ["只写带来源ID的已知事实"],
  "analysis": "多因素分析",
  "inferences": ["明确标注为推测的分析"],
  "risk": "总体不确定性",
  "recommendation": "下一步行动",
  "analysis_summary": "整体短板总结",
  "data_limitations": ["资料限制"],
  "plans": [
    {
      "plan_code": "A或B或C",
      "title": "A为零人民币方案；B为低成本游戏币投入方案；C为高投入方案",
      "summary": "方案摘要",
      "confidence": "低或中或高",
      "risk_summary": "总体风险",
      "steps": [
        {
          "current_problem": "当前问题",
          "action": "做什么",
          "reason": "为什么",
          "funding_source": "当前游戏币/储备金/仓库资产变现/日常游戏产出；没有证据写待确认",
          "game_coin_cost": "第一成本单位；有证据才写万游戏币，否则写待核算或使用自产资源",
          "cash_cost": "A、B必须写不新增现金投入；C如含人民币必须写现金投入方案（非优先）",
          "time_cost": "有证据才写数字，否则定性描述",
          "cycle": "预计周期；无数字证据时定性描述",
          "expected_improvement": "有证据才写数字，否则定性描述",
          "low_cost_alternative": "低成本替代方案",
          "payback_logic": "如何通过效率、产出、完整度或未来出售价值形成回报；无数据不得预测收益",
          "operating_capital_risk": "是否占用流动资金并影响继续运营",
          "failure_risk": "失败风险",
          "account_value_impact": "对账号可出售价值的影响；无证据时定性描述",
          "risk": "风险",
          "confidence": "低或中或高",
          "source_ids": ["snapshot_id:...", "price_record_id:...", "document_id:...", "investment_id:..."]
        }
      ]
    }
  ],
  "self_check": {
    "读取真实账号数据": true,
    "具有来源依据": true,
    "事实与预测分离": true,
    "考虑游戏币成本": true,
    "提供低成本替代": true,
    "符合养号出售目标": true,
    "保护当前运营资金": true
  }
}
"""


SYSTEM_RULES += """
V0.8.5新增强制规则：
1. 正式分析前必须完成实时资料同步；同步失败不得使用旧缓存输出正式方案。
2. 装备适配必须优先执行game_rule_database中的确定性规则；规则判定为BLOCKED时禁止推荐。
3. 角色造型、性别或关键数字缺失时必须写“当前资料不足，无法确定”，不得按名称猜测。
4. 网页知识只有CONFIRMED状态可以引用；待审核内容不得进入正式推理。
5. 团队资产流转只能给出推荐，自用与出售价值必须比较，未经用户确认不得修改状态。
"""


def _strip_json_fence(text: str) -> str:
    value = str(text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.IGNORECASE)
        value = re.sub(r"\s*```$", "", value)
    start = value.find("{")
    end = value.rfind("}")
    return value[start : end + 1] if start >= 0 and end >= start else value


def _numeric_tokens(text: str) -> list[str]:
    return re.findall(r"(?<![A-Za-z_])\d+(?:\.\d+)?", text)


class AnalysisOutputValidator:
    REQUIRED_STEP_FIELDS = (
        "current_problem", "action", "reason", "funding_source", "cash_cost",
        "game_coin_cost", "time_cost", "cycle", "expected_improvement",
        "low_cost_alternative", "payback_logic", "operating_capital_risk", "failure_risk",
        "account_value_impact", "risk", "confidence", "source_ids",
    )

    def validate(
        self,
        raw_output: str,
        *,
        user_goal: str,
        required_snapshot_ids: Sequence[int],
        evidence_registry: Mapping[str, Any],
    ) -> dict[str, Any]:
        errors: list[str] = []
        try:
            output = json.loads(_strip_json_fence(raw_output))
        except json.JSONDecodeError as exc:
            return {"passed": False, "errors": [f"模型输出不是有效JSON：{exc.msg}"], "output": None}
        if not isinstance(output, dict):
            return {"passed": False, "errors": ["模型输出顶层必须是JSON对象"], "output": None}
        if output.get("user_goal") != user_goal:
            errors.append("输出未原样确认用户目标")
        expected_snapshots = sorted(int(value) for value in required_snapshot_ids)
        try:
            covered = sorted(int(value) for value in output.get("account_coverage_snapshot_ids", []))
        except (TypeError, ValueError):
            covered = []
        if covered != expected_snapshots:
            errors.append("未覆盖全部五个当前账号快照")
        if output.get("historical_ai_treatment") != "仅供参考，未作为事实":
            errors.append("没有明确把历史AI方案限定为参考资料")
        if not str(output.get("analysis_summary") or "").strip():
            errors.append("缺少五开短板总结")
        for field in ("conclusion", "basis", "analysis", "risk", "recommendation"):
            if not str(output.get(field) or "").strip():
                errors.append(f"缺少正式回答字段{field}")
        known_facts = output.get("known_facts")
        if not isinstance(known_facts, list) or not known_facts:
            errors.append("缺少独立的已知事实列表")
        elif not any("snapshot_id:" in str(item) for item in known_facts):
            errors.append("已知事实没有引用当前snapshot_id")
        inferences = output.get("inferences")
        if not isinstance(inferences, list) or not inferences:
            errors.append("缺少独立的分析推测列表")
        self_check = output.get("self_check")
        if not isinstance(self_check, dict):
            errors.append("缺少最终七项自检")
        else:
            for item in SELF_CHECK_ITEMS:
                if self_check.get(item) is not True:
                    errors.append(f"最终自检失败：{item}")

        plans = output.get("plans")
        if not isinstance(plans, list):
            plans = []
            errors.append("缺少方案列表")
        plan_codes = [plan.get("plan_code") for plan in plans if isinstance(plan, dict)]
        if len(plans) != 3 or sorted(plan_codes) != ["A", "B", "C"]:
            errors.append("必须且只能提供A、B、C三个方案")

        valid_evidence_ids = set(evidence_registry)
        used_sources: set[str] = set()
        for plan in plans:
            if not isinstance(plan, dict):
                errors.append("方案必须是JSON对象")
                continue
            code = plan.get("plan_code")
            if code in REQUIRED_PLAN_TITLES and plan.get("title") != REQUIRED_PLAN_TITLES[code]:
                errors.append(f"方案{code}标题必须是“{REQUIRED_PLAN_TITLES[code]}”")
            for field in ("summary", "confidence", "risk_summary"):
                if not str(plan.get(field) or "").strip():
                    errors.append(f"方案{code or '?'}缺少{field}")
            if plan.get("confidence") not in {"低", "中", "高"}:
                errors.append(f"方案{code or '?'}可信度不合法")
            steps = plan.get("steps")
            if not isinstance(steps, list) or not steps:
                errors.append(f"方案{code or '?'}至少需要一个执行步骤")
                continue
            for index, step in enumerate(steps, start=1):
                if not isinstance(step, dict):
                    errors.append(f"方案{code}第{index}步格式错误")
                    continue
                for field in self.REQUIRED_STEP_FIELDS:
                    if field not in step or step[field] in (None, "", []):
                        errors.append(f"方案{code}第{index}步缺少{field}")
                if step.get("confidence") not in {"低", "中", "高"}:
                    errors.append(f"方案{code}第{index}步可信度不合法")
                funding_source = str(step.get("funding_source") or "")
                if not any(
                    token in funding_source
                    for token in ("游戏币", "储备金", "仓库", "日常", "自产", "待确认")
                ):
                    errors.append(f"方案{code}第{index}步资金来源不符合游戏币自循环规则")
                cash_cost = str(step.get("cash_cost") or "")
                if code in {"A", "B"} and not any(
                    token in cash_cost for token in ("不新增现金投入", "不投入人民币")
                ):
                    errors.append(f"方案{code}第{index}步没有明确零人民币约束")
                if code == "C" and any(token in cash_cost for token in ("元", "人民币", "现金")):
                    if "现金投入方案" not in cash_cost or "非优先" not in cash_cost:
                        errors.append(f"方案C第{index}步的人民币内容没有标注为非优先现金投入方案")
                operating_risk = str(step.get("operating_capital_risk") or "")
                if not any(token in operating_risk for token in ("运营", "流动资金", "继续产出")):
                    errors.append(f"方案{code}第{index}步没有评估运营资金影响")
                warehouse_text = " ".join(
                    str(step.get(field) or "")
                    for field in ("action", "reason", "funding_source", "low_cost_alternative", "payback_logic")
                )
                if "仓库" in warehouse_text and not (
                    "自用价值" in warehouse_text and "出售价值" in warehouse_text
                ):
                    errors.append(f"方案{code}第{index}步使用仓库资产但没有比较自用价值和出售价值")
                source_ids = step.get("source_ids")
                if not isinstance(source_ids, list) or not source_ids:
                    continue
                if not any(str(source_id).startswith("document_id:") for source_id in source_ids):
                    errors.append(f"方案{code}第{index}步没有攻略document_id依据")
                invalid = [str(source_id) for source_id in source_ids if str(source_id) not in valid_evidence_ids]
                if invalid:
                    errors.append(f"方案{code}第{index}步引用不存在的来源：{', '.join(invalid)}")
                    continue
                used_sources.update(map(str, source_ids))
                referenced_text = "\n".join(
                    json.dumps(evidence_registry[str(source_id)], ensure_ascii=False, default=str)
                    for source_id in source_ids
                )
                step_text = " ".join(
                    str(step.get(field) or "")
                    for field in self.REQUIRED_STEP_FIELDS
                    if field != "source_ids"
                )
                for token in _numeric_tokens(step_text):
                    if not re.search(rf"(?<!\d){re.escape(token)}(?!\d)", referenced_text):
                        errors.append(
                            f"方案{code}第{index}步的数字“{token}”无法在所引来源中核对"
                        )
                money_text = f"{step.get('cash_cost', '')} {step.get('game_coin_cost', '')}"
                if _numeric_tokens(money_text) and not any(
                    str(source_id).startswith(("price_record_id:", "investment_id:"))
                    for source_id in source_ids
                ):
                    errors.append(f"方案{code}第{index}步的数字成本没有价格或投资记录来源")

        if plans and not used_sources:
            errors.append("所有方案均未使用任何来源")
        return {"passed": not errors, "errors": errors, "output": output if not errors else None}


def _build_account_bundle(repository: GrowthRepository, group_id: int) -> dict[str, Any]:
    group = repository.get_group(group_id)
    if group is None:
        raise ValidationError("五开组合不存在")
    accounts = repository.list_accounts(group_id)
    states = []
    blocking: list[str] = []
    warnings: list[str] = []
    combat_accounts = [account for account in accounts if is_combat_account(account)]
    auxiliary_accounts = [account for account in accounts if not is_combat_account(account)]
    if len(combat_accounts) != 5:
        blocking.append(
            f"当前组合必须正好包含5个参战账号，实际为{len(combat_accounts)}个"
        )
    for account in accounts:
        snapshot = repository.get_latest_snapshot(int(account["account_id"]))
        combat = is_combat_account(account)
        states.append({"account": account, "snapshot": snapshot, "is_combat": combat})
        label = f"{account['slot_no']}号·{account['character_name']}"
        if not combat:
            continue
        if snapshot is None:
            blocking.append(f"{label}没有当前属性快照")
            continue
        character = snapshot.get("character") or {}
        if character.get("level") is None:
            blocking.append(f"{label}缺少等级")
        if not str(account.get("sect") or "").strip():
            blocking.append(f"{label}缺少门派")
        if not snapshot.get("equipment"):
            warnings.append(f"{label}缺少装备摘要")
        if not snapshot.get("pets"):
            warnings.append(f"{label}缺少宝宝摘要")
        cultivation = snapshot.get("cultivation") or {}
        if not any(cultivation.get(key) is not None for key in (
            "attack_cultivation", "spell_cultivation", "defense_cultivation", "resistance_cultivation"
        )):
            warnings.append(f"{label}缺少修炼数据")
        if not snapshot.get("resources"):
            warnings.append(f"{label}缺少资源数据")
    return {
        "group": group,
        "states": states,
        "combat_account_ids": [int(item["account_id"]) for item in combat_accounts],
        "auxiliary_account_ids": [int(item["account_id"]) for item in auxiliary_accounts],
        "blocking_issues": blocking,
        "warnings": warnings,
        "complete": not blocking,
    }


def _derive_shortfalls(account_bundle: Mapping[str, Any]) -> list[str]:
    shortfalls = list(account_bundle["warnings"])
    states = [
        state for state in account_bundle["states"]
        if state["snapshot"] is not None and state.get("is_combat")
    ]
    if len(states) < 2:
        return shortfalls
    levels = [state["snapshot"]["character"].get("level") for state in states]
    levels = [int(value) for value in levels if value is not None]
    if levels and max(levels) != min(levels):
        shortfalls.append(f"五开等级不一致，最低{min(levels)}、最高{max(levels)}")
    equipment_counts = [len(state["snapshot"].get("equipment", [])) for state in states]
    if equipment_counts and min(equipment_counts) < max(equipment_counts):
        shortfalls.append(
            f"装备摘要不均衡，最少{min(equipment_counts)}件、最多{max(equipment_counts)}件"
        )
    pet_counts = [len(state["snapshot"].get("pets", [])) for state in states]
    if pet_counts and min(pet_counts) == 0:
        shortfalls.append("至少一个角色没有宝宝摘要")
    numeric_fields = (
        ("defense", "防御"), ("speed", "速度"), ("damage", "伤害"),
        ("spell_damage", "法伤"), ("fixed_damage", "固伤"),
    )
    for field, label in numeric_fields:
        values = [
            state["snapshot"].get("character", {}).get(field) for state in states
        ]
        known = [float(value) for value in values if value is not None]
        if len(known) >= 2 and min(known) < max(known) * 0.7:
            shortfalls.append(f"{label}存在明显队内差距，需核对最低角色")
    return list(dict.fromkeys(shortfalls))


class AIAnalysisEngine:
    def __init__(
        self,
        account_repository: GrowthRepository,
        knowledge_repository: KnowledgeRepository,
        analysis_repository: AnalysisRepository,
        *,
        client_factory: Callable[[], AIProviderManager] = AIProviderManager,
        live_sync_service=None,
        game_rule_repository=None,
        runtime_repository=None,
    ):
        self.account_repository = account_repository
        self.knowledge_repository = knowledge_repository
        self.analysis_repository = analysis_repository
        self.client_factory = client_factory
        self.live_sync_service = live_sync_service
        self.game_rule_repository = game_rule_repository
        self.runtime_repository = runtime_repository
        self.validator = AnalysisOutputValidator()
        self.content_analysis_repository = getattr(
            knowledge_repository, "content_analysis_repository", None
        )
        if self.content_analysis_repository is None and analysis_repository is not None:
            self.content_analysis_repository = ContentAnalysisRepository(
                analysis_repository.database_path.parent / CONTENT_ANALYSIS_DATABASE
            )

    def _collect_guide_results(self, goal: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query in (goal, "五开", "装备提升", "宝宝提升", "修炼技能", "账号保值"):
            try:
                found = self.knowledge_repository.search_knowledge(query, limit=6)
            except ValidationError:
                found = []
            for item in found:
                identity = str(item.get("content_fingerprint") or item["document_id"])
                if identity not in seen:
                    seen.add(identity)
                    results.append(item)
                if len(results) >= 24:
                    return results
        return results

    def run(self, group_id: int, user_goal: str, model_profile_id: int | None = None) -> dict[str, Any]:
        goal = str(user_goal or "").strip()
        if not goal:
            raise ValidationError("分析前必须确认用户目标")
        live_sync_report = None
        if self.live_sync_service is not None:
            live_sync_report = self.live_sync_service.ensure_current(int(group_id))
            if live_sync_report.status != "COMPLETED":
                raise ValidationError("实时资料同步失败，已禁止使用旧缓存生成正式方案")
        profile = self.analysis_repository.get_model_profile(model_profile_id)
        if profile is None:
            raise ValidationError("请先在“模型设置”页保存并选择一个模型")
        account_bundle = _build_account_bundle(self.account_repository, group_id)
        snapshot_ids = [
            int(state["snapshot"]["snapshot_id"])
            for state in account_bundle["states"]
            if state["snapshot"] is not None and state.get("is_combat")
        ]
        shortfalls = _derive_shortfalls(account_bundle)
        personal = self.knowledge_repository.search_personal(
            "", linked_group_id=group_id, include_old_versions=False, limit=30
        )
        guides = self._collect_guide_results(goal)
        prices = [
            item for item in self.analysis_repository.list_price_records(
                status="ACTIVE", limit=100
            )
            if str(item.get("credibility_grade") or "C") != "D"
        ]
        exchange_rate = self.analysis_repository.get_exchange_rate()
        raw_investments = self.account_repository.list_investments(group_id)
        investments: list[dict[str, Any]] = []
        investment_groups: dict[str, dict[str, Any]] = {}
        investment_fields = (
            "account_id", "investment_date", "category", "target_name", "description",
            "cash_cost_yuan", "game_coin_cost_wan", "resource_source", "status",
        )
        for item in raw_investments:
            payload = {field: item.get(field) for field in investment_fields}
            identity = canonical_json(payload)
            investment_source = f"investment_id:{item['investment_id']}"
            if not self.content_analysis_repository.has_source(
                scope="投资记录", source_reference=investment_source, payload=payload
            ):
                self.content_analysis_repository.analyze(
                    scope="投资记录",
                    object_type="投资记录",
                    object_key=(
                        f"{item.get('account_id') or 'group'}:{item.get('investment_date')}:"
                        f"{item.get('category')}:{item.get('target_name')}"
                    ),
                    payload=payload,
                    raw_content=item,
                    source_reference=investment_source,
                    source_time=str(item.get("created_at") or item.get("investment_date") or ""),
                    batch_reference=f"ai-read:group-{group_id}",
                    is_confirmed=True,
                )
            main = investment_groups.get(identity)
            if main is None:
                main = dict(item)
                main["duplicate_source_ids"] = [int(item["investment_id"])]
                main["duplicate_source_count"] = 1
                investment_groups[identity] = main
                investments.append(main)
            else:
                main["duplicate_source_ids"].append(int(item["investment_id"]))
                main["duplicate_source_count"] = len(main["duplicate_source_ids"])

        account_timeline: dict[int, list[dict[str, Any]]] = {}
        for state in account_bundle["states"]:
            account = state["account"]
            snapshot = state["snapshot"]
            account_id = int(account["account_id"])
            history = []
            for summary in self.account_repository.list_snapshots(account_id)[:10]:
                historical = self.account_repository.get_snapshot(
                    account_id, int(summary["snapshot_id"])
                )
                if historical is None:
                    continue
                history.append(historical)
                snapshot_source = f"snapshot_id:{historical['snapshot_id']}"
                for section in (
                    "identity", "character", "equipment", "pets",
                    "pet_equipment", "cultivation", "resources",
                ):
                    value = historical.get(section)
                    if value in (None, {}, []):
                        continue
                    if self.content_analysis_repository.has_source(
                        scope="当前账号数据库",
                        source_reference=snapshot_source,
                        payload=value,
                    ):
                        continue
                    self.content_analysis_repository.analyze(
                        scope="当前账号数据库",
                        object_type=section,
                        object_key=f"{account_id}:{section}",
                        payload=value,
                        raw_content=value,
                        source_reference=snapshot_source,
                        source_time=str(historical.get("created_at") or ""),
                        snapshot_id=int(historical["snapshot_id"]),
                        batch_reference=f"ai-read:group-{group_id}",
                        is_confirmed=True,
                    )
            account_timeline[account_id] = history
        account_values: list[dict[str, Any]] = []
        investment_effects: list[dict[str, Any]] = []
        for account in self.account_repository.list_accounts(group_id):
            account_values.extend(
                self.account_repository.list_account_values(int(account["account_id"]))
            )
            investment_effects.extend(
                self.account_repository.list_investment_effects(int(account["account_id"]))
            )
        try:
            active_tasks = self.analysis_repository.list_growth_tasks(
                int(group_id), statuses=("NOT_STARTED", "IN_PROGRESS", "PAUSED"),
                limit=500,
            )
        except Exception:
            active_tasks = []
        investment_account_ranking = rank_combat_accounts_for_investment(
            self.account_repository.list_accounts(group_id), active_tasks
        )
        account_fact_versions = self.account_repository.list_account_fact_versions(group_id)
        game_rules = (
            self.game_rule_repository.ai_context()
            if self.game_rule_repository is not None else {}
        )
        current_game_version = (
            self.game_rule_repository.current_game_version()
            if self.game_rule_repository is not None else None
        )
        if self.game_rule_repository is not None:
            game_rules["relevant_rules"] = self.game_rule_repository.relevant_rules(goal)
        approved_public_knowledge = (
            self.runtime_repository.approved_knowledge_context(limit=20)
            if self.runtime_repository is not None else []
        )
        team_assets = (
            self.runtime_repository.list_team_assets(group_id=int(group_id), limit=200)
            if self.runtime_repository is not None else []
        )

        warehouse_assets = [
            item for item in prices
            if "仓库" in str(item.get("source") or "")
        ]
        game_coin_cycle = build_game_coin_cycle_context(
            [
                {
                    "latest_snapshot": state.get("snapshot"),
                    "snapshot_id": (state.get("snapshot") or {}).get("snapshot_id"),
                }
                for state in account_bundle["states"]
                if state.get("snapshot") is not None
            ],
            warehouse_assets,
            strategic_goal=str(account_bundle["group"].get("strategic_goal") or "SELL_GROWTH"),
        )
        if (
            game_coin_cycle["confirmed_game_coin_wan"] is None
            and game_coin_cycle["confirmed_reserve_coin_wan"] is None
            and not game_coin_cycle["inventory_resources"]
            and not game_coin_cycle["warehouse_assets"]
        ):
            account_bundle["blocking_issues"].append(
                "当前资料不足，无法确定。缺少当前游戏币、储备金、仓库资产或可确认的日常产出来源"
            )
            account_bundle["complete"] = False

        price_references: list[dict[str, Any]] = []
        seen_price_identity: set[tuple[str, str, str, str, str]] = set()
        for price in prices:
            identity = (
                price["normalized_name"], price["normalized_spec"], price["server_name"],
                price["currency"], price["price_unit"],
            )
            if identity in seen_price_identity:
                continue
            seen_price_identity.add(identity)
            try:
                price_references.append(
                    self.analysis_repository.calculate_reference(
                        int(price["price_record_id"]), save_snapshot=False
                    )
                )
            except ValidationError:
                # One observation or a low-quality-only identity remains usable as
                # trace evidence, but never becomes a precise reference range.
                continue

        evidence_registry: dict[str, Any] = {}
        evidence_rows: list[dict[str, Any]] = []
        for state in account_bundle["states"]:
            snapshot = state["snapshot"]
            if snapshot is None:
                continue
            evidence_id = f"snapshot_id:{snapshot['snapshot_id']}"
            evidence_registry[evidence_id] = state
            evidence_rows.append({
                "evidence_type": "SNAPSHOT", "evidence_external_id": snapshot["snapshot_id"],
                "summary": f"{state['account']['slot_no']}号 {state['account']['character_name']} 当前快照",
            })
        for item in personal:
            evidence_id = f"personal_document_id:{item['personal_document_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "PERSONAL", "evidence_external_id": item["personal_document_id"],
                "source_position": item["source_position"], "summary": item["snippet"],
            })
        for item in guides:
            evidence_id = f"document_id:{item['document_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "GUIDE", "evidence_external_id": item["document_id"],
                "source_position": item["source_position"], "summary": item["snippet"],
            })
        for item in prices:
            evidence_id = f"price_record_id:{item['price_record_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "PRICE", "evidence_external_id": item["price_record_id"],
                "summary": (
                    f"{item['server_name']} {item['standard_name']} "
                    f"{format_dual_price(item['game_coin_amount_wan'], item['cny_equivalent'], input_currency=item['input_currency'])} "
                    f"可信等级{item.get('credibility_grade') or 'C'} "
                    f"exchange_rate_id:{item['exchange_rate_id']}"
                ),
            })
        for item in investments:
            evidence_id = f"investment_id:{item['investment_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "INVESTMENT", "evidence_external_id": item["investment_id"],
                "summary": item["target_name"],
            })
        for item in account_values:
            evidence_id = f"value_record_id:{item['value_record_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "VALUE",
                "evidence_external_id": item["value_record_id"],
                "summary": (
                    f"账号{item['account_id']}在{item['valuation_time']}的人工估值"
                    f"{format_dual_price(cny_to_game_coin(item['total_value_yuan'], exchange_rate), item['total_value_yuan'], input_currency='CNY')}，"
                    f"来源{item['valuation_source']}，exchange_rate_id:{exchange_rate['exchange_rate_id']}"
                ),
            })
        for item in investment_effects:
            evidence_id = f"investment_effect_id:{item['effect_record_id']}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "INVESTMENT",
                "evidence_external_id": f"effect:{item['effect_record_id']}",
                "summary": (
                    f"投资{item['investment_id']}的效果记录："
                    f"{item.get('attribute_change') or item.get('user_review') or '已复核'}"
                ),
            })
        for item in game_rules.get("relevant_rules", game_rules.get("weapon_types", [])):
            external_id = item.get("rule_id") or item.get("weapon_type_rule_id") or item.get("weapon_catalog_id")
            if external_id is None:
                continue
            evidence_id = f"rule_id:{external_id}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "RULE", "evidence_external_id": external_id,
                "summary": str(item.get("weapon_name") or item.get("weapon_type") or item.get("rule_name") or "游戏规则"),
            })
        for item in approved_public_knowledge:
            external_id = item["knowledge_candidate_id"]
            evidence_id = f"knowledge_candidate_id:{external_id}"
            evidence_registry[evidence_id] = item
            evidence_rows.append({
                "evidence_type": "PUBLIC", "evidence_external_id": external_id,
                "summary": str(item.get("summary") or item.get("title") or "已审核公共知识"),
            })
        if live_sync_report is not None:
            evidence_id = f"sync_run_id:{live_sync_report.sync_run_id}"
            evidence_registry[evidence_id] = live_sync_report.as_dict()
            evidence_rows.append({
                "evidence_type": "SYNC", "evidence_external_id": live_sync_report.sync_run_id,
                "summary": "AI分析前实时同步检查",
            })

        run_payload = {
            "group_id": group_id,
            "user_goal": goal,
            "strategic_goal": account_bundle["group"].get("strategic_goal") or "SELL_GROWTH",
            "model_profile_id": profile["model_profile_id"],
            "model_version_id": profile["current_version_id"],
            "prompt_rule_version": PROMPT_RULE_VERSION,
            "model_parameters": {
                "provider_name": profile["provider_name"], "api_base_url": profile["api_base_url"],
                "model_name": profile["model_name"], "model_release": profile["model_release"],
                "temperature": profile["temperature"], "max_output_tokens": profile["max_output_tokens"],
                "timeout_seconds": profile["timeout_seconds"], "retry_count": profile["retry_count"],
                "version_no": profile["version_no"],
            },
            "snapshot_ids": snapshot_ids,
            "personal_document_ids": [item["personal_document_id"] for item in personal],
            "guide_document_ids": [item["document_id"] for item in guides],
            "price_record_ids": [item["price_record_id"] for item in prices],
            "investment_ids": [item["investment_id"] for item in investments],
            "account_value_record_ids": [item["value_record_id"] for item in account_values],
            "sync_run_id": live_sync_report.sync_run_id if live_sync_report is not None else None,
            "knowledge_candidate_ids": [item["knowledge_candidate_id"] for item in approved_public_knowledge],
            "game_version": current_game_version or {},
            "completeness": {
                "complete": account_bundle["complete"],
                "blocking_issues": account_bundle["blocking_issues"],
                "warnings": account_bundle["warnings"],
            },
            "shortfalls": shortfalls,
            "evidence_registry": evidence_registry,
        }
        run_id = self.analysis_repository.create_analysis_run(run_payload)
        if current_game_version is not None:
            self.analysis_repository.bind_analysis_game_version(
                run_id, current_game_version
            )
        if not account_bundle["complete"]:
            validation = {
                "passed": False,
                "errors": ["账号资料完整性检查未通过", *account_bundle["blocking_issues"]],
            }
            self.analysis_repository.complete_analysis_run(
                run_id, status="BLOCKED", raw_output="", validation=validation,
                evidence=evidence_rows,
            )
            return {"analysis_run_id": run_id, "status": "BLOCKED", "validation": validation}
        if not guides:
            validation = {"passed": False, "errors": ["未检索到攻略来源，禁止输出正式方案"]}
            self.analysis_repository.complete_analysis_run(
                run_id, status="BLOCKED", raw_output="", validation=validation,
                evidence=evidence_rows,
            )
            return {"analysis_run_id": run_id, "status": "BLOCKED", "validation": validation}

        prompt_context = {
            "user_goal": goal,
            "current_account_database": account_bundle,
            "account_fact_versions": account_fact_versions,
            "fact_priority_policy": "最新确认账号属性版本优先，历史快照只用于成长对比",
            "game_coin_cycle": game_coin_cycle,
            "personal_library": personal,
            "personal_library_policy": "账号详情和用户笔记为次级证据；历史AI方案仅供参考",
            "duplicate_policy": "相同内容只作为一个主证据；duplicate_source_count只表示来源数量，不增加事实权重",
            "game_guides": guides,
            "game_rule_database": game_rules,
            "game_rule_priority": "游戏规则 > 当前账号事实 > 数字属性 > 攻略知识 > 历史AI方案 > 模型推理",
            "approved_public_knowledge": approved_public_knowledge,
            "team_asset_pool": team_assets,
            "team_asset_policy": "仓库资产不是免费资源，必须比较自用价值与出售价值；AI不得自动流转资产",
            "live_sync": live_sync_report.as_dict() if live_sync_report is not None else None,
            "active_price_records": prices,
            "price_credibility_policy": "A真实成交 > B摆摊观察 > C历史估值；D预算已排除，不得当成交价",
            "current_exchange_rate": exchange_rate,
            "currency_display_policy": "游戏币为第一成本单位，人民币只在括号中辅助显示",
            "structured_numeric_policy": {
                "priority": "结构化人物、装备、宝宝和宠装数字优先于文字摘要",
                "comparison": "当前值与目标值均有证据时才计算差值",
                "missing": "缺失字段写未记录，禁止推测",
            },
            "price_reference_results": price_references,
            "investment_history": investments,
            "investment_effect_history": investment_effects,
            "account_value_history": account_values,
            "account_snapshot_timeline": account_timeline,
            "deterministic_shortfalls": shortfalls,
            "investment_account_ranking": investment_account_ranking,
            "investment_framework": {
                "required": [
                    "资金来源", "游戏币成本", "提升效果", "周期", "低成本替代", "回本逻辑",
                    "失败风险", "运营资金影响", "账号出售价值影响",
                ],
                "plans": ["A零人民币", "B低成本游戏币投入", "C高投入（现金非优先）"],
            },
            "final_self_check": list(SELF_CHECK_ITEMS),
            "allowed_source_ids": sorted(evidence_registry),
        }
        messages = (
            {"role": "system", "content": SYSTEM_RULES},
            {
                "role": "user",
                "content": "请严格根据以下本地证据生成三个方案：\n"
                + json.dumps(prompt_context, ensure_ascii=False, default=str),
            },
        )
        try:
            api_key = self.analysis_repository.get_model_api_key(profile["current_version_id"])
            client = self.client_factory()
            response = client.chat(profile, api_key, messages)
            raw_output = response["content"]
        except (ModelCallError, OSError, ValueError) as exc:
            validation = {"passed": False, "errors": [f"模型调用失败：{exc}"]}
            self.analysis_repository.complete_analysis_run(
                run_id, status="MODEL_FAILED", raw_output="", validation=validation,
                evidence=evidence_rows,
            )
            return {"analysis_run_id": run_id, "status": "MODEL_FAILED", "validation": validation}

        validation = self.validator.validate(
            raw_output,
            user_goal=goal,
            required_snapshot_ids=snapshot_ids,
            evidence_registry=evidence_registry,
        )
        if not validation["passed"]:
            retry_messages = (
                *messages,
                {"role": "assistant", "content": raw_output},
                {"role": "user", "content": corrective_prompt(validation["errors"])},
            )
            try:
                retry_response = client.chat(profile, api_key, retry_messages)
                retry_raw_output = retry_response["content"]
                retry_validation = self.validator.validate(
                    retry_raw_output,
                    user_goal=goal,
                    required_snapshot_ids=snapshot_ids,
                    evidence_registry=evidence_registry,
                )
            except (ModelCallError, OSError, ValueError) as exc:
                retry_raw_output = raw_output
                retry_validation = {
                    "passed": False,
                    "errors": [*validation["errors"], f"安全重试失败：{exc}"],
                    "output": None,
                }
            if retry_validation["passed"]:
                raw_output = retry_raw_output
                validation = retry_validation
            else:
                validation = {
                    "passed": False,
                    "errors": retry_validation["errors"],
                    "first_errors": validation["errors"],
                    "retry_count": 1,
                    "output": None,
                }
        if not validation["passed"]:
            self.analysis_repository.complete_analysis_run(
                run_id, status="VALIDATION_FAILED", raw_output=raw_output,
                validation=validation, evidence=evidence_rows,
            )
            return {
                "analysis_run_id": run_id, "status": "VALIDATION_FAILED",
                "validation": validation,
            }
        final_output = validation["output"]
        self.analysis_repository.complete_analysis_run(
            run_id, status="COMPLETED", raw_output=raw_output,
            validation={"passed": True, "errors": []}, final_output=final_output,
            evidence=evidence_rows,
        )
        return {
            "analysis_run_id": run_id, "status": "COMPLETED",
            "validation": {"passed": True, "errors": []}, "output": final_output,
            "evidence_registry": evidence_registry,
            "safety_rule_version": PROMPT_RULE_VERSION,
            "retry_count": 1 if raw_output != response["content"] else 0,
        }


def format_analysis_output(
    output: Mapping[str, Any], evidence_registry: Mapping[str, Any] | None = None
) -> str:
    lines = [
        f"用户目标：{output['user_goal']}",
        f"账号快照：{', '.join(map(str, output['account_coverage_snapshot_ids']))}",
        f"历史AI方案：{output['historical_ai_treatment']}",
        "【结论】",
        str(output.get("conclusion") or "未提供"),
        "【依据】",
        str(output.get("basis") or "未提供"),
        "【已知事实】",
        *(f"- {item}" for item in (output.get("known_facts") or ["未提供"])),
        "【分析】",
        str(output.get("analysis") or "未提供"),
        "【分析推测】",
        *(f"- {item}" for item in (output.get("inferences") or ["未提供"])),
        "【风险】",
        str(output.get("risk") or "未提供"),
        "【建议】",
        "【建议方案】",
        str(output.get("recommendation") or "未提供"),
        "",
        "五开短板总结：",
        str(output["analysis_summary"]),
    ]
    limitations = output.get("data_limitations") or []
    if limitations:
        lines.extend(("", "资料限制：", *(f"- {item}" for item in limitations)))
    for plan in output["plans"]:
        lines.extend(
            (
                "", "=" * 70,
                f"方案{plan['plan_code']}：{plan['title']}（可信度：{plan['confidence']}）",
                plan["summary"],
                f"总体风险：{plan['risk_summary']}",
            )
        )
        for index, step in enumerate(plan["steps"], start=1):
            lines.extend(
                (
                    "", f"步骤{index}｜{step['action']}",
                    f"当前问题：{step['current_problem']}",
                    f"原因：{step['reason']}",
                    f"资金来源：{step.get('funding_source') or '待确认'}",
                    f"游戏币成本：{step['game_coin_cost']}",
                    f"人民币辅助价值：{step['cash_cost']}",
                    f"时间成本：{step['time_cost']}",
                    f"周期：{step.get('cycle') or '待确认'}",
                    f"预期改善：{step['expected_improvement']}",
                    f"低成本替代：{step.get('low_cost_alternative') or '旧方案未记录'}",
                    f"回本逻辑：{step.get('payback_logic') or '旧方案未记录'}",
                    f"运营资金风险：{step.get('operating_capital_risk') or '旧方案未记录'}",
                    f"失败风险：{step.get('failure_risk') or step.get('risk') or '旧方案未记录'}",
                    f"账号价值影响：{step.get('account_value_impact') or '旧方案未记录'}",
                    f"风险：{step['risk']}",
                    f"可信度：{step['confidence']}",
                    f"来源：{', '.join(step['source_ids'])}",
                )
            )
            guides = []
            if evidence_registry:
                for source_id in step["source_ids"]:
                    if str(source_id).startswith("document_id:"):
                        guide = evidence_registry.get(str(source_id))
                        if guide:
                            guides.append(guide)
            if guides:
                lines.append("【攻略依据】")
                for guide in guides:
                    lines.extend(
                        (
                            f"攻略名称：{guide.get('document_title') or guide.get('file_name') or '未命名攻略'}",
                            f"document_id：{guide.get('document_id')}",
                            f"检索命中：{guide.get('match_position') or guide.get('match_type') or '正文/标题联合检索'}",
                            f"原文位置：{guide.get('source_position') or '未记录'}",
                            f"原文片段：{guide.get('snippet') or '未记录'}",
                            f"分类：{guide.get('category') or '未分类'}",
                            f"标签：{guide.get('tags') or '无'}",
                            f"重复来源数量：{guide.get('duplicate_source_count') or 1}（只按1个主证据计算）",
                        )
                    )
    checks = output.get("self_check") or {}
    lines.extend(("", "【安全自检】"))
    lines.extend(
        f"- {item}：{'通过' if checks.get(item) is True else '未通过'}"
        for item in SELF_CHECK_ITEMS
    )
    return "\n".join(lines)
