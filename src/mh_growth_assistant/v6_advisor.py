from __future__ import annotations

import ast
import hashlib
import json
import re
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence


V6_ADVISOR_VERSION = "V6_SMART_ADVISOR_1"
_ACTIVE_TASK_STATUSES = ("NOT_STARTED", "IN_PROGRESS", "PAUSED")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _compact(value: Any, limit: int = 240) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _signature(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _as_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


class DailyBossBriefingService:
    """Persisted boss-facing daily briefing composed from existing services."""

    def __init__(
        self,
        analysis_repository,
        advisor_context_service,
        diagnostic_service,
        growth_task_service,
        *,
        activity_reminder_service=None,
    ) -> None:
        self.analysis_repository = analysis_repository
        self.advisor_context_service = advisor_context_service
        self.diagnostic_service = diagnostic_service
        self.growth_task_service = growth_task_service
        self.activity_reminder_service = activity_reminder_service

    @staticmethod
    def _yesterday_changes(context: Mapping[str, Any], target: date) -> list[str]:
        previous = target - timedelta(days=1)
        recent = dict(context.get("recent_changes") or {})
        lines: list[str] = []
        for item in recent.get("fact_updates") or []:
            if _as_date(item.get("confirmed_at")) == previous:
                lines.append(_compact(item.get("summary") or "账号事实已更新"))
        for item in recent.get("investments") or []:
            when = item.get("completed_at") or item.get("investment_date") or item.get("created_at")
            if _as_date(when) == previous:
                lines.append(_compact(item.get("summary") or item.get("description") or "投资记录已更新"))
        return list(dict.fromkeys(line for line in lines if line))[:8]

    @staticmethod
    def _missing_reminders(diagnostic: Mapping[str, Any]) -> list[dict[str, Any]]:
        reminders: list[dict[str, Any]] = []
        for account in diagnostic.get("accounts") or []:
            slot = account.get("slot_no")
            name = account.get("character_name") or "未命名"
            missing: list[str] = []
            for section in ("person", "cultivation"):
                missing.extend(
                    str(value) for value in (account.get(section) or {}).get("missing_fields") or []
                )
            equipment = account.get("equipment") or {}
            if (equipment.get("character_equipment") or {}).get("known", 0) < 6:
                missing.append("人物装备槽位")
            if (equipment.get("accessories") or {}).get("known", 0) < 4:
                missing.append("灵饰槽位")
            if int((account.get("pets") or {}).get("count") or 0) == 0:
                missing.append("宝宝资料")
            if missing:
                reminders.append(
                    {
                        "account_id": account.get("account_id"),
                        "slot_no": slot,
                        "account": f"{slot}号{name}",
                        "completeness": float(account.get("ai_readable_percent") or 0),
                        "missing": list(dict.fromkeys(missing))[:10],
                        "impact": "缺失项会降低装备、宝宝、修炼或投资比较的可靠度",
                        "suggestion": "优先补充会直接影响当前决策的数字；未提及字段保持原值",
                    }
                )
        return sorted(reminders, key=lambda row: (row["completeness"], row.get("slot_no") or 99))

    def build(
        self,
        group_id: int,
        *,
        target_date: date | None = None,
        force: bool = False,
        generation_reason: str = "DAILY_STARTUP",
    ) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        context = self.advisor_context_service.build(
            int(group_id),
            question="生成每日老板汇报",
            route_type="TEAM_ANALYSIS",
            force=force,
        )
        source_signature = str(context.get("source_signature") or _signature(context))
        if not force:
            existing = self.analysis_repository.list_daily_boss_briefings(
                int(group_id), limit=20
            )
            match = next(
                (
                    row for row in existing
                    if row.get("report_date") == target.isoformat()
                    and row.get("source_signature") == source_signature
                ),
                None,
            )
            if match is not None:
                result = dict(match.get("payload") or {})
                result["cache_hit"] = True
                result["briefing_id"] = match.get("briefing_id")
                return result

        diagnostic = self.diagnostic_service.diagnose_group(int(group_id))
        missing = self._missing_reminders(diagnostic)
        summary = dict(context.get("daily_advisor_summary") or {})
        active_tasks = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=_ACTIVE_TASK_STATUSES, limit=20
        )
        activities: dict[str, Any] = {}
        if self.activity_reminder_service is not None:
            try:
                activities = self.activity_reminder_service.build(int(group_id), target)
            except Exception as exc:
                activities = {"warning": f"活动来源读取失败：{exc}", "today": []}
        recommendations = list(summary.get("recommendations") or [])[:3]
        payload = {
            "version": V6_ADVISOR_VERSION,
            "group_id": int(group_id),
            "report_date": target.isoformat(),
            "generated_at": _now(),
            "source_signature": source_signature,
            "yesterday_changes": self._yesterday_changes(context, target)
            or ["昨日没有已确认的账号事实或投资变化"],
            "current_account_status": {
                "health_grade": summary.get("health_grade") or "待确认",
                "health_score": int(summary.get("health_score") or 0),
                "efficiency_grade": summary.get("efficiency_grade") or "待确认",
                "efficiency_score": int(summary.get("efficiency_score") or 0),
                "stage": context.get("current_growth_stage") or "当前事实确认期",
                "account_count": (context.get("account_facts") or {}).get("account_count") or 0,
                "readable_average": float(diagnostic.get("average_readable_percent") or 0),
            },
            "maximum_problem": summary.get("current_max_issue")
            or "尚未从已确认事实形成可排序短板",
            "today_advice": recommendations,
            "risk_reminders": list(summary.get("important_reminders") or [])[:5],
            "pending_items": [
                {
                    "task_id": row.get("growth_task_id"),
                    "title": row.get("task_name"),
                    "status": row.get("status"),
                    "priority": row.get("priority"),
                }
                for row in active_tasks[:6]
            ],
            "data_completeness_reminders": missing[:6],
            "activity_recommendations": [
                {
                    "name": row.get("activity_name"),
                    "reward": row.get("reward_level"),
                    "fit": row.get("account_fit"),
                    "reason": row.get("account_fit_reason"),
                }
                for row in list(activities.get("today") or [])[:5]
            ],
            "safety": "只读账号事实；建议与提醒不会自动修改账号、资产或正式知识。",
        }
        saved = self.analysis_repository.save_daily_boss_briefing(
            {
                "group_id": int(group_id),
                "report_date": target.isoformat(),
                "source_signature": source_signature,
                "payload": payload,
                "generation_reason": generation_reason,
            }
        )
        payload["briefing_id"] = saved.get("briefing_id")
        payload["cache_hit"] = False
        return payload

    def history(self, group_id: int, *, limit: int = 31) -> list[dict[str, Any]]:
        return self.analysis_repository.list_daily_boss_briefings(int(group_id), limit=limit)


