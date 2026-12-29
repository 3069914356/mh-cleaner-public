from __future__ import annotations

import ast
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from .v6_advisor import CodeInsightService, _compact, _now


V7_ADVISOR_VERSION = "V7_ACTIVE_OPERATIONS_1"
_ACTIVE_TASK_STATUSES = ("NOT_STARTED", "IN_PROGRESS", "PAUSED")
_FIELD_LABELS = {
    "hp": "气血", "mp": "魔法", "damage": "伤害",
    "spell_damage": "法伤", "defense": "防御",
    "spell_defense": "法防", "speed": "速度", "hit": "命中",
    "strength": "力量", "magic": "魔力", "constitution": "体质",
    "endurance": "耐力", "agility": "敏捷", "level": "等级",
    "attack_cultivation": "攻修", "spell_cultivation": "法修",
    "defense_cultivation": "防修", "resistance_cultivation": "抗法修",
    "pet_attack_cultivation": "宝宝攻修", "pet_spell_cultivation": "宝宝法修",
    "pet_defense_cultivation": "宝宝防修", "pet_resistance_cultivation": "宝宝抗法",
}


def _friendly_field(value: Any) -> str:
    text = str(value or "").strip()
    if text in _FIELD_LABELS:
        return _FIELD_LABELS[text]
    if re.fullmatch(r"[A-Za-z0-9_ .-]+", text):
        return "其他待补字段（可在详细资料中查看）"
    return text


def _friendly_missing(values: Sequence[Any]) -> list[str]:
    return _dedupe([_friendly_field(value) for value in values], 30)


def _dedupe(values: Sequence[Any], limit: int = 20) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = " ".join(str(value or "").split())
        if text and text not in seen:
            seen.add(text)
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _status_label(value: Any) -> str:
    return {
        "NOT_STARTED": "未开始",
        "IN_PROGRESS": "进行中",
        "PAUSED": "已延期",
        "COMPLETED": "已完成",
        "CANCELLED": "已取消",
    }.get(str(value or ""), str(value or "待确认"))


class DailyOperatingBriefingService:
    """V7 boss-facing briefing; it owns no facts and calls no model."""

    def __init__(self, v6_briefing_service, analysis_repository) -> None:
        self.v6_briefing_service = v6_briefing_service
        self.analysis_repository = analysis_repository

    @staticmethod
    def _ranked_problems(briefing: Mapping[str, Any]) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        maximum = str(briefing.get("maximum_problem") or "").strip()
        if maximum:
            rows.append({"problem": maximum, "basis": "当前五开最大短板"})
        for reminder in briefing.get("data_completeness_reminders") or []:
            missing = "、".join(_friendly_missing(reminder.get("missing") or []))
            if missing:
                rows.append(
                    {
                        "problem": f"{reminder.get('account')}关键资料待补充：{missing}",
                        "basis": reminder.get("impact") or "资料完整度诊断",
                    }
                )
        for risk in briefing.get("risk_reminders") or []:
            rows.append({"problem": str(risk), "basis": "当前风险提醒"})
        unique: list[dict[str, str]] = []
        seen: set[str] = set()
        for row in rows:
            key = row["problem"]
            if key and key not in seen:
                seen.add(key)
                unique.append(row)
        return unique[:3]

    @staticmethod
    def _actions(briefing: Mapping[str, Any]) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        for index, advice in enumerate(briefing.get("today_advice") or [], 1):
            project = str(advice.get("project") or "").strip()
            if project:
                actions.append(
                    {
                        "priority": index,
                        "action": project,
                        "reason": str(advice.get("reason") or "来自当前已确认事实"),
                        "scope": "今日可决策",
                    }
                )
        for reminder in briefing.get("data_completeness_reminders") or []:
            if len(actions) >= 5:
                break
            missing = "、".join(_friendly_missing(reminder.get("missing") or []))
            actions.append(
                {
                    "priority": len(actions) + 1,
                    "action": f"补充{reminder.get('account')}的{missing or '关键数据'}",
                    "reason": reminder.get("impact") or "提高决策可靠度",
                    "scope": "资料补全",
                }
            )
        if len(actions) < 3:
            for project, reason in (
                ("核对今日运营游戏币", "投入前先保留日常运营资金"),
                ("有事实变化后重新分析", "避免沿用旧快照建议"),
            ):
                if len(actions) >= 3:
                    break
                actions.append(
                    {
                        "priority": len(actions) + 1,
                        "action": project,
                        "reason": reason,
                        "scope": "稳健经营",
                    }
                )
        return actions[:5]

    def build(
        self,
        group_id: int,
        *,
        target_date: date | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        base = self.v6_briefing_service.build(
            int(group_id),
            target_date=target,
            force=force,
            generation_reason="V7_DAILY_OPERATIONS",
        )
        active = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=_ACTIVE_TASK_STATUSES, limit=100
        )
        completed = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=("COMPLETED",), limit=50
        )
        yesterday = target - timedelta(days=1)
        recent_completed = [
            row
            for row in completed
            if str(row.get("updated_at") or "")[:10] == yesterday.isoformat()
        ]
        status = dict(base.get("current_account_status") or {})
        return {
            "version": V7_ADVISOR_VERSION,
            "group_id": int(group_id),
            "report_date": target.isoformat(),
            "generated_at": _now(),
            "source_signature": base.get("source_signature"),
            "cache_hit": bool(base.get("cache_hit")),
            "yesterday": {
                "fact_changes": list(base.get("yesterday_changes") or []),
                "completed_actions": [
                    str(row.get("task_name") or "已完成执行事项")
                    for row in recent_completed[:8]
                ],
            },
            "current_status": status,
            "top_problems": self._ranked_problems(base),
            "today_actions": self._actions(base),
            "active_action_count": len(active),
            "risks": _dedupe(base.get("risk_reminders") or [], 5),
            "activities": list(base.get("activity_recommendations") or [])[:5],
            "data_completeness": list(base.get("data_completeness_reminders") or [])[:6],
            "safety": "只读已确认事实；不自动修改账号、资产或知识。",
        }


