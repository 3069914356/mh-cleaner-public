from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence


V9_DECISION_HUB_VERSION = "V9_OPERATING_DECISION_HUB_1"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _bounded(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _dedupe(values: Sequence[Any], limit: int = 12) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _bounded(value, 600)
        if text and text not in seen:
            seen.add(text)
            result.append(text)
        if len(result) >= limit:
            break
    return result


class RealOperationsDataCenterV9:
    """Verified operating data on top of the V8 metric service.

    Missing values remain ``None``.  The service never assumes an unrecorded
    day is zero and never derives real income from account configuration.
    """

    REQUIRED_FIELDS = (
        "daily_income_game_coin_wan",
        "input_cost_game_coin_wan",
        "resource_consumption_game_coin_wan",
        "time_minutes",
    )

    def __init__(self, v8_operations_service) -> None:
        self.v8_operations_service = v8_operations_service

    def record_confirmed(self, group_id: int, **payload: Any) -> dict[str, Any]:
        payload["source"] = str(payload.get("source") or "USER_CONFIRMED")
        return self.v8_operations_service.record_confirmed(int(group_id), **payload)

    @staticmethod
    def _row_profit(row: Mapping[str, Any]) -> float | None:
        income = _number(row.get("daily_income_game_coin_wan"))
        input_cost = _number(row.get("input_cost_game_coin_wan"))
        resource = _number(row.get("resource_consumption_game_coin_wan"))
        if income is None or input_cost is None or resource is None:
            return None
        return round(income - input_cost - resource, 2)

    def build(self, group_id: int) -> dict[str, Any]:
        base = self.v8_operations_service.build(int(group_id))
        rows = [dict(row) for row in base.get("recent_metrics") or []]
        latest = rows[0] if rows else {}
        missing = [field for field in self.REQUIRED_FIELDS if latest.get(field) in (None, "")]
        profits = [self._row_profit(row) for row in reversed(rows)]
        known_profits = [value for value in profits if value is not None]
        latest_profit = self._row_profit(latest) if latest else None
        time_minutes = _number(latest.get("time_minutes")) if latest else None
        profit_per_hour = (
            round(latest_profit / (time_minutes / 60.0), 2)
            if latest_profit is not None and time_minutes and time_minutes > 0 else None
        )
        if len(known_profits) >= 2:
            change = round(known_profits[-1] - known_profits[-2], 2)
            trend = "上升" if change > 0 else "下降" if change < 0 else "持平"
        else:
            change = None
            trend = "数据不足"
        return {
            **base,
            "version": "REAL_OPERATIONS_DATA_CENTER_V2",
            "verified_record_count": len(rows),
            "latest_verified_record": latest,
            "latest_profit_game_coin_wan": latest_profit,
            "profit_per_hour_game_coin_wan": profit_per_hour,
            "trend": {"direction": trend, "latest_change_game_coin_wan": change},
            "data_quality": {
                "status": "COMPLETE" if latest and not missing else "MISSING",
                "missing_fields": missing,
                "known_field_count": len(self.REQUIRED_FIELDS) - len(missing) if latest else 0,
                "required_field_count": len(self.REQUIRED_FIELDS),
            },
            "policy": {
                "unrecorded_day_is_zero": False,
                "configuration_is_income_evidence": False,
                "user_confirmation_required": True,
                "facts_mutated": False,
            },
        }


class StrategicGoalPlanningService:
    """Decomposes an already-confirmed long-term memory into reviewable stages."""

    def __init__(self, repository, memory_service, team_operations_service) -> None:
        self.repository = repository
        self.memory_service = memory_service
        self.team_operations_service = team_operations_service

    @staticmethod
    def _goal_text(row: Mapping[str, Any]) -> str:
        content = dict(row.get("content") or {})
        return str(content.get("goal") or content.get("target") or row.get("title") or "").strip()

    def build(
        self, group_id: int, *, memory_id: int | None = None,
        persist: bool = True, force: bool = False,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        memory = self.memory_service.build(int(group_id))
        goals = [dict(row) for row in memory.get("long_term_goals") or []]
        selected = next(
            (row for row in goals if memory_id is not None and int(row.get("memory_id") or 0) == int(memory_id)),
            goals[0] if goals else None,
        )
        if not selected:
            return {
                "version": "STRATEGIC_GOAL_PLANNING_V1",
                "status": "WAITING_CONFIRMED_GOAL",
                "message": "尚无已确认长期目标；请先在长期记忆中心确认目标。",
                "stages": [],
                "confirmation_required": True,
                "facts_mutated": False,
            }
        route = self.team_operations_service.build(
            int(group_id), force=force, context=context
        )
        focuses = _dedupe(route.get("focuses") or [], 6)
        goal_text = self._goal_text(selected)
        stage_actions = focuses or ["先补齐影响判断的关键资料，再确认第一项提升方向"]
        stages = [
            {
                "horizon_months": 1,
                "stage": "事实与最大短板确认",
                "actions": stage_actions[:2],
                "budget_game_coin_wan": None,
                "budget_status": "待用户确认",
                "risks": ["资料未补齐时不做精确采购预算"],
                "acceptance_criteria": ["最大短板有事实依据", "至少一项建议有执行结果"],
            },
            {
                "horizon_months": 3,
                "stage": "当前生态稳定提升",
                "actions": stage_actions[:4],
                "budget_game_coin_wan": None,
                "budget_status": "根据首月真实现金流再确认",
                "risks": ["价格和实际收益变化会使原预算失效"],
                "acceptance_criteria": ["首月复盘通过", "经营资金未转为持续负值"],
            },
            {
                "horizon_months": 6,
                "stage": "长期路线复核",
                "actions": [str(route.get("long_term") or "复核长期目标与跨阶段条件")],
                "budget_game_coin_wan": None,
                "budget_status": "只在前3个月结果达标后确认",
                "risks": ["禁止根据等级数字直接推导升级路线"],
                "acceptance_criteria": ["目标生态有已审核规则", "资金、装备、宝宝、修炼前置条件已核验"],
            },
        ]
        signature = _hash(
            {
                "memory": [selected.get("memory_id"), selected.get("updated_at")],
                "route": route.get("source_signature"),
                "stages": stages,
            }
        )
        payload = {
            "group_id": int(group_id),
            "memory_id": int(selected.get("memory_id") or 0),
            "goal_title": str(selected.get("title") or "长期目标"),
            "goal_content": goal_text,
            "source_signature": signature,
            "stages": stages,
            "recommended_route": str(route.get("target_label") or route.get("current_stage") or "待复核"),
        }
        saved = self.repository.save_strategic_goal_plan(payload) if persist else payload
        return {
            **saved,
            "version": "STRATEGIC_GOAL_PLANNING_V1",
            "status": str(saved.get("status") or "DRAFT"),
            "source_goal_confirmed": True,
            "stage_is_daily_task": False,
            "facts_mutated": False,
        }


class DecisionResultValidationService:
    """Links advice, execution and confirmed result to existing V8/V7 learning."""

    def __init__(self, repository, quality_service, error_learning_service=None) -> None:
        self.repository = repository
        self.quality_service = quality_service
        self.error_learning_service = error_learning_service

    def create_recommendation(
        self, group_id: int, *, recommendation: str, source: str,
        source_ref_id: str = "", evidence: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        outcome = self.quality_service.create_pending(
            int(group_id), recommendation=recommendation, source=source,
            source_ref_id=source_ref_id, evidence=evidence,
        )
        event = self.repository.append_decision_validation_event(
            {
                "decision_outcome_id": int(outcome["decision_outcome_id"]),
                "group_id": int(group_id),
                "event_type": "RECOMMENDATION_CREATED",
                "event_payload": {"recommendation": recommendation, "evidence": list(evidence)},
                "source": source,
            }
        )
        return {"outcome": outcome, "event": event, "requires_result_confirmation": True}

    def record_execution(
        self, decision_outcome_id: int, *, group_id: int,
        user_execution: str, evidence: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        return self.repository.append_decision_validation_event(
            {
                "decision_outcome_id": int(decision_outcome_id),
                "group_id": int(group_id),
                "event_type": "EXECUTION_RECORDED",
                "event_payload": {
                    "user_execution": _bounded(user_execution, 2000),
                    "evidence": list(evidence),
                },
                "source": "USER_CONFIRMED_EXECUTION",
            }
        )

    def confirm_result(
        self, decision_outcome_id: int, *, group_id: int, user_choice: str,
        actual_result: str, rating: str, question: str = "",
    ) -> dict[str, Any]:
        outcome = self.quality_service.confirm_result(
            int(decision_outcome_id), user_choice=user_choice,
            final_result=actual_result, rating=rating,
        )
        result_event = self.repository.append_decision_validation_event(
            {
                "decision_outcome_id": int(decision_outcome_id),
                "group_id": int(group_id),
                "event_type": "RESULT_CONFIRMED",
                "event_payload": {"actual_result": actual_result, "user_choice": user_choice},
                "source": "USER_CONFIRMED_RESULT",
            }
        )
        evaluation_event = self.repository.append_decision_validation_event(
            {
                "decision_outcome_id": int(decision_outcome_id),
                "group_id": int(group_id),
                "event_type": "EVALUATED",
                "event_payload": {"quality_rating": str(rating).upper()},
                "source": "DECISION_QUALITY_ASSESSMENT",
            }
        )
        error_candidate = None
        if str(rating).upper() == "ERROR" and self.error_learning_service is not None:
            error_candidate = self.error_learning_service.create_candidate(
                group_id=int(group_id),
                question=question or str(outcome.get("recommendation") or "顾问建议"),
                original_answer=str(outcome.get("recommendation") or ""),
                user_correction=actual_result,
                final_result=actual_result,
                error_category="DECISION_RESULT_ERROR",
                source_signature=_hash(outcome),
            )
            self.repository.append_decision_validation_event(
                {
                    "decision_outcome_id": int(decision_outcome_id),
                    "group_id": int(group_id),
                    "event_type": "ERROR_CANDIDATE_CREATED",
                    "event_payload": {
                        "error_case_id": (error_candidate.get("candidate") or {}).get("error_case_id"),
                        "requires_confirmation": True,
                    },
                    "source": "V7_ERROR_LEARNING_REUSED",
                }
            )
        return {
            "outcome": outcome,
            "result_event": result_event,
            "evaluation_event": evaluation_event,
            "error_candidate": error_candidate,
            "error_candidate_auto_confirmed": False,
            "facts_mutated": False,
        }

    def summary(self, group_id: int) -> dict[str, Any]:
        outcomes = self.repository.list_advisor_decision_outcomes(
            int(group_id), confirmed_only=True, limit=1000
        )
        distribution = Counter(str(row.get("quality_rating") or "UNRATED") for row in outcomes)
        return {
            "version": "DECISION_RESULT_VALIDATION_LOOP_V1",
            "confirmed_count": len(outcomes),
            "success_cases": [row for row in outcomes if row.get("quality_rating") == "CORRECT"][:12],
            "general_cases": [row for row in outcomes if row.get("quality_rating") == "GENERAL"][:12],
            "failure_cases": [row for row in outcomes if row.get("quality_rating") == "ERROR"][:12],
            "distribution": dict(distribution),
            "only_confirmed_results_affect_learning": True,
        }


class TeamStrategyCenterService:
    ROUTE_LABELS = {
        "KEEP_109": "保持109并完善当前生态",
        "UPGRADE_129": "准备升级129",
        "INVEST_GROWTH": "围绕最大短板分期投入",
        "YIELD_ROUTE": "收益与现金流优先",
    }

    def __init__(self, repository, advisor_context_service, team_operations_service, operations_service) -> None:
        self.repository = repository
        self.advisor_context_service = advisor_context_service
        self.team_operations_service = team_operations_service
        self.operations_service = operations_service

    def build(
        self, group_id: int, *, question: str = "比较五开长期路线",
        context: Mapping[str, Any] | None = None, persist: bool = True,
        force: bool = False,
    ) -> dict[str, Any]:
        context = dict(
            context or self.advisor_context_service.build(
                int(group_id), question=question, route_type="TEAM_ANALYSIS", force=force
            )
        )
        route = self.team_operations_service.build(
            int(group_id), force=force, context=context
        )
        operations = self.operations_service.build(int(group_id))
        efficiency = dict(context.get("five_account_efficiency") or {})
        gaps = list(efficiency.get("gaps") or [])
        target_level = _number(route.get("target_level"))
        source_documents = list(route.get("source_documents") or [])
        has_129_evidence = bool(target_level == 129 and source_documents)
        has_operations = int(operations.get("verified_record_count") or 0) > 0
        facts = {
            "current_stage": context.get("current_growth_stage"),
            "current_team_level": route.get("current_team_level"),
            "maximum_shortfall": context.get("maximum_shortfall"),
            "efficiency_score": efficiency.get("score"),
            "gap_count": len(gaps),
            "confirmed_operating_days": operations.get("verified_record_count"),
            "target_level_evidence": source_documents[:8],
        }
        options = [
            {
                "route_code": "KEEP_109", "route": self.ROUTE_LABELS["KEEP_109"],
                "eligible": True, "cost": "按已确认短板分期投入，不给无依据总额",
                "benefit": "先提高当前109五开稳定性与资料可判断性",
                "risk": "短期不会获得跨等级玩法变化",
                "preconditions": ["继续使用109已审核攻略", "优先处理最大短板"],
            },
            {
                "route_code": "UPGRADE_129", "route": self.ROUTE_LABELS["UPGRADE_129"],
                "eligible": has_129_evidence and len(gaps) == 0,
                "cost": "缺少完整升级预算时不计算",
                "benefit": "仅在129生态规则和账号前置条件都确认后评估",
                "risk": "当前短板、装备、宝宝和修炼未完成时可能放大投入",
                "preconditions": ["有129已审核规则", "当前生态关键缺口清零", "资金策略明确"],
            },
            {
                "route_code": "INVEST_GROWTH", "route": self.ROUTE_LABELS["INVEST_GROWTH"],
                "eligible": bool(context.get("maximum_shortfall")),
                "cost": "按单项确认预算分期执行",
                "benefit": f"直接处理：{context.get('maximum_shortfall') or '待确认最大短板'}",
                "risk": "缺公式或价格样本时只能给顺序，不能保证收益率",
                "preconditions": ["短板有事实依据", "保留运营资金"],
            },
            {
                "route_code": "YIELD_ROUTE", "route": self.ROUTE_LABELS["YIELD_ROUTE"],
                "eligible": has_operations,
                "cost": "以真实经营数据决定",
                "benefit": "优先提高单位时间净收益和现金流稳定性",
                "risk": "未记录收益、成本、资源消耗和时间时无法判断",
                "preconditions": ["至少一条完整经营记录", "不把未记录日期按0计算"],
            },
        ]
        if gaps or not has_129_evidence:
            recommended = "INVEST_GROWTH" if context.get("maximum_shortfall") else "KEEP_109"
        elif has_operations and _number(operations.get("latest_profit_game_coin_wan")) is not None:
            recommended = "YIELD_ROUTE"
        else:
            recommended = "KEEP_109"
        recommendation = {
            "route_code": recommended,
            "route": self.ROUTE_LABELS[recommended],
            "reason": (
                "当前仍有关键缺口或缺少129生态证据，先完善当前阶段更稳健。"
                if gaps or not has_129_evidence else
                "当前前置条件较完整，可按已确认经营数据继续比较收益路线。"
            ),
            "upgrade_129_recommended": recommended == "UPGRADE_129",
        }
        limitations = _dedupe(
            [
                *(("缺少129已审核前置规则",) if not has_129_evidence else ()),
                *(("存在未解决的账号能力或资料缺口",) if gaps else ()),
                *(("缺少完整经营数据，不能计算真实收益路线",) if not has_operations else ()),
            ]
        )
        signature = _hash({"facts": facts, "options": options, "route": route.get("source_signature")})
        payload = {
            "group_id": int(group_id), "question": question,
            "source_signature": signature, "facts": facts,
            "route_options": options, "recommendation": recommendation,
            "limitations": limitations,
        }
        saved = self.repository.save_strategy_comparison_run(payload) if persist else payload
        return {
            **saved,
            "version": "TEAM_STRATEGY_CENTER_V1",
            "calculation_policy": "只比较已知前置条件；未知成本和收益保持缺失",
            "facts_mutated": False,
        }


class SmartDecisionSimulatorV2:
    """One conservative interface for equipment/pet/cultivation/level scenarios."""

    SCENARIOS = {"EQUIPMENT", "PET", "CULTIVATION", "LEVEL"}

    def __init__(self, repository, advisor_context_service, investment_simulator_service) -> None:
        self.repository = repository
        self.advisor_context_service = advisor_context_service
        self.investment_simulator_service = investment_simulator_service

    def build(
        self, group_id: int, *, scenario_type: str, question: str = "",
        candidate: Mapping[str, Any] | None = None,
        context: Mapping[str, Any] | None = None, persist: bool = True,
        force: bool = False,
    ) -> dict[str, Any]:
        scenario = str(scenario_type or "").upper()
        if scenario not in self.SCENARIOS:
            raise ValueError("模拟类型只能是装备、宝宝、修炼或等级")
        context = dict(
            context or self.advisor_context_service.build(
                int(group_id), question=question or "比较经营决策",
                route_type="INVESTMENT_ANALYSIS", force=force,
            )
        )
        candidate = dict(candidate or {})
        base = self.investment_simulator_service.build(
            int(group_id), question=question or "比较投资方案", force=force,
            context=context,
        )
        cost = _number(candidate.get("cost_game_coin_wan") or base.get("budget_game_coin_wan"))
        has_formula = bool(candidate.get("formula_id") or candidate.get("calculation_source"))
        facts = {
            "scenario_type": scenario,
            "current_stage": context.get("current_growth_stage"),
            "maximum_shortfall": context.get("maximum_shortfall"),
            "candidate": candidate,
            "confirmed_cost_game_coin_wan": cost,
            "formula_available": has_formula,
            "source_signature": context.get("source_signature"),
        }
        calculations = {
            "cost_game_coin_wan": cost,
            "short_term_numeric_return": candidate.get("short_term_return") if has_formula else None,
            "long_term_numeric_return": candidate.get("long_term_return") if has_formula else None,
            "calculation_status": "CALCULATED" if has_formula else "FORMULA_OR_INPUT_MISSING",
            "basis": candidate.get("calculation_source") or "缺少已审核公式时不计算精确回报",
        }
        scenario_labels = {
            "EQUIPMENT": "装备",
            "PET": "宝宝",
            "CULTIVATION": "修炼",
            "LEVEL": "等级路线",
        }
        related = scenario_labels[scenario] in str(context.get("maximum_shortfall") or "")
        predictions = {
            "short_term": (
                "可能直接改善当前最大短板" if related else "需要与当前最大短板比较后再决定"
            ),
            "long_term": (
                "若与长期目标一致且实际结果通过复盘，才继续扩大投入"
            ),
            "guaranteed": False,
        }
        risks = _dedupe(
            [
                "价格、账号事实或目标变化会使模拟失效",
                "缺少已审核公式时不能把定性判断写成精确收益率",
                "等级路线必须有对应生态攻略，禁止按数字自动推理",
            ]
        )
        recommendation = {
            "decision": "CONSIDER" if related and cost is not None else "HOLD_FOR_EVIDENCE",
            "reason": (
                "候选方向与当前最大短板一致，可在保留运营资金后比较。"
                if related and cost is not None else
                "成本、公式或与当前短板的关系尚未完整，先补证据。"
            ),
            "recommended_order": list(base.get("recommended_order") or []),
        }
        signature = _hash(
            {"facts": facts, "calculations": calculations, "predictions": predictions}
        )
        payload = {
            "group_id": int(group_id), "scenario_type": scenario,
            "question": question, "source_signature": signature,
            "facts": facts, "calculations": calculations,
            "predictions": predictions, "risks": risks,
            "recommendation": recommendation,
        }
        saved = self.repository.save_decision_simulation_run(payload) if persist else payload
        return {
            **saved,
            "version": "SMART_DECISION_SIMULATOR_V2",
            "layers_separated": ["facts", "calculations", "predictions"],
            "facts_mutated": False,
        }


class PersonalStrategyAdvisorService:
    def __init__(self, memory_service, goal_service, strategy_service, operations_archive_service) -> None:
        self.memory_service = memory_service
        self.goal_service = goal_service
        self.strategy_service = strategy_service
        self.operations_archive_service = operations_archive_service

    def build(
        self, group_id: int, *, context: Mapping[str, Any],
        goal_plan: Mapping[str, Any], strategy: Mapping[str, Any],
        memory: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        memory = dict(memory or self.memory_service.build(int(group_id)))
        archive = self.operations_archive_service.build(
            int(group_id), context=context, memory=memory
        )
        confirmed = dict(memory.get("confirmed_context") or {})
        preferences = list(confirmed.get("preferences") or [])
        return {
            "version": "PERSONAL_STRATEGY_ADVISOR_V1",
            "current_goal": archive.get("current_goal"),
            "current_stage": context.get("current_growth_stage"),
            "fund_strategy": archive.get("fund_strategy"),
            "risk_preferences": [
                row for row in preferences
                if "RISK" in str(row.get("category") or "").upper()
                or any(token in str(row.get("preference") or "") for token in ("稳健", "风险", "性价比"))
            ][:6],
            "confirmed_preference_count": len(preferences),
            "goal_plan_status": goal_plan.get("status"),
            "recommended_route": (strategy.get("recommendation") or {}).get("route"),
            "advice": (
                "按已确认目标和风险偏好排序；先验证小额或低风险方案，实际结果通过后再扩大投入。"
            ),
            "memory_policy": "只有已确认长期记忆影响排序；候选、撤销和删除内容不参与",
            "facts_mutated": False,
        }


class ProactiveProblemDiscoveryV2:
    def __init__(self, repository, data_completion_service) -> None:
        self.repository = repository
        self.data_completion_service = data_completion_service

    def build(
        self, group_id: int, *, context: Mapping[str, Any],
        operations: Mapping[str, Any], goal_plan: Mapping[str, Any],
        persist: bool = True,
    ) -> dict[str, Any]:
        completion = self.data_completion_service.build(int(group_id))
        signature = _hash(
            {
                "context": context.get("source_signature"),
                "operations": [row.get("operating_metric_id") for row in operations.get("recent_metrics") or []],
                "goal_plan": goal_plan.get("source_signature"),
                "completion": [row.get("account_id") for row in completion.get("reminders") or []],
            }
        )
        findings: list[dict[str, Any]] = []
        reminders = list(completion.get("reminders") or [])
        if reminders:
            account_details = []
            for reminder in reminders[:6]:
                account_label = str(
                    reminder.get("account")
                    or f"{reminder.get('slot_no') or '?'}号账号"
                )
                missing = "、".join(
                    str(value) for value in reminder.get("minimum_inputs") or reminder.get("missing") or []
                ) or "尚未列出具体资料"
                account_details.append(f"{account_label}缺少：{missing}")
            findings.append(
                {
                    "issue_type": "DATA_GAP", "severity": "A",
                    "title": "账号还有重要资料没补齐，会影响建议准确性",
                    "cause": "；".join(account_details),
                    "advice": "先补上面点名的最少必要资料；补充后重新分析，不根据门派或等级猜数值。",
                    "evidence": reminders[:5], "source_signature": signature,
                }
            )
        recent_changes = dict(context.get("recent_changes") or {})
        if not recent_changes.get("fact_updates") and not operations.get("verified_record_count"):
            findings.append(
                {
                    "issue_type": "STAGNATION", "severity": "B",
                    "title": "成长或记录可能停滞",
                    "cause": "近期没有确认事实变化，也没有真实经营记录；只能确认记录不足，不能断言账号没有成长。",
                    "advice": "补一条真实变化或经营记录后再判断停滞原因。",
                    "evidence": [], "source_signature": signature,
                }
            )
        warehouse = dict((context.get("investment_analysis") or {}).get("warehouse_assets") or {})
        idle_count = int(warehouse.get("idle_count") or warehouse.get("asset_count") or warehouse.get("count") or 0)
        if idle_count > 0:
            findings.append(
                {
                    "issue_type": "WASTE", "severity": "B",
                    "title": "仓库或闲置资源需要复核",
                    "cause": f"摘要显示{idle_count}项仓库或闲置资源。",
                    "advice": "先检查角色兼容和跨号提升，无适配对象再考虑出售。",
                    "evidence": [{"idle_count": idle_count}], "source_signature": signature,
                }
            )
        profit = _number(operations.get("latest_profit_game_coin_wan"))
        if profit is not None and profit < 0:
            findings.append(
                {
                    "issue_type": "INVESTMENT_RISK", "severity": "S",
                    "title": "已确认经营结果为负",
                    "cause": f"最近完整记录的净结果为{profit}万游戏币。",
                    "advice": "暂停非必要投入，核对成本和资源消耗，并保留运营资金。",
                    "evidence": [operations.get("latest_verified_record") or {}],
                    "source_signature": signature,
                }
            )
        if goal_plan.get("status") == "WAITING_CONFIRMED_GOAL":
            findings.append(
                {
                    "issue_type": "OMISSION", "severity": "B",
                    "title": "长期目标尚未确认",
                    "cause": "没有已确认长期目标，顾问只能按当前短板排序。",
                    "advice": "如需长期路线，请先确认目标；不确认也不会阻止普通账号分析。",
                    "evidence": [], "source_signature": signature,
                }
            )
        saved = self.repository.save_proactive_issue_findings(int(group_id), findings) if persist else findings
        active = self.repository.list_proactive_issue_findings(
            int(group_id), statuses=("ACTIVE", "ACKNOWLEDGED"), limit=100
        ) if persist else findings
        return {
            "version": "PROACTIVE_PROBLEM_DISCOVERY_V2",
            "detected": findings,
            "active": active,
            "count": len(active),
            "automatic_game_action": False,
            "facts_mutated": False,
        }


class OfflineCapabilityService:
    def __init__(self, repository, operations_service, quality_service) -> None:
        self.repository = repository
        self.operations_service = operations_service
        self.quality_service = quality_service

    def build(self, group_id: int) -> dict[str, Any]:
        operations = self.operations_service.build(int(group_id))
        decisions = self.quality_service.summary(int(group_id))
        reviews = self.repository.list_advisor_reviews(int(group_id), limit=12)
        strategies = self.repository.list_strategy_comparison_runs(int(group_id), limit=12)
        return {
            "version": "OFFLINE_CAPABILITY_ENHANCEMENT_V1",
            "available_without_external_model": {
                "history_query": True,
                "operating_data_analysis": True,
                "report_viewing": True,
                "basic_rule_judgement": True,
                "account_fact_update": False,
            },
            "history": {
                "operating_records": operations.get("verified_record_count"),
                "confirmed_decisions": decisions.get("confirmed_count"),
                "review_count": len(reviews),
                "strategy_comparison_count": len(strategies),
            },
            "fallback_message": (
                "外部模型不可用时仍可查看历史、经营数据、复盘和已保存规则判断；"
                "不会伪装成在线模型分析。"
            ),
            "external_model_called": False,
            "facts_mutated": False,
        }


class AdvisorTeamCollaborationV9:
    """Adds an explicit risk advisor and conflict check to the V8 team."""

    def __init__(self, repository, v8_team_service) -> None:
        self.repository = repository
        self.v8_team_service = v8_team_service

    def build(
        self, group_id: int, *, question: str, context: Mapping[str, Any],
        prediction: Mapping[str, Any], operations: Mapping[str, Any],
        memory: Mapping[str, Any], risks: Mapping[str, Any],
        strategy: Mapping[str, Any], problems: Mapping[str, Any],
        persist: bool = True,
    ) -> dict[str, Any]:
        base = self.v8_team_service.build(
            int(group_id), question=question, context=context, prediction=prediction,
            operations=operations, memory=memory, risks=risks,
            route_type="V9_DECISION_HUB", persist=False,
        )
        specialists = dict(base.get("specialist_outputs") or {})
        specialists["risk_advisor"] = {
            "role": "风险顾问",
            "active_risks": [
                {"title": row.get("title"), "severity": row.get("severity"), "advice": row.get("advice")}
                for row in (problems.get("active") or [])[:6]
            ],
            "principle": "不把预测写成事实；负现金流、缺来源或跨阶段条件不足时优先阻止冲动投入",
        }
        recommendation = dict(strategy.get("recommendation") or {})
        conflicts: list[dict[str, Any]] = []
        if recommendation.get("route_code") == "UPGRADE_129" and any(
            row.get("issue_type") in {"DATA_GAP", "INVESTMENT_RISK"}
            for row in problems.get("active") or []
        ):
            conflicts.append(
                {
                    "topic": "升级路线",
                    "strategy_view": "满足路线条件后可考虑升级",
                    "risk_view": "当前数据或资金风险未解决",
                    "resolution": "暂缓升级，先解决风险并重新复核",
                }
            )
        chief = dict(base.get("display_output") or {})
        chief["recommended_route"] = recommendation.get("route")
        chief["route_reason"] = recommendation.get("reason")
        chief["active_problem_count"] = problems.get("count")
        chief["conflict_resolution"] = conflicts
        chief["single_final_output"] = True
        cross_check = {
            **dict(base.get("cross_check") or {}),
            "specialist_count": 5,
            "conflicts": conflicts,
            "risk_advisor_included": True,
            "single_final_output": True,
        }
        signature = _hash(
            {"context": context.get("source_signature"), "strategy": strategy.get("source_signature"), "problems": problems.get("count")}
        )
        payload = {
            "group_id": int(group_id), "question": question,
            "route_type": "V9_DECISION_HUB", "source_signature": signature,
            "specialist_outputs": specialists, "cross_check": cross_check,
            "chief_summary": chief,
        }
        saved = self.repository.save_advisor_collaboration_run(payload) if persist else payload
        return {
            **saved,
            "version": "AI_ADVISOR_TEAM_COLLABORATION_V2",
            "advisor_roles": ["五开顾问", "投资顾问", "数据分析师", "风险顾问", "总顾问"],
            "display_output": chief,
            "specialist_output_visible_to_user": False,
            "facts_mutated": False,
        }


class ProjectAutoMaintenanceCenter:
    def __init__(self, repository, project_health_service, project_root: Path) -> None:
        self.repository = repository
        self.project_health_service = project_health_service
        self.project_root = Path(project_root).resolve()

    def build(self, environment: str, *, persist: bool = True) -> dict[str, Any]:
        if self.project_health_service is None:
            base = {
                "database_integrity_ok": False,
                "database_count": 0,
                "backup": {},
                "governance_files": {},
                "project_version": "未接入环境管理器",
            }
        else:
            base = self.project_health_service.build(environment)
        state_path = self.project_root / "PROJECT_STATE.json"
        state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
        latest_test = dict(state.get("latest_verified_test") or {})
        governance = dict(base.get("governance_files") or {})
        backup = dict(base.get("backup") or {})
        checks = {
            "database": bool(base.get("database_integrity_ok")) and int(base.get("database_count") or 0) == 9,
            "version": bool((state.get("product") or {}).get("release_line")),
            "backup": bool(
                backup.get("ok") or backup.get("latest_backup")
                or backup.get("backup_path") or backup.get("latest_database_backup")
            ),
            "tests": int(latest_test.get("failed") or 0) == 0 and bool(latest_test.get("suite")),
            "governance": bool(governance) and all(bool(value) for value in governance.values()),
        }
        score = round(sum(20 for value in checks.values() if value), 1)
        grade = "优" if score >= 90 else "良" if score >= 75 else "中" if score >= 60 else "差"
        recommendations = []
        labels = {
            "database": "检查并修复数据库完整性",
            "version": "同步项目版本状态",
            "backup": "创建正式9库备份",
            "tests": "执行完整回归并更新测试记录",
            "governance": "补齐治理文件",
        }
        for key, value in checks.items():
            if not value:
                recommendations.append(labels[key])
        signature = _hash({"checks": checks, "state": state.get("updated_at"), "backup": backup})
        payload = {
            "environment": environment,
            "source_signature": signature,
            "health_score": score,
            "health_grade": grade,
            "checks": {**checks, "base": base, "latest_verified_test": latest_test},
            "recommendations": recommendations,
        }
        saved = self.repository.save_project_health_snapshot(payload) if persist else payload
        return {
            **saved,
            "version": "PROJECT_AUTO_MAINTENANCE_CENTER_V1",
            "read_only_checks": True,
            "automatic_restore": False,
            "automatic_delete": False,
        }


class V9DecisionHubOrchestrator:
    def __init__(
        self, *, advisor_context_service, memory_service, prediction_service,
        operations_service: RealOperationsDataCenterV9,
        goal_service: StrategicGoalPlanningService,
        validation_service: DecisionResultValidationService,
        strategy_service: TeamStrategyCenterService,
        simulator_service: SmartDecisionSimulatorV2,
        personal_strategy_service: PersonalStrategyAdvisorService,
        problem_service: ProactiveProblemDiscoveryV2,
        offline_service: OfflineCapabilityService,
        team_service: AdvisorTeamCollaborationV9,
        project_maintenance_service: ProjectAutoMaintenanceCenter,
        v8_risk_service, environment: str,
    ) -> None:
        self.advisor_context_service = advisor_context_service
        self.memory_service = memory_service
        self.prediction_service = prediction_service
        self.operations_service = operations_service
        self.goal_service = goal_service
        self.validation_service = validation_service
        self.strategy_service = strategy_service
        self.simulator_service = simulator_service
        self.personal_strategy_service = personal_strategy_service
        self.problem_service = problem_service
        self.offline_service = offline_service
        self.team_service = team_service
        self.project_maintenance_service = project_maintenance_service
        self.v8_risk_service = v8_risk_service
        self.environment = environment

    def build(
        self, group_id: int, *, question: str = "生成智能经营决策摘要",
        persist: bool = True, force: bool = False,
    ) -> dict[str, Any]:
        group_id = int(group_id)
        context = self.advisor_context_service.build(
            group_id, question=question, route_type="TEAM_ANALYSIS", force=force
        )
        memory = self.memory_service.build(group_id)
        operations = self.operations_service.build(group_id)
        goal_plan = self.goal_service.build(
            group_id, persist=persist, force=force, context=context
        )
        strategy = self.strategy_service.build(
            group_id, question=question, context=context, persist=persist, force=force
        )
        simulation = self.simulator_service.build(
            group_id, scenario_type="CULTIVATION", question=question,
            context=context, persist=persist, force=force,
        )
        predictions = self.prediction_service.build(
            group_id, context=context, persist=persist, force=force
        )
        v8_risks = self.v8_risk_service.build(
            group_id, context=context, operations=operations, persist=persist
        )
        problems = self.problem_service.build(
            group_id, context=context, operations=operations,
            goal_plan=goal_plan, persist=persist,
        )
        personal = self.personal_strategy_service.build(
            group_id, context=context, goal_plan=goal_plan, strategy=strategy,
            memory=memory,
        )
        team = self.team_service.build(
            group_id, question=question, context=context, prediction=predictions,
            operations=operations, memory=memory, risks=v8_risks,
            strategy=strategy, problems=problems, persist=persist,
        )
        offline = self.offline_service.build(group_id)
        maintenance = self.project_maintenance_service.build(
            self.environment, persist=persist
        )
        return {
            "version": V9_DECISION_HUB_VERSION,
            "generated_at": _now(),
            "real_operations_data": operations,
            "strategic_goal_plan": goal_plan,
            "decision_validation": self.validation_service.summary(group_id),
            "team_strategy_center": strategy,
            "decision_simulator": simulation,
            "personal_strategy_advisor": personal,
            "proactive_problem_discovery": problems,
            "offline_capabilities": offline,
            "advisor_team": team,
            "project_maintenance": maintenance,
            "module_count": 10,
            "safety": {
                "analysis_database_only": True,
                "account_facts_mutated": False,
                "asset_ids_mutated": False,
                "investment_records_mutated": False,
                "automatic_trade": False,
                "confirmed_memory_only": True,
                "prediction_is_fact": False,
            },
        }


def format_v9_decision_hub(payload: Mapping[str, Any]) -> str:
    team = dict((payload.get("advisor_team") or {}).get("display_output") or {})
    strategy = dict(payload.get("team_strategy_center") or {})
    recommendation = dict(strategy.get("recommendation") or {})
    operations = dict(payload.get("real_operations_data") or {})
    problems = list((payload.get("proactive_problem_discovery") or {}).get("active") or [])
    lines = [
        "【总顾问结论】",
        str(team.get("conclusion") or "已读取当前事实，等待形成结论。"),
        "",
        "【推荐经营路线】",
        str(recommendation.get("route") or "待确认"),
        str(recommendation.get("reason") or ""),
        "",
        "【真实经营数据】",
    ]
    if operations.get("verified_record_count"):
        lines.extend(
            [
                f"已确认记录：{operations.get('verified_record_count')}天",
                f"最近净结果：{operations.get('latest_profit_game_coin_wan')}万游戏币",
                f"单位时间净结果：{operations.get('profit_per_hour_game_coin_wan')}万游戏币/小时",
                f"趋势：{(operations.get('trend') or {}).get('direction')}",
            ]
        )
    else:
        lines.append("尚无完整经营记录；不会根据账号配置猜测收益。")
    lines.extend(["", "【主动发现的问题】"])
    if problems:
        for index, row in enumerate(problems[:5], 1):
            lines.append(
                f"{index}. {row.get('title')}｜原因：{row.get('cause')}｜建议：{row.get('advice')}"
            )
    else:
        lines.append("本次未发现有证据支持的新问题。")
    lines.extend(
        [
            "", "【短期执行顺序】",
            *[
                f"{row.get('priority')}. {row.get('project')}｜{row.get('reason')}"
                for row in team.get("recommended_plans") or []
            ],
            "", "【风险提醒】",
            *[f"- {value}" for value in team.get("risk_reminders") or []],
            "", "【数据边界】",
            "经营数字只使用用户确认记录；预测不是事实；本分析不修改账号、资产或投资。",
        ]
    )
    return "\n".join(str(value) for value in lines if value is not None)


def format_v9_goal_plan(payload: Mapping[str, Any]) -> str:
    if payload.get("status") == "WAITING_CONFIRMED_GOAL":
        return str(payload.get("message") or "尚无已确认长期目标。")
    lines = [
        "【已确认目标】",
        str(payload.get("goal_title") or "长期目标"),
        str(payload.get("goal_content") or ""),
        "",
        "【1/3/6个月阶段】",
    ]
    for stage in payload.get("stages") or []:
        lines.append(f"{stage.get('horizon_months')}个月｜{stage.get('stage')}")
        for action in stage.get("actions") or []:
            lines.append(f"  - {action}")
        lines.append(f"  预算：{stage.get('budget_status')}")
        lines.append("  验收：" + "；".join(stage.get("acceptance_criteria") or []))
        lines.append("  风险：" + "；".join(stage.get("risks") or []))
    lines.extend(["", "阶段规划不是每日任务；预算缺失时不会猜金额。"])
    return "\n".join(lines)


def format_v9_project_health(payload: Mapping[str, Any]) -> str:
    checks = dict(payload.get("checks") or {})
    recommendations = list(payload.get("recommendations") or [])
    labels = {
        "database": "数据库",
        "version": "版本状态",
        "backup": "备份",
        "tests": "测试记录",
        "governance": "治理文件",
    }
    lines = [
        "【项目健康】",
        f"评分：{payload.get('health_score')}｜等级：{payload.get('health_grade')}",
        "",
        "【检查项】",
    ]
    for key, label in labels.items():
        lines.append(f"- {label}：{'正常' if checks.get(key) else '需要处理'}")
    lines.extend(["", "【维护建议】"])
    lines.extend([f"- {value}" for value in recommendations] or ["- 当前没有自动维护建议"])
    lines.extend(["", "本中心只读检查，不自动恢复、不删除数据。"])
    return "\n".join(lines)