class ExecutionPlanService:
    """AI-created execution plan facade over the existing growth-task lifecycle."""

    def __init__(self, growth_task_service, analysis_repository) -> None:
        self.growth_task_service = growth_task_service
        self.analysis_repository = analysis_repository

    def sync_from_briefing(self, briefing: Mapping[str, Any]) -> dict[str, Any]:
        tasks = []
        for index, advice in enumerate(briefing.get("today_advice") or [], 1):
            project = str(advice.get("project") or "").strip()
            if not project:
                continue
            tasks.append(
                {
                    "category": "OTHER",
                    "task": project,
                    "target": project,
                    "priority": "RED" if index == 1 else "YELLOW",
                    "impact": str(advice.get("reason") or "来自每日老板汇报"),
                    "source": f"V6每日老板汇报 briefing_id:{briefing.get('briefing_id') or ''}",
                    "current_status": "等待用户决定是否执行",
                    "cost": "待核算",
                }
            )
        for reminder in list(briefing.get("data_completeness_reminders") or [])[:2]:
            tasks.append(
                {
                    "account_id": reminder.get("account_id"),
                    "category": "DATA",
                    "task": f"补充{reminder.get('account')}关键资料",
                    "target": "、".join(reminder.get("missing") or []) or "补充关键字段",
                    "priority": "YELLOW",
                    "impact": reminder.get("impact") or "提高后续分析可靠度",
                    "source": "V6资料完整度主动提醒",
                    "current_status": "仅创建执行计划，不修改账号事实",
                    "cost": "无需游戏币",
                }
            )
        if not tasks:
            return {"created": [], "reused": [], "skipped": []}
        return self.growth_task_service.sync_ai_tasks(
            int(briefing["group_id"]), {"tasks": tasks}
        )

    def list_active(self, group_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
        return self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=_ACTIVE_TASK_STATUSES, limit=limit
        )

    def history(self, group_id: int, *, limit: int = 300) -> list[dict[str, Any]]:
        return self.analysis_repository.list_growth_tasks(int(group_id), limit=limit)

    def transition(self, task_id: int, action: str, *, note: str = "") -> dict[str, Any]:
        status = {
            "START": "IN_PROGRESS",
            "COMPLETE": "COMPLETED",
            "CANCEL": "CANCELLED",
            "DEFER": "PAUSED",
            "RESUME": "IN_PROGRESS",
        }.get(str(action or "").upper())
        if not status:
            raise ValueError("执行计划操作不合法")
        if status == "COMPLETED":
            result = self.growth_task_service.complete_task(
                int(task_id), note=note or "用户确认已完成"
            )
            return dict(result.get("task") or result)
        return self.analysis_repository.update_growth_task_status(
            int(task_id), status, note=note or f"V6执行计划：{action}"
        )