class ProactivePlanService:
    """Turns V7 actions into the existing task lifecycle without a second task store."""

    def __init__(self, growth_task_service, analysis_repository) -> None:
        self.growth_task_service = growth_task_service
        self.analysis_repository = analysis_repository

    @staticmethod
    def _task(action: Mapping[str, Any], horizon: str, target_date: date) -> dict[str, Any]:
        action_text = str(action.get("action") or "").strip()
        source_key = f"V7:{horizon}:{target_date.isoformat()}:{action_text}"
        return {
            "category": "DATA" if action.get("scope") == "资料补全" else "OTHER",
            "task": action_text,
            "target": action_text,
            "priority": "RED" if int(action.get("priority") or 9) == 1 else "YELLOW",
            "impact": str(action.get("reason") or "主动经营建议"),
            "source": source_key,
            "current_status": "等待用户决定是否执行",
            "cost": "待核算",
        }

    def sync(
        self,
        group_id: int,
        briefing: Mapping[str, Any],
        route: Mapping[str, Any],
        *,
        target_date: date | None = None,
    ) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        tasks: list[dict[str, Any]] = []
        for action in briefing.get("today_actions") or []:
            tasks.append(self._task(action, "TODAY", target))
        for index, focus in enumerate(route.get("focuses") or [], 1):
            tasks.append(
                self._task(
                    {
                        "action": str(focus),
                        "reason": "来自当前成长路线",
                        "priority": index,
                        "scope": "阶段目标",
                    },
                    "STAGE",
                    target.replace(day=1),
                )
            )
        unique: list[dict[str, Any]] = []
        seen: set[str] = set()
        for task in tasks:
            if task["source"] not in seen and task["task"]:
                seen.add(task["source"])
                unique.append(task)
        synced = (
            self.growth_task_service.sync_ai_tasks(int(group_id), {"tasks": unique})
            if unique
            else {"created": [], "reused": [], "skipped": []}
        )
        all_tasks = self.analysis_repository.list_growth_tasks(int(group_id), limit=500)
        grouped: dict[str, list[dict[str, Any]]] = {"TODAY": [], "STAGE": [], "OTHER": []}
        for row in all_tasks:
            source = str(row.get("source") or "")
            horizon = "TODAY" if "V7:TODAY:" in source else "STAGE" if "V7:STAGE:" in source else "OTHER"
            grouped[horizon].append(
                {
                    "task_id": row.get("growth_task_id"),
                    "title": row.get("task_name"),
                    "status": row.get("status"),
                    "status_label": _status_label(row.get("status")),
                    "priority": row.get("priority"),
                    "updated_at": row.get("updated_at"),
                }
            )
        return {"sync": synced, "plans": grouped, "task_store_reused": True}


