from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Sequence


V8_ADVISOR_VERSION = "V8_INTELLIGENT_OPERATIONS_1"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _bounded(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _dedupe(values: Sequence[Any], limit: int = 12) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _bounded(value, 500)
        if text and text not in seen:
            seen.add(text)
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _local_date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:10]
    if parsed.tzinfo is None:
        return parsed.date().isoformat()
    return parsed.astimezone().date().isoformat()


MEMORY_CATEGORY_LABELS = {
    "FIXED_PREFERENCE": "固定偏好/规则",
    "HISTORICAL_DECISION": "历史决策",
    "AI_CORRECTION": "AI纠错规则",
    "LONG_TERM_GOAL": "长期目标",
}


def _memory_content_text(row: Mapping[str, Any]) -> str:
    content = dict(row.get("content") or {})
    for key in ("text", "rule", "preference", "goal", "decision", "correction"):
        if content.get(key):
            return _bounded(content.get(key), 500)
    return _bounded(row.get("preference") or row.get("title") or content, 500)


class LongTermMemoryCenterService:
    """Unified view over existing memory sources plus explicit V8 candidates.

    Existing profiles, decisions and error cases remain authoritative in their
    original tables.  The V8 registry stores only explicit source-linked
    candidates and long-term goals, so this is an index/control layer rather
    than a second chat or user-profile system.
    """

    def __init__(self, analysis_repository, behavior_profile_service) -> None:
        self.repository = analysis_repository
        self.behavior_profile_service = behavior_profile_service
        self._on_change = None

    def set_change_callback(self, callback) -> None:
        self._on_change = callback

    def _changed(self, group_id: int) -> None:
        if callable(self._on_change):
            self._on_change(int(group_id))

    def create_candidate(
        self,
        group_id: int,
        *,
        category: str,
        title: str,
        content: Mapping[str, Any],
        source_type: str = "USER_CONFIRMED_INPUT",
        source_ref_id: str = "",
        confidence: float = 1.0,
        note: str = "用户提交长期记忆候选",
    ) -> dict[str, Any]:
        signature = _hash(
            {
                "group_id": int(group_id), "category": str(category).upper(),
                "title": title, "content": dict(content), "source_type": source_type,
                "source_ref_id": source_ref_id,
            }
        )
        row = self.repository.create_long_term_memory_candidate(
            {
                "group_id": int(group_id), "memory_category": str(category).upper(),
                "title": title, "content": dict(content), "source_type": source_type,
                "source_ref_id": source_ref_id, "source_signature": signature,
                "confidence": confidence, "note": note,
            }
        )
        self._changed(int(group_id))
        return {**row, "requires_confirmation": row.get("status") == "CANDIDATE"}

    @staticmethod
    def classify_natural_memory(text: str) -> dict[str, Any]:
        """Classify one natural-language requirement without calling a model."""
        clean = " ".join(str(text or "").split()).strip()
        if not clean:
            raise ValueError("请输入要记住的要求、规则、决定或长期目标")
        scores = {
            "LONG_TERM_GOAL": sum(token in clean for token in (
                "长期目标", "目标", "以后要", "准备升级", "计划", "阶段目标",
            )),
            "AI_CORRECTION": sum(token in clean for token in (
                "回答错误", "说错", "纠正", "不要再", "不能再", "回答时必须",
                "资料不足不能", "不要重复", "必须标注账号",
            )),
            "HISTORICAL_DECISION": sum(token in clean for token in (
                "我决定", "已经决定", "已执行", "暂缓", "拒绝", "选择方案",
                "不买", "已经买", "已经卖",
            )),
            "FIXED_PREFERENCE": sum(token in clean for token in (
                "我希望", "我要求", "以后", "必须", "不要", "禁止", "优先",
                "默认", "偏好", "回答", "建议", "记住", "详细", "简洁",
            )),
        }
        priority = ("AI_CORRECTION", "LONG_TERM_GOAL", "HISTORICAL_DECISION", "FIXED_PREFERENCE")
        category = max(priority, key=lambda key: (scores[key], -priority.index(key)))
        if scores[category] <= 0:
            category = "FIXED_PREFERENCE"
        title = clean[:34] + ("…" if len(clean) > 34 else "")
        return {
            "category": category,
            "category_label": MEMORY_CATEGORY_LABELS[category],
            "title": title,
            "content": {"text": clean, "classification": "NATURAL_LANGUAGE_RULE_V1"},
            "confidence": 0.95 if scores.get(category, 0) >= 2 else 0.8,
            "reason": f"根据语义识别为{MEMORY_CATEGORY_LABELS[category]}；保存后仍需用户确认",
        }

    def create_natural_candidate(
        self,
        group_id: int,
        text: str,
        *,
        source_ref_id: str = "",
        supersedes_memory_id: int | None = None,
    ) -> dict[str, Any]:
        parsed = self.classify_natural_memory(text)
        content = dict(parsed["content"])
        if supersedes_memory_id is not None:
            content["supersedes_memory_id"] = int(supersedes_memory_id)
        row = self.create_candidate(
            int(group_id),
            category=str(parsed["category"]),
            title=str(parsed["title"]),
            content=content,
            source_type="USER_UI_NATURAL_LANGUAGE",
            source_ref_id=source_ref_id or f"memory-natural-{_now()}",
            confidence=float(parsed["confidence"]),
            note=(
                f"自然语言自动分类：{parsed['reason']}"
                + (f"；修改自memory_id:{supersedes_memory_id}" if supersedes_memory_id else "")
            ),
        )
        return {**row, "classification": parsed}

    def confirm(self, memory_id: int, *, note: str = "用户明确确认长期记忆") -> dict[str, Any]:
        row = self.repository.transition_long_term_memory(memory_id, "CONFIRM", note=note)
        supersedes = (row.get("content") or {}).get("supersedes_memory_id")
        if supersedes not in (None, "", int(memory_id)):
            previous = self.repository.get_long_term_memory(int(supersedes))
            if previous and previous.get("status") == "CONFIRMED":
                self.repository.transition_long_term_memory(
                    int(supersedes), "REVOKE",
                    note=f"由确认后的修改候选memory_id:{memory_id}替代",
                )
        self._changed(int(row["group_id"]))
        return row

    def revoke(self, memory_id: int, *, note: str = "用户撤销长期记忆") -> dict[str, Any]:
        row = self.repository.transition_long_term_memory(memory_id, "REVOKE", note=note)
        self._changed(int(row["group_id"]))
        return row

    def delete(self, memory_id: int, *, note: str = "用户逻辑删除长期记忆") -> dict[str, Any]:
        row = self.repository.transition_long_term_memory(memory_id, "DELETE", note=note)
        self._changed(int(row["group_id"]))
        return row

    def _source_signature(self, group_id: int) -> str:
        profiles = self.repository.list_user_behavior_profiles(int(group_id))
        decisions = self.repository.list_user_decisions(int(group_id), limit=500)
        errors = self.repository.list_ai_error_cases(int(group_id), limit=500)
        registry = self.repository.list_long_term_memories(int(group_id), limit=1000)
        legacy = (
            self.repository.list_ai_long_term_memory_entries(int(group_id))
            if hasattr(self.repository, "list_ai_long_term_memory_entries") else []
        )
        return _hash(
            {
                "profiles": [
                    (row.get("profile_id"), row.get("status"), row.get("updated_time"))
                    for row in profiles
                ],
                "decisions": [row.get("user_decision_id") for row in decisions],
                "errors": [
                    (row.get("error_case_id"), row.get("status"), row.get("updated_at"))
                    for row in errors
                ],
                "registry": [
                    (row.get("memory_id"), row.get("status"), row.get("updated_at"))
                    for row in registry
                ],
                "legacy_rules": [
                    (row.get("memory_id"), row.get("version_no"), row.get("updated_at"))
                    for row in legacy
                ],
            }
        )

    @staticmethod
    def _legacy_rule_items(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Flatten confirmed original rule/goal objects into editable rows."""

        result: list[dict[str, Any]] = []
        labels = {
            "advisor_identity": "顾问身份",
            "analysis_goal": "分析目标",
            "funding_priority": "资金使用优先级",
            "investment_mode": "投入原则",
            "safety": "安全规则",
            "goal_meaning": "长期目标说明",
            "strategic_goal": "战略目标",
        }
        for row in rows:
            content = dict(row.get("content") or {})
            memory_type = str(row.get("memory_type") or "USER_RULES")
            for key, value in content.items():
                values = list(value) if isinstance(value, (list, tuple)) else [value]
                for index, item in enumerate(values, 1):
                    text = _bounded(item, 500)
                    if not text:
                        continue
                    title = labels.get(str(key), str(key))
                    if len(values) > 1:
                        title += str(index)
                    result.append(
                        {
                            "legacy_memory_id": int(row.get("memory_id") or 0),
                            "memory_key": row.get("memory_key"),
                            "memory_type": memory_type,
                            "title": title,
                            "content": text,
                            "status": "CONFIRMED_LEGACY",
                            "source_type": "AI_LONG_TERM_MEMORY",
                            "updated_at": row.get("updated_at"),
                        }
                    )
        return result

    def build(self, group_id: int) -> dict[str, Any]:
        group_id = int(group_id)
        active_profiles = self.behavior_profile_service.active_profiles(group_id)
        pending_profiles = self.repository.list_user_behavior_profiles(
            group_id, statuses=("PENDING",)
        )
        abandoned_profiles = self.repository.list_user_behavior_profiles(
            group_id, statuses=("REJECTED", "REVOKED", "EXPIRED")
        )
        decisions = self.repository.list_user_decisions(group_id, limit=200)
        confirmed_errors = self.repository.list_ai_error_cases(
            group_id, statuses=("CONFIRMED",), limit=100
        )
        pending_errors = self.repository.list_ai_error_cases(
            group_id, statuses=("PENDING",), limit=100
        )
        registry = self.repository.list_long_term_memories(group_id, limit=500)
        legacy_memory_rows = (
            self.repository.list_ai_long_term_memory_entries(group_id)
            if hasattr(self.repository, "list_ai_long_term_memory_entries") else []
        )
        legacy_rules = self._legacy_rule_items(legacy_memory_rows)
        confirmed = [row for row in registry if row.get("status") == "CONFIRMED"]
        candidates = [row for row in registry if row.get("status") == "CANDIDATE"]
        abandoned = [row for row in registry if row.get("status") == "ABANDONED"]
        goals = [
            row for row in confirmed if row.get("memory_category") == "LONG_TERM_GOAL"
        ]
        fixed = [
            row for row in confirmed if row.get("memory_category") == "FIXED_PREFERENCE"
        ]
        requirement_signals = (
            "我希望", "我要求", "以后", "必须", "不要", "禁止", "优先", "默认",
            "偏好", "请记住", "回答时", "建议时", "不能", "需要", "直接告诉",
        )
        chat_rows = (
            self.repository.list_group_chat_messages(group_id, roles=("user",), limit=1000)
            if hasattr(self.repository, "list_group_chat_messages") else []
        )
        requirement_history: list[dict[str, Any]] = []
        seen_requirements: set[str] = set()
        for row in chat_rows:
            content = " ".join(str(row.get("content") or "").split()).strip()
            if not content or not any(token in content for token in requirement_signals):
                continue
            signature = re.sub(r"[\s，。！？；、,.!?;]", "", content).casefold()
            if signature in seen_requirements:
                continue
            seen_requirements.add(signature)
            requirement_history.append(
                {
                    "message_id": int(row.get("message_id") or 0),
                    "content": _bounded(content, 500),
                    "question_type": row.get("question_type"),
                    "created_at": row.get("created_at"),
                    "status": "HISTORY_ONLY",
                    "source_type": "AI_CHAT_HISTORY",
                }
            )
            if len(requirement_history) >= 60:
                break
        return {
            "version": "LONG_TERM_MEMORY_CENTER_V1",
            "group_id": group_id,
            "source_signature": self._source_signature(group_id),
            "fixed_preferences": [*active_profiles, *fixed],
            "historical_decisions": decisions,
            "ai_corrections": confirmed_errors,
            "long_term_goals": goals,
            "system_user_rules": legacy_rules,
            "requirement_history": requirement_history,
            "candidates": {
                "registry": candidates,
                "behavior_profiles": pending_profiles,
                "ai_corrections": pending_errors,
                "count": len(candidates) + len(pending_profiles) + len(pending_errors),
            },
            "abandoned": {
                "registry": abandoned,
                "behavior_profiles": abandoned_profiles,
                "count": len(abandoned) + len(abandoned_profiles),
            },
            "confirmed_context": {
                "preferences": [
                    {
                        "category": row.get("category") or row.get("memory_category"),
                        "preference": row.get("preference")
                        or (row.get("content") or {}).get("preference")
                        or row.get("title"),
                        "confidence": row.get("effective_confidence") or row.get("confidence"),
                    }
                    for row in [*active_profiles, *fixed]
                ][:12],
                "recent_decisions": [
                    {
                        "recommendation": _bounded(row.get("recommendation"), 180),
                        "user_choice": row.get("user_choice"),
                        "reason": _bounded(row.get("reason"), 180),
                    }
                    for row in decisions[:12]
                ],
                "corrections": [
                    {
                        "question": _bounded(row.get("question"), 120),
                        "correction": _bounded(row.get("user_correction"), 220),
                        "final_result": _bounded(row.get("final_result"), 220),
                    }
                    for row in confirmed_errors[:8]
                ],
                "goals": [
                    {"title": row.get("title"), "content": row.get("content")}
                    for row in goals[:8]
                ],
            },
            "policy": {
                "candidate_does_not_influence_analysis": True,
                "automatic_permanent_save": False,
                "supports_confirm_revoke_delete": True,
                "facts_mutated": False,
                "chat_history_requires_confirmation": True,
            },
        }


class PredictionEngine:
    """Conservative scenario engine with explicit fact/calculation/prediction layers."""

    def __init__(self, analysis_repository, advisor_context_service) -> None:
        self.repository = analysis_repository
        self.advisor_context_service = advisor_context_service

    @staticmethod
    def _horizon_prediction(
        context: Mapping[str, Any], horizon: int
    ) -> dict[str, Any]:
        efficiency = dict(context.get("five_account_efficiency") or {})
        base_score = float(efficiency.get("score") or 0)
        management = dict(context.get("active_growth_management") or {})
        route = dict(management.get("dynamic_growth_route") or {})
        focuses = [str(row) for row in route.get("focuses") or [] if str(row)]
        focus_count = min(3, len(focuses))
        low_gain = round(min(100.0 - base_score, focus_count * 0.5 * horizon), 1)
        high_gain = round(min(100.0 - base_score, focus_count * 1.5 * horizon), 1)
        facts = {
            "current_stage": context.get("current_growth_stage"),
            "current_efficiency_score": base_score,
            "maximum_shortfall": context.get("maximum_shortfall"),
            "confirmed_focuses": focuses[:5],
            "target_level": route.get("target_level"),
            "source_signature": context.get("source_signature"),
        }
        calculations = {
            "model": "V8_CONSERVATIVE_SCENARIO_V1",
            "horizon_months": horizon,
            "active_focus_count": focus_count,
            "efficiency_gain_range": [low_gain, high_gain],
            "efficiency_score_range": [
                round(min(100.0, base_score + low_gain), 1),
                round(min(100.0, base_score + high_gain), 1),
            ],
            "calculation_note": "按已确认焦点数量做待校准的保守情景计算，不是游戏结果公式",
        }
        if horizon == 1:
            growth = "预计先完成关键资料确认，并处理1项最影响整队的短板"
        elif horizon == 3:
            growth = "若持续执行已确认优先项，可能形成可复核的阶段改善"
        else:
            growth = "只有前3个月结果达标且资金稳定，才建议继续下一阶段路线"
        predictions = {
            "growth": growth,
            "efficiency": (
                f"预计效率评分可能位于{calculations['efficiency_score_range'][0]}～"
                f"{calculations['efficiency_score_range'][1]}；该范围是模型情景，不是承诺"
            ),
            "investment": (
                "预计分期投入并保留运营资金的风险低于一次性投入；"
                "缺少成交价、收益记录或公式时不计算保证回报"
            ),
        }
        risks = [
            "账号事实变化会使本预测失效，需要重新计算",
            "未执行建议或市场价格变化时，实际结果可能低于预测区间",
            "效率评分是经营资料模型，不等同于战斗伤害或真实收益",
        ]
        return {
            "horizon_months": horizon,
            "facts": facts,
            "calculations": calculations,
            "predictions": predictions,
            "assumptions": [
                "仅使用最新确认事实和已确认记忆",
                "每月能持续处理最多3项已确认焦点",
                "不默认投入人民币，不假设未知价格或收益",
            ],
            "risks": risks,
            "confidence": round(0.72 if focuses else 0.48, 2),
        }

    def build(
        self,
        group_id: int,
        *,
        context: Mapping[str, Any] | None = None,
        persist: bool = True,
        force: bool = False,
    ) -> dict[str, Any]:
        context = dict(
            context
            or self.advisor_context_service.build(
                int(group_id), question="预测未来1月、3月和6月经营变化",
                route_type="TEAM_ANALYSIS", force=force,
            )
        )
        horizons = [self._horizon_prediction(context, value) for value in (1, 3, 6)]
        persisted: list[int] = []
        if persist:
            for row in horizons:
                for prediction_type, prediction_key in (
                    ("GROWTH", "growth"), ("INVESTMENT", "investment"),
                    ("EFFICIENCY", "efficiency"),
                ):
                    saved = self.repository.save_operating_prediction(
                        {
                            "group_id": int(group_id),
                            "prediction_type": prediction_type,
                            "horizon_months": row["horizon_months"],
                            "source_signature": str(context.get("source_signature") or _hash(row["facts"])),
                            "facts": row["facts"],
                            "calculations": row["calculations"],
                            "predictions": {prediction_key: row["predictions"][prediction_key]},
                            "assumptions": row["assumptions"],
                            "risks": row["risks"],
                            "confidence": row["confidence"],
                        }
                    )
                    persisted.append(int(saved["prediction_id"]))
        return {
            "version": "PREDICTION_ENGINE_V1",
            "generated_at": _now(),
            "source_signature": context.get("source_signature"),
            "horizons": horizons,
            "persisted_prediction_ids": sorted(set(persisted)),
            "language_policy": ["预计", "可能", "风险"],
            "guaranteed_result": False,
            "facts_mutated": False,
        }


class FiveOpenOperationsDataService:
    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    def record_confirmed(self, group_id: int, **payload: Any) -> dict[str, Any]:
        return self.repository.record_five_open_operating_metric(
            {"group_id": int(group_id), **payload, "source": "USER_CONFIRMED"}
        )

    @staticmethod
    def _aggregate(rows: Sequence[Mapping[str, Any]], label: str) -> dict[str, Any]:
        def total(field: str) -> float | None:
            values = [_number(row.get(field)) for row in rows]
            known = [value for value in values if value is not None]
            return round(sum(known), 2) if known else None
        efficiencies = [
            _number(row.get("efficiency_score")) for row in reversed(rows)
            if _number(row.get("efficiency_score")) is not None
        ]
        efficiency_change = (
            round(efficiencies[-1] - efficiencies[0], 2)
            if len(efficiencies) >= 2 else None
        )
        income = total("daily_income_game_coin_wan")
        cost = total("input_cost_game_coin_wan")
        resource = total("resource_consumption_game_coin_wan")
        total_cost = (
            round(cost + resource, 2)
            if cost is not None and resource is not None else None
        )
        return {
            "period": label,
            "confirmed_days": len(rows),
            "income_game_coin_wan": income,
            "input_cost_game_coin_wan": cost,
            "resource_consumption_game_coin_wan": resource,
            "total_cost_game_coin_wan": total_cost,
            # Keep the V8 net definition stable for historical reports.  V9
            # exposes a stricter fully-loaded profit only when resource
            # consumption is also confirmed.
            "net_game_coin_wan": round(income - cost, 2)
            if income is not None and cost is not None else None,
            "activity_income_game_coin_wan": total("activity_income_game_coin_wan"),
            "time_minutes": total("time_minutes"),
            "efficiency_change": efficiency_change,
            "missing_days_are_not_zero": True,
        }

    def build(self, group_id: int, *, target_date: date | None = None) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        month_start = target.replace(day=1)
        rows = self.repository.list_five_open_operating_metrics(
            int(group_id), start_date=month_start.isoformat(), end_date=target.isoformat(), limit=366
        )
        by_date = {str(row.get("metric_date")): row for row in rows}
        daily = [by_date[target.isoformat()]] if target.isoformat() in by_date else []
        weekly = [
            row for row in rows
            if str(row.get("metric_date")) >= (target - timedelta(days=6)).isoformat()
        ]
        monthly = rows
        return {
            "version": "FIVE_OPEN_OPERATIONS_DATA_CENTER_V1",
            "as_of": target.isoformat(),
            "daily_report": self._aggregate(daily, "日报"),
            "weekly_report": self._aggregate(weekly, "周报"),
            "monthly_report": self._aggregate(monthly, "月报"),
            "recent_metrics": rows[:31],
            "data_policy": "只汇总用户明确确认的经营数据；未记录日期不按0计算",
            "facts_mutated": False,
        }


class DecisionQualityAssessmentService:
    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    def create_pending(
        self, group_id: int, *, recommendation: str, source: str,
        source_ref_id: str = "", evidence: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        return self.repository.create_advisor_decision_outcome(
            {
                "group_id": int(group_id), "recommendation_source": source,
                "recommendation_ref_id": source_ref_id,
                "recommendation": recommendation, "evidence": list(evidence),
            }
        )

    def confirm_result(
        self, outcome_id: int, *, user_choice: str, final_result: str, rating: str
    ) -> dict[str, Any]:
        return self.repository.confirm_advisor_decision_outcome(
            int(outcome_id), user_choice=user_choice, final_result=final_result,
            quality_rating=rating,
        )

    def summary(self, group_id: int) -> dict[str, Any]:
        rows = self.repository.list_advisor_decision_outcomes(
            int(group_id), confirmed_only=True, limit=1000
        )
        distribution = Counter(str(row.get("quality_rating") or "UNRATED") for row in rows)
        return {
            "version": "DECISION_QUALITY_ASSESSMENT_V1",
            "confirmed_count": len(rows),
            "distribution": dict(distribution),
            "recent": rows[:12],
            "optimization_policy": (
                "只有用户确认的正确/一般/错误结果参与未来排序；"
                "不会修改账号事实、公式或官方规则"
            ),
        }


class OperationsRiskService:
    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    @staticmethod
    def _alerts(
        context: Mapping[str, Any], operations: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        signature = str(context.get("source_signature") or _hash(context))
        alerts: list[dict[str, Any]] = []
        route = dict(
            ((context.get("active_growth_management") or {}).get("dynamic_growth_route") or {})
        )
        current_level = _number(route.get("current_team_level"))
        target_level = _number(route.get("target_level"))
        gaps = list((context.get("five_account_efficiency") or {}).get("gaps") or [])
        if current_level and target_level and target_level > current_level and gaps:
            alerts.append(
                {
                    "risk_type": "UPGRADE", "severity": "A", "title": "跨阶段准备不足风险",
                    "reason": f"目标等级高于当前阶段，且仍有{len(gaps)}项关键资料或能力缺口。",
                    "advice": "先补齐当前阶段短板并确认目标等级攻略条件，再决定是否升级。",
                    "source_signature": signature,
                }
            )
        monthly = dict(operations.get("monthly_report") or {})
        net = _number(monthly.get("net_game_coin_wan"))
        if net is not None and net < 0:
            alerts.append(
                {
                    "risk_type": "CASH", "severity": "S", "title": "运营现金流为负",
                    "reason": f"本月已确认净经营结果为{net}万游戏币。",
                    "advice": "暂停非必要采购，先恢复运营资金并核对投入记录。",
                    "source_signature": signature,
                }
            )
        warehouse = dict((context.get("investment_analysis") or {}).get("warehouse_assets") or {})
        idle_count = int(
            warehouse.get("idle_count") or warehouse.get("asset_count")
            or warehouse.get("count") or 0
        )
        if idle_count > 0:
            alerts.append(
                {
                    "risk_type": "WASTE", "severity": "B", "title": "闲置资源占用风险",
                    "reason": f"当前摘要记录{idle_count}项仓库或闲置资源。",
                    "advice": "先做跨号适配和备用价值判断，无适配对象再考虑出售。",
                    "source_signature": signature,
                }
            )
        recent = dict(context.get("recent_changes") or {})
        if not recent.get("fact_updates") and not monthly.get("confirmed_days"):
            alerts.append(
                {
                    "risk_type": "STAGNATION", "severity": "B", "title": "成长记录停滞风险",
                    "reason": "近期没有确认事实变化，也没有经营指标记录；只能判断为记录不足的可能风险。",
                    "advice": "补一条真实变化或经营记录后再判断是否实际停滞。",
                    "source_signature": signature,
                }
            )
        return alerts

    def build(
        self, group_id: int, *, context: Mapping[str, Any], operations: Mapping[str, Any],
        persist: bool = True,
    ) -> dict[str, Any]:
        detected = self._alerts(context, operations)
        if persist and detected:
            self.repository.save_operations_risk_alerts(int(group_id), detected)
        raw_active = self.repository.list_operations_risk_alerts(
            int(group_id), statuses=("ACTIVE", "ACKNOWLEDGED"), limit=100
        ) if persist else detected
        active: list[dict[str, Any]] = []
        seen_types: set[str] = set()
        for row in raw_active:
            risk_type = str(row.get("risk_type") or "")
            if risk_type in seen_types:
                continue
            seen_types.add(risk_type)
            active.append(dict(row))
        return {
            "version": "OPERATIONS_RISK_WARNING_V1",
            "detected": detected,
            "active": active,
            "count": len(active),
            "automatic_action": False,
            "facts_mutated": False,
        }


class AutomaticReviewService:
    def __init__(self, analysis_repository, operations_service, account_repository=None) -> None:
        self.repository = analysis_repository
        self.operations_service = operations_service
        self.account_repository = account_repository

    @staticmethod
    def _period(period_type: str, target: date) -> tuple[date, date]:
        normalized = str(period_type or "DAY").upper()
        if normalized == "DAY":
            return target, target
        if normalized == "WEEK":
            return target - timedelta(days=target.weekday()), target
        if normalized == "MONTH":
            return target.replace(day=1), target
        raise ValueError("复盘周期只能是DAY、WEEK或MONTH")

    def build(
        self, group_id: int, *, period_type: str = "DAY", target_date: date | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        start, end = self._period(period_type, target)
        accounts = (
            self.account_repository.list_accounts(int(group_id))
            if self.account_repository is not None else []
        )
        account_by_id = {
            int(row.get("account_id") or 0): dict(row) for row in accounts
        }
        account_by_slot = {
            int(row.get("slot_no") or 0): dict(row) for row in accounts
        }

        def account_label(row: Mapping[str, Any]) -> str:
            account = account_by_id.get(int(row.get("account_id") or 0))
            if account is None:
                account = account_by_slot.get(
                    int(row.get("account_slot") or row.get("slot_no") or 0)
                )
            if account is None:
                # Old review rows did not always persist account_id/slot_no.
                # Do not leave the user guessing which account a warning means.
                return "账号归属未记录（旧记录）"
            return f"{account.get('slot_no')}号 {account.get('character_name') or '未命名'}"

        briefings = self.repository.list_daily_boss_briefings(int(group_id), limit=31)
        advice = []
        for row in briefings:
            if start.isoformat() <= str(row.get("report_date") or "") <= end.isoformat():
                payload = dict(row.get("payload") or {})
                advice.extend(payload.get("today_actions") or payload.get("today_advice") or [])
        deduped_advice: list[Any] = []
        advice_keys: set[str] = set()
        for row in advice:
            key = _bounded(
                row.get("action") or row.get("project") or row
                if isinstance(row, Mapping) else row,
                500,
            )
            if not key or key in advice_keys:
                continue
            advice_keys.add(key)
            if isinstance(row, Mapping):
                deduped_advice.append({**dict(row), "account_label": account_label(row)})
            else:
                deduped_advice.append(row)
        advice = deduped_advice
        tasks = self.repository.list_growth_tasks(int(group_id), limit=500)
        executed = [
            {
                "task": row.get("task_name"), "status": row.get("status"),
                "updated_at": row.get("updated_at"),
                "account_id": row.get("account_id"),
                "account_label": account_label(row),
            }
            for row in tasks
            if start.isoformat() <= _local_date(row.get("updated_at")) <= end.isoformat()
        ]
        outcomes = [
            row for row in self.repository.list_advisor_decision_outcomes(
                int(group_id), confirmed_only=True, limit=500
            )
            if start.isoformat() <= _local_date(row.get("confirmed_at")) <= end.isoformat()
        ]
        operations = self.operations_service.build(int(group_id), target_date=target)
        ratings = Counter(str(row.get("quality_rating") or "UNRATED") for row in outcomes)
        evaluation = (
            "已有用户确认结果，可据此调整下一轮排序" if outcomes
            else "尚无用户确认结果，不把未执行建议判定为成功或失败"
        )
        incomplete = [row for row in tasks if row.get("status") in {"NOT_STARTED", "IN_PROGRESS", "PAUSED"}]
        adjustments = [
            {
                "account_label": account_label(row),
                "text": f"继续核对：{row.get('task_name') or '未命名建议'}",
            }
            for row in incomplete[:3]
        ] or [{"account_label": "", "text": "等待真实执行结果后再调整路线"}]
        source_signature = _hash(
            {
                "period": [start.isoformat(), end.isoformat()],
                "briefings": [row.get("briefing_id") for row in briefings],
                "tasks": [(row.get("growth_task_id"), row.get("status")) for row in tasks],
                "outcomes": [row.get("decision_outcome_id") for row in outcomes],
                "metrics": [row.get("operating_metric_id") for row in operations.get("recent_metrics") or []],
            }
        )
        payload = {
            "group_id": int(group_id), "period_type": str(period_type).upper(),
            "period_start": start.isoformat(), "period_end": end.isoformat(),
            "source_signature": source_signature, "past_advice": advice[:20],
            "actual_execution": executed[:30],
            "result": {
                "confirmed_outcomes": len(outcomes), "quality_distribution": dict(ratings),
                "operations": operations.get(
                    {"DAY": "daily_report", "WEEK": "weekly_report", "MONTH": "monthly_report"}[str(period_type).upper()]
                ) or {},
            },
            "evaluation": evaluation, "next_adjustment": adjustments,
        }
        saved = self.repository.save_advisor_review(payload) if persist else payload
        return {**saved, "version": "AUTOMATIC_REVIEW_V1", "facts_mutated": False}


class MultiAdvisorTeamService:
    """Five deterministic specialist views followed by one chief summary."""

    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    def build(
        self,
        group_id: int,
        *,
        question: str,
        context: Mapping[str, Any],
        prediction: Mapping[str, Any],
        operations: Mapping[str, Any],
        memory: Mapping[str, Any],
        risks: Mapping[str, Any],
        route_type: str = "TEAM_ANALYSIS",
        persist: bool = True,
    ) -> dict[str, Any]:
        summary = dict(context.get("daily_advisor_summary") or {})
        equipment = sorted(
            [dict(row) for row in context.get("equipment_scores") or []],
            key=lambda row: float(row.get("score") or 0),
        )
        horizons = list(prediction.get("horizons") or [])
        specialists = {
            "five_open_advisor": {
                "role": "五开顾问", "stage": context.get("current_growth_stage"),
                "core_issue": context.get("maximum_shortfall"),
                "priorities": list(summary.get("recommendations") or [])[:3],
            },
            "investment_advisor": {
                "role": "投资顾问",
                "cash_policy": (context.get("investment_analysis") or {}).get("policy"),
                "one_month_prediction": (
                    (horizons[0].get("predictions") or {}).get("investment") if horizons else "待预测"
                ),
                "principle": "比较投入、收益、机会成本和风险；不默认投入人民币",
            },
            "equipment_advisor": {
                "role": "装备顾问",
                "lowest_comparability_accounts": [
                    {"slot_no": row.get("slot_no"), "score": row.get("score")}
                    for row in equipment[:3]
                ],
                "boundary": "分数只表示装备数字可比较度，不等同战斗力或价值",
            },
            "data_analyst": {
                "role": "数据分析师",
                "operations": operations.get("monthly_report") or {},
                "efficiency_prediction": (
                    (horizons[0].get("predictions") or {}).get("efficiency") if horizons else "待预测"
                ),
            },
        }
        priority_rows = list(summary.get("recommendations") or [])[:3]
        recommendations = []
        for index, row in enumerate(priority_rows, 1):
            project = str(row.get("project") or "待确认").strip()
            slot = row.get("account_slot") or row.get("slot_no")
            account_name = str(
                row.get("account_name") or row.get("character_name") or ""
            ).strip()
            account_label = ""
            if slot not in (None, ""):
                account_label = f"{slot}号"
            if account_name:
                account_label = f"{account_label} {account_name}".strip()
            if account_label and not (
                (slot not in (None, "") and f"{slot}号" in project)
                or (account_name and account_name in project)
            ):
                project = f"{account_label}：{project}"
            recommendations.append(
                {
                    "priority": index,
                    "project": project,
                    "reason": row.get("reason") or "来自最新确认事实",
                    "account_slot": slot,
                    "account_name": account_name,
                }
            )
        cross_check = {
            "specialist_count": len(specialists),
            "conflicts": [],
            "data_limits": _dedupe(
                [
                    *(context.get("risk_reminders") or []),
                    *[row.get("title") for row in risks.get("active") or []],
                ],
                8,
            ),
            "memory_confirmed_only": bool(
                (memory.get("policy") or {}).get("candidate_does_not_influence_analysis")
            ),
            "single_final_output": True,
        }
        chief = {
            "role": "总顾问",
            "conclusion": (
                f"当前处于{context.get('current_growth_stage') or '事实确认阶段'}；"
                f"优先处理{context.get('maximum_shortfall') or '已确认最大短板'}。"
            ),
            "current_situation": {
                "stage": context.get("current_growth_stage"),
                "efficiency": context.get("five_account_efficiency"),
                "confirmed_memory_count": len(
                    (memory.get("confirmed_context") or {}).get("preferences") or []
                ),
            },
            "core_problem": context.get("maximum_shortfall"),
            "recommended_plans": recommendations,
            "not_recommended": list(summary.get("not_recommended") or [])[:3],
            "risk_reminders": cross_check["data_limits"][:5],
            "basis": [
                "AIAdvisorContext最新确认事实", "已确认长期记忆与历史决策",
                "V7专业模型摘要", "V8预测情景与经营记录",
            ],
        }
        payload = {
            "group_id": int(group_id), "question": question,
            "route_type": route_type,
            "source_signature": str(context.get("source_signature") or _hash(context)),
            "specialist_outputs": specialists, "cross_check": cross_check,
            "chief_summary": chief,
        }
        saved = self.repository.save_advisor_collaboration_run(payload) if persist else payload
        return {
            **saved,
            "version": "MULTI_ADVISOR_TEAM_V1",
            "advisor_count": 5,
            "display_output": chief,
            "duplicate_specialist_output_visible": False,
            "facts_mutated": False,
        }


class PersonalOperationsArchiveService:
    def __init__(self, account_repository) -> None:
        self.account_repository = account_repository

    def build(
        self, group_id: int, *, context: Mapping[str, Any], memory: Mapping[str, Any]
    ) -> dict[str, Any]:
        group = self.account_repository.get_group(int(group_id)) or {}
        confirmed = dict(memory.get("confirmed_context") or {})
        return {
            "version": "PERSONAL_OPERATIONS_ARCHIVE_V1",
            "current_goal": (
                (confirmed.get("goals") or [{}])[0].get("content")
                if confirmed.get("goals") else {
                    "strategic_goal": group.get("strategic_goal") or "SELL_GROWTH"
                }
            ),
            "development_stage": context.get("current_growth_stage"),
            "fund_strategy": (context.get("investment_analysis") or {}).get("policy"),
            "investment_principles": [
                row.get("preference") for row in confirmed.get("preferences") or []
                if row.get("preference")
            ],
            "historical_experience": [
                row.get("correction") for row in confirmed.get("corrections") or []
                if row.get("correction")
            ],
            "source_signature": memory.get("source_signature"),
            "read_only_aggregation": True,
            "facts_mutated": False,
        }


class V8AdvisorOrchestrator:
    def __init__(
        self,
        *,
        advisor_context_service,
        memory_service: LongTermMemoryCenterService,
        prediction_service: PredictionEngine,
        operations_service: FiveOpenOperationsDataService,
        review_service: AutomaticReviewService,
        advisor_team_service: MultiAdvisorTeamService,
        decision_quality_service: DecisionQualityAssessmentService,
        risk_service: OperationsRiskService,
        archive_service: PersonalOperationsArchiveService,
        investment_simulator_service=None,
    ) -> None:
        self.advisor_context_service = advisor_context_service
        self.memory_service = memory_service
        self.prediction_service = prediction_service
        self.operations_service = operations_service
        self.review_service = review_service
        self.advisor_team_service = advisor_team_service
        self.decision_quality_service = decision_quality_service
        self.risk_service = risk_service
        self.archive_service = archive_service
        self.investment_simulator_service = investment_simulator_service

    def build(
        self,
        group_id: int,
        *,
        question: str = "生成今日智能经营摘要",
        route_type: str = "TEAM_ANALYSIS",
        context: Mapping[str, Any] | None = None,
        persist: bool = True,
        force: bool = False,
    ) -> dict[str, Any]:
        group_id = int(group_id)
        context = dict(
            context
            or self.advisor_context_service.build(
                group_id, question=question, route_type=route_type, force=force
            )
        )
        memory = self.memory_service.build(group_id)
        operations = self.operations_service.build(group_id)
        prediction = self.prediction_service.build(
            group_id, context=context, persist=persist, force=force
        )
        investment_simulation = (
            self.investment_simulator_service.build(group_id, question=question)
            if self.investment_simulator_service is not None
            else {
                "version": "V7_INVESTMENT_SIMULATOR_RETAINED",
                "status": "当前运行环境未接入投资模拟器",
                "options": [],
            }
        )
        risks = self.risk_service.build(
            group_id, context=context, operations=operations, persist=persist
        )
        collaboration = self.advisor_team_service.build(
            group_id, question=question, route_type=route_type, context=context,
            prediction=prediction, operations=operations, memory=memory, risks=risks,
            persist=persist,
        )
        review = self.review_service.build(group_id, period_type="DAY", persist=persist)
        quality = self.decision_quality_service.summary(group_id)
        archive = self.archive_service.build(group_id, context=context, memory=memory)
        return {
            "version": V8_ADVISOR_VERSION,
            "generated_at": _now(),
            "long_term_memory": memory,
            "predictions": prediction,
            "investment_simulation": investment_simulation,
            "operations_data": operations,
            "automatic_review": review,
            "advisor_collaboration": collaboration,
            "decision_quality": quality,
            "risk_warnings": risks,
            "personal_operations_archive": archive,
            "advisor_chain": [
                "读取已确认事实", "读取已确认长期记忆", "读取历史决策",
                "专业顾问分析", "预测模拟", "总顾问方案", "现有执行计划",
                "用户反馈", "质量评估与学习优化",
            ],
            "safety": {
                "analysis_database_only": True,
                "account_facts_mutated": False,
                "automatic_permanent_memory": False,
                "automatic_game_action": False,
                "prediction_is_fact": False,
            },
        }


def format_v8_operating_summary(payload: Mapping[str, Any]) -> str:
    chief = dict(
        (payload.get("advisor_collaboration") or {}).get("display_output") or {}
    )
    predictions = list((payload.get("predictions") or {}).get("horizons") or [])
    one_month = predictions[0] if predictions else {}
    risks = list((payload.get("risk_warnings") or {}).get("active") or [])
    operations = dict(payload.get("operations_data") or {})
    monthly = dict(operations.get("monthly_report") or {})
    lines = [
        "【总顾问结论】",
        str(chief.get("conclusion") or "尚未生成经营结论"),
        "",
        "【当前优先事项】",
    ]
    for row in chief.get("recommended_plans") or []:
        project = str(row.get("project") or "待确认").strip()
        reason = str(row.get("reason") or "").strip()
        if reason and reason != project and not project.endswith(reason):
            project = f"{project}｜{reason}"
        lines.append(f"{row.get('priority')}. {project}")
    if not chief.get("recommended_plans"):
        lines.append("当前没有来自确认资料的可排序事项。")
    lines.extend(
        [
            "", "【1个月预测】",
            str((one_month.get("predictions") or {}).get("growth") or "等待确认事实"),
            str((one_month.get("predictions") or {}).get("efficiency") or ""),
            "", "【本月经营记录】",
            (
                f"已确认{monthly.get('confirmed_days') or 0}天｜"
                f"净结果{monthly.get('net_game_coin_wan') if monthly.get('net_game_coin_wan') is not None else '未记录'}万游戏币"
            ),
            "", "【风险预警】",
        ]
    )
    lines.extend(
        f"• {row.get('title')}：{row.get('reason')}｜建议：{row.get('advice')}"
        for row in risks[:5]
    )
    if not risks:
        lines.append("暂无由确认数据触发的经营风险。")
    return "\n".join(lines)


def format_memory_center(payload: Mapping[str, Any]) -> str:
    candidates = dict(payload.get("candidates") or {})
    preferences = list(payload.get("fixed_preferences") or [])
    goals = list(payload.get("long_term_goals") or [])
    decisions = list(payload.get("historical_decisions") or [])
    corrections = list(payload.get("ai_corrections") or [])
    requirement_history = list(payload.get("requirement_history") or [])
    system_rules = list(payload.get("system_user_rules") or [])
    lines = ["【已确认固定偏好与规则】"]
    lines.extend(
        f"• [{MEMORY_CATEGORY_LABELS.get(str(row.get('memory_category') or ''), '偏好')}] "
        f"{_memory_content_text(row)}"
        for row in preferences
    )
    if not preferences:
        lines.append("当前没有已确认固定偏好。")
    lines.extend(["", "【现有助手已确认规则】"])
    lines.extend(
        f"• {row.get('title')}：{row.get('content')}"
        for row in system_rules[:80]
    )
    if not system_rules:
        lines.append("当前没有兼容读取到旧版已确认规则。")
    lines.extend(["", "【长期目标】"])
    lines.extend(
        f"• {row.get('title')}：{_memory_content_text(row)}" for row in goals
    )
    if not goals:
        lines.append("当前没有已确认长期目标。")
    lines.extend(["", "【历史决策】"])
    lines.extend(
        f"• {row.get('user_choice') or '未标记选择'}："
        f"{_bounded(row.get('recommendation') or row.get('reason'), 320)}"
        for row in decisions[:30]
    )
    if not decisions:
        lines.append("当前没有历史决策记录。")
    lines.extend(["", "【已确认AI纠错规则】"])
    lines.extend(
        f"• {_bounded(row.get('user_correction') or row.get('final_result') or row.get('question'), 360)}"
        for row in corrections[:30]
    )
    if not corrections:
        lines.append("当前没有已确认AI纠错。")
    lines.extend(["", "【从AI对话识别到的历史要求线索】"])
    lines.extend(f"• {row.get('content')}" for row in requirement_history[:60])
    if not requirement_history:
        lines.append("当前对话历史中没有识别到待整理的要求。")
    lines.extend(
        [
            "",
            "【待确认】",
            f"候选共{candidates.get('count') or 0}项；候选不会影响正式分析，历史要求线索也不会自动生效。",
            "选中历史线索后可点“编辑”，整理成候选；只有再次确认后才进入长期记忆。",
        ]
    )
    return "\n".join(lines)


def format_review_center(payload: Mapping[str, Any]) -> str:
    status_labels = {
        "NOT_STARTED": "未开始",
        "IN_PROGRESS": "进行中",
        "PAUSED": "已暂停",
        "COMPLETED": "已完成",
        "CANCELLED": "已取消",
    }
    result = dict(payload.get("result") or {})
    lines = [
        f"【复盘周期】{payload.get('period_start')} 至 {payload.get('period_end')}",
        "", "【过去建议】",
    ]
    for row in payload.get("past_advice") or []:
        if isinstance(row, Mapping):
            label = str(row.get("account_label") or "").strip()
            text = _bounded(row.get("action") or row.get("project") or row, 240)
            lines.append(f"• {label + '：' if label else ''}{text}")
        else:
            lines.append(f"• {_bounded(row, 240)}")
    if not payload.get("past_advice"):
        lines.append("本周期没有可追溯建议。")
    lines.extend(["", "【实际执行】"])
    lines.extend(
        f"• {(str(row.get('account_label')) + '：') if row.get('account_label') else ''}"
        f"{row.get('task')}｜{status_labels.get(str(row.get('status') or '').upper(), row.get('status') or '待确认')}"
        for row in payload.get("actual_execution") or []
    )
    if not payload.get("actual_execution"):
        lines.append("尚无确认执行记录。")
    lines.extend(
        [
            "", "【结果判断】", str(payload.get("evaluation") or "待确认"),
            f"已确认结果：{result.get('confirmed_outcomes') or 0}条",
            "", "【下一步调整】",
        ]
    )
    for row in payload.get("next_adjustment") or []:
        if isinstance(row, Mapping):
            label = str(row.get("account_label") or "").strip()
            lines.append(f"• {label + '：' if label else ''}{row.get('text') or ''}")
        else:
            lines.append(f"• {row}")
    return "\n".join(lines)