class AssetAllocationCenterService:
    """Read-only decision center over stable asset IDs and existing flow reports."""

    def __init__(self, asset_flow_service) -> None:
        self.asset_flow_service = asset_flow_service

    def build(self, group_id: int) -> dict[str, Any]:
        current = self.asset_flow_service.asset_repository.list_current(group_id=int(group_id))
        team_assets = self.asset_flow_service.runtime_repository.list_team_assets(
            int(group_id), limit=1000
        )
        decisions = self.asset_flow_service.runtime_repository.list_asset_allocation_decisions(
            int(group_id), limit=500
        )
        latest_by_asset: dict[str, dict[str, Any]] = {}
        for row in decisions:
            latest_by_asset.setdefault(str(row.get("asset_id") or ""), row)
        findings: list[dict[str, Any]] = []
        for asset in team_assets:
            status = str(asset.get("status") or "")
            if status == "CURRENT_USE":
                continue
            stable_id = str(asset.get("source_key") or f"team_asset:{asset.get('team_asset_id')}")
            decision = latest_by_asset.get(stable_id, {})
            if status in {"RECOMMENDED"} or decision.get("recommended_account_id"):
                action = "跨账号调配"
            elif status in {"SELL", "SOLD"}:
                action = "出售" if status == "SELL" else "已出售"
            else:
                action = "仓库备用"
            findings.append(
                {
                    "asset_id": stable_id,
                    "name": asset.get("item_name") or "未命名资产",
                    "asset_type": asset.get("asset_type"),
                    "status": status,
                    "suitable_account_id": decision.get("recommended_account_id")
                    or asset.get("recommended_account_id"),
                    "improvement": "没有完整前后属性和已审核公式时不计算数字收益",
                    "recommended_action": action,
                    "reason": decision.get("recommendation_text")
                    or asset.get("notes")
                    or "保留稳定资产ID，等待用户确认流转",
                }
            )
        return {
            "group_id": int(group_id),
            "generated_at": _now(),
            "current_use_count": len(current),
            "team_asset_count": len(team_assets),
            "idle_or_flow_count": len(findings),
            "discoveries": findings,
            "allocation_history": decisions[:20],
            "decision_order": ["继续使用", "转移其他账号", "仓库备用", "出售"],
            "safety": "只生成调配建议，不自动装备、交易、出售或修改资产状态。",
        }