class UserDecisionModelV2Service:
    """Confirmed-only long-term decision model over existing memory tables."""

    def __init__(self, analysis_repository, behavior_profile_service) -> None:
        self.analysis_repository = analysis_repository
        self.behavior_profile_service = behavior_profile_service

    def build(self, group_id: int) -> dict[str, Any]:
        confirmed = self.behavior_profile_service.analysis_context_summary(int(group_id))
        decisions = self.analysis_repository.list_user_decisions(int(group_id), limit=100)
        choices = Counter(str(row.get("user_choice") or "未标记") for row in decisions)
        tags = Counter(
            str(tag)
            for row in decisions
            for tag in row.get("preference_tags") or []
            if str(tag)
        )
        pending = self.analysis_repository.list_user_behavior_profiles(
            int(group_id), statuses=("PENDING",)
        )
        return {
            "version": "USER_DECISION_MODEL_V2",
            "confirmed_profiles": list(confirmed.get("profiles") or []),
            "confirmed_profile_count": confirmed.get("profile_count") or 0,
            "pending_confirmation": pending,
            "decision_history_count": len(decisions),
            "choice_distribution": dict(choices),
            "frequent_tags": [
                {"tag": tag, "count": count} for tag, count in tags.most_common(8)
            ],
            "influence_scope": ["建议排序", "表达方式", "提醒优先级"],
            "confirmation_required": True,
            "facts_mutated": False,
        }