class CompletenessReminderService:
    def __init__(self, diagnostic_service) -> None:
        self.diagnostic_service = diagnostic_service

    def build(self, group_id: int) -> dict[str, Any]:
        diagnostic = self.diagnostic_service.diagnose_group(int(group_id))
        reminders = DailyBossBriefingService._missing_reminders(diagnostic)
        return {
            "group_id": int(group_id),
            "average_readable_percent": diagnostic.get("average_readable_percent") or 0,
            "account_count": diagnostic.get("account_count") or 0,
            "reminders": reminders,
            "summary": (
                f"平均可读取{diagnostic.get('average_readable_percent') or 0}%｜"
                f"{len(reminders)}个账号仍有影响分析的缺失项"
            ),
        }


class GrowthPeriodReportService:
    def __init__(self, repository, analysis_repository, advisor_context_service) -> None:
        self.repository = repository
        self.analysis_repository = analysis_repository
        self.advisor_context_service = advisor_context_service

    @staticmethod
    def _bounds(target: date, period_type: str) -> tuple[date, date]:
        if period_type == "WEEK":
            return target - timedelta(days=6), target
        return target.replace(day=1), target

    @staticmethod
    def _character_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        before_character = dict(before.get("character") or {})
        after_character = dict(after.get("character") or {})
        for key in ("level", "hp", "mp", "damage", "spell_damage", "defense", "speed"):
            old, new = before_character.get(key), after_character.get(key)
            if old not in (None, "") and new not in (None, "") and old != new:
                result[key] = {"before": old, "after": new}
        return result

    def build(
        self,
        group_id: int,
        *,
        period_type: str,
        target_date: date | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        normalized = str(period_type or "").upper()
        if normalized not in {"WEEK", "MONTH"}:
            raise ValueError("报告类型只能是WEEK或MONTH")
        target = target_date or datetime.now().astimezone().date()
        start, end = self._bounds(target, normalized)
        accounts = self.repository.list_accounts(int(group_id))
        changes: list[dict[str, Any]] = []
        signature_rows: list[Any] = []
        for account in accounts:
            headers = [
                row for row in self.repository.list_snapshots(int(account["account_id"]))
                if (_as_date(row.get("confirmed_at") or row.get("created_at")) or date.min) <= end
            ]
            headers.sort(key=lambda row: (str(row.get("confirmed_at") or row.get("created_at") or ""), int(row["snapshot_id"])))
            if not headers:
                continue
            in_period = [
                row for row in headers
                if start <= (_as_date(row.get("confirmed_at") or row.get("created_at")) or date.min) <= end
            ]
            before_header = next(
                (
                    row for row in reversed(headers)
                    if (_as_date(row.get("confirmed_at") or row.get("created_at")) or date.min) < start
                ),
                headers[0],
            )
            after_header = in_period[-1] if in_period else headers[-1]
            before = self.repository.get_snapshot(int(account["account_id"]), int(before_header["snapshot_id"])) or {}
            after = self.repository.get_snapshot(int(account["account_id"]), int(after_header["snapshot_id"])) or {}
            signature_rows.append((account["account_id"], before_header["snapshot_id"], after_header["snapshot_id"]))
            changes.append(
                {
                    "account_id": account.get("account_id"),
                    "slot_no": account.get("slot_no"),
                    "character_name": account.get("character_name"),
                    "snapshot_count": len(in_period),
                    "character_changes": self._character_delta(before, after),
                    "equipment_count_change": len(after.get("equipment") or []) - len(before.get("equipment") or []),
                    "pet_count_change": len(after.get("pets") or []) - len(before.get("pets") or []),
                    "changed_sections": list(
                        dict.fromkeys(
                            value
                            for row in in_period
                            for value in str(row.get("changed_sections") or "").split(",")
                            if value
                        )
                    ),
                }
            )
        context = self.advisor_context_service.build(
            int(group_id), question="生成成长周报月报", route_type="TEAM_ANALYSIS"
        )
        investments = [
            row for row in self.repository.list_investments(int(group_id))
            if start <= (_as_date(row.get("investment_date") or row.get("created_at")) or date.min) <= end
        ]
        signature = _signature(
            {"snapshots": signature_rows, "investments": [row.get("investment_id") for row in investments]}
        )
        if not force:
            existing = self.analysis_repository.list_growth_period_reports(
                int(group_id), period_type=normalized, limit=20
            )
            match = next(
                (
                    row for row in existing
                    if row.get("period_start") == start.isoformat()
                    and row.get("period_end") == end.isoformat()
                    and row.get("source_signature") == signature
                ),
                None,
            )
            if match is not None:
                result = dict(match.get("payload") or {})
                result["cache_hit"] = True
                return result
        summary = dict(context.get("daily_advisor_summary") or {})
        payload = {
            "version": V6_ADVISOR_VERSION,
            "group_id": int(group_id),
            "period_type": normalized,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "generated_at": _now(),
            "account_changes": changes,
            "investment_changes": [
                {
                    "investment_id": row.get("investment_id"),
                    "category": row.get("category"),
                    "description": row.get("description"),
                    "game_coin": row.get("game_coin_cost_wan"),
                }
                for row in investments
            ],
            "efficiency": {
                "grade": summary.get("efficiency_grade"),
                "score": summary.get("efficiency_score"),
            },
            "next_stage_plan": list(summary.get("recommendations") or [])[:3],
            "risks": list(summary.get("important_reminders") or [])[:5],
            "source_signature": signature,
            "safety": "只比较已确认快照和投资记录；没有数值时不推测变化。",
        }
        self.analysis_repository.save_growth_period_report(
            {
                "group_id": int(group_id), "period_type": normalized,
                "period_start": start.isoformat(), "period_end": end.isoformat(),
                "source_signature": signature, "payload": payload,
            }
        )
        payload["cache_hit"] = False
        return payload


class AIFeedbackLearningService:
    """Feedback audit with an explicit confirmation gate for personal experience."""

    def __init__(self, analysis_repository) -> None:
        self.analysis_repository = analysis_repository

    def record(
        self,
        *,
        group_id: int,
        feedback_type: str,
        question: str,
        answer: str,
        correction_text: str = "",
        error_category: str = "",
        conversation_id: str = "",
        message_id: int | None = None,
        source_signature: str = "",
    ) -> dict[str, Any]:
        normalized = str(feedback_type or "").upper()
        will_create = normalized == "INACCURATE" and bool(str(correction_text).strip())
        feedback = self.analysis_repository.record_ai_answer_feedback(
            {
                "group_id": int(group_id), "conversation_id": conversation_id,
                "message_id": message_id, "feedback_type": normalized,
                "question": question, "answer_excerpt": answer,
                "correction_text": correction_text, "error_category": error_category,
                "source_signature": source_signature,
                "status": "CANDIDATE_CREATED" if will_create else "RECORDED",
            }
        )
        candidate = None
        if will_create:
            candidate = self.analysis_repository.create_personal_experience(
                {
                    "group_id": int(group_id), "feedback_id": feedback["feedback_id"],
                    "title": f"用户纠正：{_compact(question, 80) or 'AI回答'}",
                    "content": str(correction_text).strip(),
                    "category": error_category or "USER_CORRECTION",
                    "confidence": 0.7, "source": "AI_FEEDBACK",
                    "source_signature": source_signature,
                }
            )
        return {
            "feedback": feedback,
            "experience_candidate": candidate,
            "requires_confirmation": candidate is not None,
            "facts_mutated": False,
        }

    def confirm(self, experience_id: int) -> dict[str, Any]:
        return self.analysis_repository.set_personal_experience_status(
            int(experience_id), "CONFIRMED"
        )

    def reject(self, experience_id: int) -> dict[str, Any]:
        return self.analysis_repository.set_personal_experience_status(
            int(experience_id), "REJECTED"
        )

    def revoke(self, experience_id: int) -> dict[str, Any]:
        return self.analysis_repository.set_personal_experience_status(
            int(experience_id), "REVOKED"
        )


class KnowledgeGrowthService:
    """One view over formal, candidate and confirmed personal-experience layers."""

    def __init__(
        self,
        analysis_repository,
        runtime_repository,
        knowledge_management_service,
        knowledge_repository,
    ) -> None:
        self.analysis_repository = analysis_repository
        self.runtime_repository = runtime_repository
        self.knowledge_management_service = knowledge_management_service
        self.knowledge_repository = knowledge_repository

    def status(self, group_id: int) -> dict[str, Any]:
        import sqlite3

        formal_count = 0
        path = Path(self.knowledge_repository.database_path)
        if path.is_file():
            uri = f"file:{path.as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                row = connection.execute(
                    "SELECT COUNT(*) FROM knowledge_documents"
                ).fetchone()
                formal_count = int(row[0]) if row else 0
        pending = self.runtime_repository.count_knowledge_candidates(statuses=("PENDING",))
        experiences = self.analysis_repository.list_personal_experiences(
            int(group_id), limit=5000
        )
        return {
            "formal_knowledge_count": formal_count,
            "candidate_knowledge_count": pending,
            "personal_experience_pending": sum(row.get("status") == "PENDING" for row in experiences),
            "personal_experience_confirmed": sum(row.get("status") == "CONFIRMED" for row in experiences),
            "policy": "发现资料先进入候选；用户确认后才能成为正式知识或有效个人经验。",
        }

    def submit_candidate(
        self, *, title: str, content: str, source_path: str = "", trust_level: str = "C"
    ) -> Any:
        return self.knowledge_management_service.analyze_text(
            title=title, content=content, source_path=source_path,
            source_modified_at=_now(), file_type="TEXT", trust_level=trust_level,
        )


class ActivityAdvisorV6Service:
    def __init__(self, activity_reminder_service) -> None:
        self.activity_reminder_service = activity_reminder_service

    def build(self, group_id: int, *, target_date: date | None = None) -> dict[str, Any]:
        payload = self.activity_reminder_service.build(int(group_id), target_date)
        today = list(payload.get("today") or [])
        recommended = [
            row for row in today
            if str(row.get("account_fit") or "") not in {"不推荐", "NOT_RECOMMENDED"}
        ]
        not_recommended = [row for row in today if row not in recommended]
        return {
            **payload,
            "decision_title": "今天应该做什么",
            "recommended": recommended,
            "not_recommended": not_recommended,
            "decision_reason": "先按活动真实开放状态，再按当前五开适配、奖励等级和已确认兴趣排序。",
        }


@dataclass(frozen=True)
class CodeInsight:
    file: str
    symbol: str
    role: str
    impact: str
    line: int


class CodeInsightService:
    """Read-only, allowlisted project code locator for non-programmers."""

    _aliases = {
        "模型路由": ("model_router", "AIModelRouter"),
        "聊天": ("advisor_chat", "AdvisorChatService"),
        "账号事实": ("repository", "GrowthRepository"),
        "资产流转": ("asset_flow", "TeamAssetFlowService"),
        "每日活动": ("daily_activity", "DailyActivityService"),
        "知识管理": ("knowledge_management", "KnowledgeManagementService"),
        "备份": ("data_environment", "DataEnvironmentManager"),
    }

    def __init__(self, project_root: Path) -> None:
        self.project_root = Path(project_root).resolve()
        self.source_root = (self.project_root / "src" / "mh_growth_assistant").resolve()

    def _safe_python_files(self) -> list[Path]:
        return [
            path for path in self.source_root.glob("*.py")
            if path.is_file() and path.stat().st_size <= 2_000_000
        ]

    def locate(self, question: str, *, limit: int = 8) -> dict[str, Any]:
        text = str(question or "").strip()
        tokens = [token for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]+|[\u4e00-\u9fff]{2,}", text)]
        for alias, pair in self._aliases.items():
            if alias in text:
                tokens.extend(pair)
        hits: list[CodeInsight] = []
        for path in self._safe_python_files():
            source = path.read_text(encoding="utf-8")
            if tokens and not any(token.casefold() in source.casefold() or token.casefold() in path.stem.casefold() for token in tokens):
                continue
            try:
                tree = ast.parse(source)
            except SyntaxError:
                continue
            for node in tree.body:
                if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                haystack = f"{path.stem} {node.name} {ast.get_docstring(node) or ''}".casefold()
                score = sum(token.casefold() in haystack for token in tokens)
                if score <= 0:
                    continue
                kind = "服务类" if isinstance(node, ast.ClassDef) else "函数"
                hits.append(
                    CodeInsight(
                        file=str(path.relative_to(self.project_root)), symbol=node.name,
                        role=f"{kind}：{_compact(ast.get_docstring(node) or '负责该模块的具体业务处理', 120)}",
                        impact="修改这里可能影响调用它的页面或服务；修改前应先运行该模块专项测试和完整回归。",
                        line=int(getattr(node, "lineno", 1)),
                    )
                )
        unique: list[CodeInsight] = []
        seen: set[tuple[str, str]] = set()
        for row in hits:
            key = (row.file, row.symbol)
            if key not in seen:
                seen.add(key)
                unique.append(row)
        return {
            "question": text,
            "results": [row.__dict__ for row in unique[: max(1, int(limit))]],
            "read_only": True,
            "plain_language": True,
        }