class TeamOperationsService:
    def __init__(self, advisor_context_service) -> None:
        self.advisor_context_service = advisor_context_service

    def build(
        self, group_id: int, *, force: bool = False,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = dict(
            context or self.advisor_context_service.build(
                int(group_id),
                question="生成五开主动经营与成长路线",
                route_type="TEAM_ANALYSIS",
                force=force,
            )
        )
        management = dict(context.get("active_growth_management") or {})
        route = dict(management.get("dynamic_growth_route") or {})
        recommendations = list((context.get("daily_advisor_summary") or {}).get("recommendations") or [])
        return {
            "version": V7_ADVISOR_VERSION,
            "current_stage": context.get("current_growth_stage"),
            "current_team_level": route.get("current_team_level"),
            "target_level": route.get("target_level"),
            "target_label": route.get("target_label") or "待用户确认",
            "one_month": route.get("one_month") or [row.get("project") for row in recommendations[:2]],
            "three_months": route.get("three_months") or [row.get("project") for row in recommendations],
            "long_term": route.get("long_term") or "目标等级与跨阶段条件尚待用户确认",
            "focuses": list(route.get("focuses") or [])[:6],
            "account_roles": list(management.get("account_growth_advice") or []),
            "source_documents": list(route.get("source_documents") or []),
            "source_signature": context.get("source_signature"),
            "guardrail": "没有同等级已审核攻略时，不根据等级数字自动推导跨级路线。",
        }


class AssetDecisionV2Service:
    def __init__(self, v6_asset_service, runtime_repository) -> None:
        self.v6_asset_service = v6_asset_service
        self.runtime_repository = runtime_repository

    def build(self, group_id: int) -> dict[str, Any]:
        base = self.v6_asset_service.build(int(group_id))
        assets = self.runtime_repository.list_team_assets(int(group_id), limit=5000)
        categories: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in assets:
            asset_type = str(row.get("asset_type") or "OTHER").upper()
            bucket = (
                "召唤兽" if "PET" in asset_type else
                "灵饰" if "ACCESS" in asset_type or "JEWEL" in asset_type else
                "装备" if "EQUIP" in asset_type or "WEAPON" in asset_type else
                "仓库物资"
            )
            categories[bucket].append(
                {
                    "asset_id": row.get("source_key") or f"team_asset:{row.get('team_asset_id')}",
                    "name": row.get("item_name") or "未命名资产",
                    "status": row.get("status"),
                    "liquidity": row.get("liquidity_class"),
                    "recommended_account_id": row.get("recommended_account_id"),
                }
            )
        sellable = [
            row
            for rows in categories.values()
            for row in rows
            if str(row.get("status") or "").upper() in {"SELL", "SOLD", "REPLACED"}
            or str(row.get("liquidity") or "").upper() in {"LIQUID", "CIRCULATING"}
        ]
        return {
            **base,
            "version": "ASSET_DECISION_V2",
            "category_summary": {key: len(value) for key, value in categories.items()},
            "assets_by_category": dict(categories),
            "sellable_assets": sellable,
            "discoveries": list(base.get("discoveries") or []),
            "value_policy": "只有实际价格样本时才显示价值；无样本时标记待询价。",
            "action_policy": "只提供继续使用、跨号调配、仓库备用或出售建议，不自动执行。",
        }


class InvestmentSimulatorService:
    """Evidence-aware A/B/C comparison; it never fabricates return numbers."""

    def __init__(self, advisor_context_service) -> None:
        self.advisor_context_service = advisor_context_service

    @staticmethod
    def _budget(question: str) -> float | None:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(亿|万)", str(question or ""))
        if not match:
            return None
        value = float(match.group(1))
        return value * 10000 if match.group(2) == "亿" else value

    def build(
        self, group_id: int, *, question: str = "", force: bool = False,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = dict(
            context or self.advisor_context_service.build(
                int(group_id), question=question or "比较投资方案",
                route_type="INVESTMENT_ANALYSIS", force=force,
            )
        )
        budget = self._budget(question)
        max_issue = context.get("maximum_shortfall") or "当前最大短板待确认"
        profile = dict(context.get("confirmed_user_profile") or {})
        options = [
            {
                "code": "A", "name": "优先补明确短板",
                "cost_game_coin_wan": budget,
                "benefit": f"直接围绕：{max_issue}",
                "risk": "若缺成本或提升公式，只给顺序不给虚假收益率",
                "long_term": "优先解决影响整队效率的瓶颈",
            },
            {
                "code": "B", "name": "分期投入并保留运营资金",
                "cost_game_coin_wan": budget,
                "benefit": "降低一次性资金占用，便于根据新快照调整",
                "risk": "改善速度可能较慢",
                "long_term": "符合游戏币循环养号",
            },
            {
                "code": "C", "name": "暂缓采购，先补数据或等价格样本",
                "cost_game_coin_wan": 0.0,
                "benefit": "避免在属性、价格或角色适配不明时冲动投入",
                "risk": "短期不会获得战力改善",
                "long_term": "保留机会成本与现金流",
            },
        ]
        if budget is None:
            for row in options[:2]:
                row["cost_game_coin_wan"] = None
        return {
            "version": "INVESTMENT_SIMULATOR_V2",
            "question": question,
            "budget_game_coin_wan": budget,
            "options": options,
            "recommended_order": ["A", "B", "C"],
            "confirmed_profile_count": profile.get("profile_count") or 0,
            "cash_flow": dict((context.get("investment_analysis") or {}).get("cash_flow") or {}),
            "investment_policy": (context.get("investment_analysis") or {}).get("policy"),
            "basis": [
                "AIAdvisorContext当前最大短板",
                "已确认用户偏好只影响排序",
                "无已审核公式时不生成数字收益",
            ],
            "facts_mutated": False,
        }


class KnowledgeGrowthV2Service:
    def __init__(self, v6_knowledge_service, runtime_repository) -> None:
        self.v6_knowledge_service = v6_knowledge_service
        self.runtime_repository = runtime_repository

    def status(self, group_id: int) -> dict[str, Any]:
        base = self.v6_knowledge_service.status(int(group_id))
        conflicts = self.runtime_repository.list_knowledge_conflicts(
            status="PENDING", limit=100000
        )
        candidates = self.runtime_repository.list_knowledge_candidates(limit=100000)
        duplicates = [row for row in candidates if row.get("duplicate_of_id")]
        status_counts = Counter(str(row.get("status") or "UNKNOWN") for row in candidates)
        return {
            **base,
            "version": "KNOWLEDGE_GROWTH_V2",
            "candidate_status_counts": dict(status_counts),
            "pending_conflicts": len(conflicts),
            "duplicate_candidates": len(duplicates),
            "recent_candidates": [
                {
                    "candidate_id": row.get("knowledge_candidate_id"),
                    "title": row.get("title"),
                    "status": row.get("status"),
                    "source": row.get("source_path") or row.get("source_url") or "",
                    "trust_level": row.get("source_trust_level"),
                    "created_at": row.get("created_at"),
                    "conflict_count": row.get("conflict_count") or 0,
                }
                for row in candidates[:12]
            ],
            "source_policy": "保留来源、时间、可信等级和冲突记录",
            "review_policy": "候选知识须经用户审核，不自动进入正式知识。",
        }


class ErrorLearningV2Service:
    def __init__(self, analysis_repository) -> None:
        self.analysis_repository = analysis_repository

    def create_candidate(
        self,
        *,
        group_id: int,
        question: str,
        original_answer: str,
        user_correction: str,
        final_result: str = "",
        error_category: str = "USER_CORRECTION",
        conversation_id: str = "",
        source_signature: str = "",
    ) -> dict[str, Any]:
        row = self.analysis_repository.create_ai_error_case(
            {
                "group_id": int(group_id), "conversation_id": conversation_id,
                "question": question, "original_answer": original_answer,
                "user_correction": user_correction, "final_result": final_result,
                "error_category": error_category, "source_signature": source_signature,
            }
        )
        return {"candidate": row, "requires_confirmation": True, "active": False}

    def confirm(self, error_case_id: int, *, final_result: str = "") -> dict[str, Any]:
        return self.analysis_repository.transition_ai_error_case(
            int(error_case_id), "CONFIRMED", final_result=final_result
        )

    def reject(self, error_case_id: int) -> dict[str, Any]:
        return self.analysis_repository.transition_ai_error_case(int(error_case_id), "REJECTED")

    def revoke(self, error_case_id: int) -> dict[str, Any]:
        return self.analysis_repository.transition_ai_error_case(int(error_case_id), "REVOKED")

    def confirmed(self, group_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
        return self.analysis_repository.list_ai_error_cases(
            int(group_id), statuses=("CONFIRMED",), limit=limit
        )


class DataCompletionAdvisorV2Service:
    def __init__(self, completeness_service) -> None:
        self.completeness_service = completeness_service

    @staticmethod
    def _minimum_inputs(missing: Sequence[str]) -> list[str]:
        priorities = (
            "伤害", "法伤", "防御", "速度", "攻修", "法修",
            "防修", "抗法", "灵饰槽位", "人物装备槽位", "宝宝资料",
        )
        result = [name for name in priorities if any(name in value for value in missing)]
        return result[:5] or list(missing)[:3]

    def build(self, group_id: int) -> dict[str, Any]:
        base = self.completeness_service.build(int(group_id))
        reminders = []
        for row in base.get("reminders") or []:
            missing = _friendly_missing(row.get("missing") or [])
            reminders.append(
                {
                    **row,
                    "missing": missing,
                    "minimum_inputs": self._minimum_inputs(missing),
                    "impact_detail": (
                        "缺少面板或修炼数字时，无法稳定比较账号短板；"
                        "缺少装备、宝宝完整属性时，不生成采购差值。"
                    ),
                    "collection_hint": "可通过AI对话字段补充或截图识别；确认前不写入正式事实。",
                }
            )
        return {**base, "version": "DATA_COMPLETION_V2", "reminders": reminders}


@dataclass(frozen=True)
class CodeRelationship:
    file: str
    symbol: str
    imports: tuple[str, ...]
    callers_hint: tuple[str, ...]


class CodeMaintenanceV2Service:
    """Read-only code search, symbol relationships and change-impact explanation."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = Path(project_root).resolve()
        self.locator = CodeInsightService(self.project_root)
        self.source_root = self.project_root / "src" / "mh_growth_assistant"

    def inspect(self, question: str, *, limit: int = 12) -> dict[str, Any]:
        located = self.locator.locate(question, limit=limit)
        relationships: list[dict[str, Any]] = []
        for hit in located.get("results") or []:
            path = self.project_root / str(hit.get("file") or "")
            imports: list[str] = []
            if path.is_file():
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                    imports = [
                        node.module or ""
                        for node in ast.walk(tree)
                        if isinstance(node, ast.ImportFrom)
                    ][:12]
                except (OSError, SyntaxError, UnicodeError):
                    imports = []
            symbol = str(hit.get("symbol") or "")
            callers: list[str] = []
            if symbol:
                for candidate in self.source_root.glob("*.py"):
                    try:
                        if candidate != path and symbol in candidate.read_text(encoding="utf-8"):
                            callers.append(str(candidate.relative_to(self.project_root)))
                    except (OSError, UnicodeError):
                        continue
                    if len(callers) >= 8:
                        break
            relationships.append(
                {
                    **hit,
                    "imports": [value for value in imports if value],
                    "possible_callers": callers,
                    "impact": (
                        "修改前应先运行本模块专项测试，再执行全量回归；"
                        "本功能只解释影响，不执行代码写入。"
                    ),
                }
            )
        return {**located, "relationships": relationships, "writes_allowed": False}


class ModelSchedulingV2Service:
    def __init__(self, analysis_repository) -> None:
        self.analysis_repository = analysis_repository

    def status(self) -> dict[str, Any]:
        profiles = self.analysis_repository.list_model_profiles()
        catalog = self.analysis_repository.list_available_models()
        usage = self.analysis_repository.list_model_usage(limit=5000)
        failovers = self.analysis_repository.list_model_failovers(limit=5000)
        by_model: dict[str, dict[str, Any]] = {}
        for row in usage:
            model_id = str(row.get("actual_model_id") or row.get("model_id") or "未记录")
            entry = by_model.setdefault(
                model_id,
                {"model_id": model_id, "calls": 0, "success": 0, "latency_ms": 0, "tokens": 0},
            )
            entry["calls"] += 1
            entry["success"] += int(bool(row.get("success")))
            entry["latency_ms"] += int(row.get("latency_ms") or 0)
            entry["tokens"] += int(row.get("total_tokens") or 0)
        statistics = []
        for entry in by_model.values():
            calls = max(1, int(entry["calls"]))
            statistics.append(
                {
                    **entry,
                    "success_rate": round(entry["success"] / calls * 100, 2),
                    "average_latency_ms": round(entry["latency_ms"] / calls),
                    "cost": "API未返回费用时不估算",
                }
            )
        return {
            "version": "MODEL_SCHEDULING_V2",
            "routing_settings": self.analysis_repository.get_model_routing_settings(),
            "profiles": profiles,
            "available_models": catalog,
            "usage_statistics": sorted(statistics, key=lambda row: -row["calls"]),
            "failover_count": len(failovers),
            "recent_failovers": failovers[:10],
            "selection_policy": "按任务复杂度、能力标签、实际成功率与延迟选择；失败时记录真实容灾。",
        }


class ProjectHealthService:
    def __init__(
        self,
        project_root: Path,
        environment_manager,
        backup_health_service,
        analysis_repository,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.environment_manager = environment_manager
        self.backup_health_service = backup_health_service
        self.analysis_repository = analysis_repository

    def build(self, environment: str) -> dict[str, Any]:
        state_path = self.project_root / "PROJECT_STATE.json"
        state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.is_file() else {}
        database = self.environment_manager.status_check(environment)
        backup = self.backup_health_service.check(environment)
        installers = sorted((self.project_root / "release" / "installer").glob("*.exe"))
        return {
            "version": "PROJECT_HEALTH_V7",
            "project_version": state.get("current_formal_version") or state.get("version") or "未记录",
            "analysis_schema_version": (
                (state.get("database_schemas") or {}).get("analysis")
                or state.get("analysis_schema_version")
            ),
            "database_integrity_ok": bool(database.get("ok")),
            "database_count": len(database.get("files") or []),
            "backup": backup,
            "latest_installer": str(installers[-1]) if installers else "",
            "analysis_counts": self.analysis_repository.database_counts(),
            "governance_files": {
                name: (self.project_root / name).is_file()
                for name in (
                    "AGENTS.md", "PROJECT_GOVERNANCE.md", "PROJECT_STATE.json",
                    "PROJECT_MAP.md", "CHANGELOG.md", "BACKUP_GUIDE.md",
                )
            },
            "read_only": True,
        }


class ActiveOperationsOrchestrator:
    """Small V7 composition root used by the home page and tests."""

    def __init__(
        self,
        *,
        daily_service,
        plan_service,
        decision_model_service,
        team_operations_service,
        asset_service,
        simulator_service,
        knowledge_service,
        completion_service,
        model_service,
        project_health_service=None,
    ) -> None:
        self.daily_service = daily_service
        self.plan_service = plan_service
        self.decision_model_service = decision_model_service
        self.team_operations_service = team_operations_service
        self.asset_service = asset_service
        self.simulator_service = simulator_service
        self.knowledge_service = knowledge_service
        self.completion_service = completion_service
        self.model_service = model_service
        self.project_health_service = project_health_service

    def build(
        self,
        group_id: int,
        *,
        environment: str = "test",
        force: bool = False,
    ) -> dict[str, Any]:
        daily = self.daily_service.build(int(group_id), force=force)
        route = self.team_operations_service.build(int(group_id), force=force)
        assets = self.asset_service.build(int(group_id))
        simulator = self.simulator_service.build(int(group_id))
        daily.setdefault("current_status", {}).update(
            {
                "current_asset_count": assets.get("current_use_count") or 0,
                "flow_asset_count": assets.get("idle_or_flow_count") or 0,
                "cash_flow": simulator.get("cash_flow") or {},
                "cash_policy": simulator.get("investment_policy") or "",
            }
        )
        return {
            "version": V7_ADVISOR_VERSION,
            "generated_at": _now(),
            "daily_briefing": daily,
            "proactive_plans": self.plan_service.sync(int(group_id), daily, route),
            "decision_model": self.decision_model_service.build(int(group_id)),
            "team_operations": route,
            "asset_decisions": assets,
            "investment_simulator": simulator,
            "knowledge_growth": self.knowledge_service.status(int(group_id)),
            "data_completion": self.completion_service.build(int(group_id)),
            "model_scheduling": self.model_service.status(),
            "project_health": (
                self.project_health_service.build(environment)
                if self.project_health_service is not None else {}
            ),
            "safety": {
                "facts_mutated": False,
                "automatic_trade": False,
                "automatic_knowledge_approval": False,
                "confirmed_profiles_only": True,
            },
        }


def format_v7_briefing(payload: Mapping[str, Any]) -> str:
    status = dict(payload.get("current_status") or {})
    cash_state = "已读取当前记录" if status.get("cash_flow") else "未形成可确认摘要"
    lines = [
        "【昨日变化】",
        *[f"• {row}" for row in (payload.get("yesterday") or {}).get("fact_changes") or ["无已确认变化"]],
        "",
        "【当前经营状态】",
        f"{status.get('stage') or '待确认'}｜健康{status.get('health_grade') or '待确认'}"
        f"｜效率{status.get('efficiency_grade') or '待确认'}"
        f"｜资料可读{status.get('readable_average') or 0}%",
        f"资产：当前使用{status.get('current_asset_count') or 0}件｜"
        f"待调配/备用{status.get('flow_asset_count') or 0}件｜"
        f"现金流：{cash_state}",
        "",
        "【最需要处理的问题】",
    ]
    for index, row in enumerate(payload.get("top_problems") or [], 1):
        lines.append(f"{index}. {row.get('problem')}｜{row.get('basis')}")
    if not payload.get("top_problems"):
        lines.append("暂无由已确认事实触发的高优先问题。")
    lines.extend(["", "【今日建议动作】"])
    for row in payload.get("today_actions") or []:
        lines.append(f"{row.get('priority')}. {row.get('action')}｜{row.get('reason')}")
    lines.extend(["", "【风险提醒】"])
    lines.extend(f"• {row}" for row in payload.get("risks") or ["暂无事实触发的风险提醒"])
    return "\n".join(lines)