class BackupHealthService:
    """Reminder and recovery readiness over the existing DataEnvironmentManager."""

    def __init__(self, environment_manager, project_root: Path) -> None:
        self.environment_manager = environment_manager
        self.project_root = Path(project_root).resolve()

    def check(self, environment: str, *, now: datetime | None = None) -> dict[str, Any]:
        checked = now or datetime.now().astimezone()
        status = self.environment_manager.status_check(environment)
        backup_root = self.environment_manager.backup_root / str(environment)
        backups = sorted(
            (path for path in backup_root.glob("*") if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        ) if backup_root.is_dir() else []
        latest = backups[0] if backups else None
        age_days = None
        if latest is not None:
            modified = datetime.fromtimestamp(latest.stat().st_mtime, tz=checked.tzinfo)
            age_days = max(0, (checked.date() - modified.date()).days)
        snapshots_root = self.project_root / "backup" / "project_versions"
        snapshots = sorted(
            (path for path in snapshots_root.glob("*") if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        ) if snapshots_root.is_dir() else []
        return {
            "environment": environment,
            "database_integrity_ok": bool(status.get("ok")),
            "database_count": len(status.get("files") or []),
            "latest_database_backup": str(latest or ""),
            "backup_age_days": age_days,
            "backup_reminder": (
                "尚无备份，建议先创建" if latest is None else
                "备份超过7天，建议更新" if age_days is not None and age_days >= 7 else
                "备份状态正常"
            ),
            "latest_project_archive": str(snapshots[0] if snapshots else ""),
            "recovery_check": (
                "可进入现有备份恢复页核验；正式恢复仍必须由用户明确确认。"
            ),
            "second_backup_system_created": False,
        }


def format_boss_briefing(payload: Mapping[str, Any]) -> str:
    status = dict(payload.get("current_account_status") or {})
    lines = [
        "【昨日变化】",
        *[f"• {row}" for row in payload.get("yesterday_changes") or ["无已确认变化"]],
        "",
        "【当前账号状态】",
        f"{status.get('stage') or '待确认'}｜健康{status.get('health_grade') or '待确认'}"
        f"｜效率{status.get('efficiency_grade') or '待确认'}｜资料可读{status.get('readable_average') or 0}%",
        "",
        "【最大问题】",
        str(payload.get("maximum_problem") or "尚未形成可排序短板"),
        "",
        "【今日建议】",
    ]
    for index, row in enumerate(payload.get("today_advice") or [], 1):
        lines.append(f"{index}. {row.get('project') or '待确认'}｜{row.get('reason') or '等待依据'}")
    if not payload.get("today_advice"):
        lines.append("当前没有来自确认事实的新增建议。")
    lines.extend(["", "【风险提醒】"])
    lines.extend(f"• {row}" for row in payload.get("risk_reminders") or ["暂无事实触发风险"])
    lines.extend(["", "【待处理事项】"])
    lines.extend(
        f"• {row.get('title')}（{row.get('status')}）"
        for row in payload.get("pending_items") or []
    )
    if not payload.get("pending_items"):
        lines.append("暂无执行计划。")
    return "\n".join(lines)
