from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from .daily_decision import is_combat_account


STATUS_LABELS = {
    "NOT_STARTED": "未开始",
    "IN_PROGRESS": "进行中",
    "COMPLETED": "已完成",
    "PAUSED": "暂停",
    "CANCELLED": "取消",
}
PRIORITY_LABELS = {
    "RED": "红色·影响效率",
    "YELLOW": "黄色·建议优化",
    "GREEN": "绿色·长期规划",
}
RELATED_TYPE_BY_CATEGORY = {
    "RUNE": "EQUIPMENT",
    "EQUIPMENT": "EQUIPMENT",
    "PET_DATA": "PET",
    "PET": "PET",
    "PET_EQUIPMENT": "PET_EQUIPMENT",
    "CULTIVATION": "CULTIVATION",
    "RESOURCE": "RESOURCE",
    "DATA": "ACCOUNT",
    "HOLD": "ACCOUNT",
}


def _source_evidence(text: str) -> list[dict[str, str]]:
    values = []
    for evidence_type, evidence_id in re.findall(
        r"(snapshot_id|document_id|price_record_id|market_observation_id|investment_id):([A-Za-z0-9_-]+)",
        str(text or ""),
    ):
        values.append({"type": evidence_type, "id": evidence_id})
    return values


def _snapshot_id_from_task(task: Mapping[str, Any]) -> int | None:
    match = re.search(r"snapshot_id:(\d+)", str(task.get("source") or ""))
    return int(match.group(1)) if match else None


def _flatten_snapshot(snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    if not snapshot:
        return {}
    result: dict[str, Any] = {}
    character = snapshot.get("character") or {}
    for key in ("hp", "mp", "damage", "spell_damage", "defense", "speed"):
        if character.get(key) not in (None, ""):
            result[f"人物.{key}"] = character[key]
    cultivation = snapshot.get("cultivation") or {}
    for key, value in cultivation.items():
        if value not in (None, ""):
            result[f"修炼.{key}"] = value
    resources = snapshot.get("resources") or {}
    for key, value in resources.items():
        if value not in (None, ""):
            result[f"资源.{key}"] = value
    result["装备数量"] = len(snapshot.get("equipment") or [])
    result["宝宝数量"] = len(snapshot.get("pets") or [])
    result["宠装数量"] = len(snapshot.get("pet_equipment") or [])
    return result


class GrowthTaskService:
    """Versioned task orchestration without mutating confirmed account snapshots."""

    def __init__(self, repository, analysis_repository):
        self.repository = repository
        self.analysis_repository = analysis_repository

    @staticmethod
    def _task_scores(category: str, strategic_goal: str) -> dict[str, Any]:
        category = str(category or "OTHER").upper()
        base = {
            "RUNE": (68, 18, 12, 58),
            "CULTIVATION": (78, 28, 12, 72),
            "EQUIPMENT": (72, 62, 48, 74),
            "PET": (72, 65, 55, 72),
            "PET_EQUIPMENT": (58, 48, 35, 55),
            "PET_DATA": (25, 0, 5, 25),
            "DATA": (35, 0, 5, 35),
            "RESOURCE": (50, 20, 15, 48),
            "HOLD": (10, 0, 0, 20),
            "OTHER": (50, 50, 50, 50),
        }[category if category in {
            "RUNE", "CULTIVATION", "EQUIPMENT", "PET", "PET_EQUIPMENT",
            "PET_DATA", "DATA", "RESOURCE", "HOLD", "OTHER"
        } else "OTHER"]
        benefit, cost, risk, value = base
        goal = str(strategic_goal or "SELL_GROWTH").upper()
        if goal == "SELL_GROWTH":
            value = min(100, value + 10)
        elif goal == "PROFIT_OPERATION":
            benefit = min(100, benefit + 8)
            cost = max(0, cost - 5)
        elif goal == "LONG_TERM_USE":
            risk = max(0, risk - 5)
        priority_score = round(
            benefit * 0.35 + (100 - cost) * 0.25
            + (100 - risk) * 0.20 + value * 0.20,
            2,
        )
        if category == "HOLD":
            priority_score = 10.0
        return {
            "priority_score": priority_score,
            "benefit_score": benefit,
            "cost_score": cost,
            "risk_score": risk,
            "value_impact_score": value,
            "scoring_basis": {
                "strategic_goal": goal,
                "formula": "收益提升35% + 低成本25% + 低风险20% + 账号价值影响20%",
                "note": "仅按已确认字段评分；资料缺失不作为战斗短板。",
            },
        }

    def sync_ai_tasks(
        self,
        group_id: int,
        decision_payload: Mapping[str, Any],
        *,
        source_analysis_run_id: int | None = None,
    ) -> dict[str, Any]:
        created: list[dict[str, Any]] = []
        reused: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        previous = self.analysis_repository.list_growth_tasks(int(group_id), limit=1000)
        completed_by_key = {
            (item.get("account_id"), item.get("dedup_key")): item
            for item in previous
            if item.get("status") == "COMPLETED"
        }
        group = self.repository.get_group(int(group_id)) or {}
        strategic_goal = str(group.get("strategic_goal") or "SELL_GROWTH")
        for task in decision_payload.get("tasks") or []:
            account_id = int(task["account_id"]) if task.get("account_id") else None
            category = str(task.get("category") or "OTHER").upper()
            baseline_snapshot_id = _snapshot_id_from_task(task)
            dedup_key = "|".join(
                (
                    category,
                    re.sub(r"\s+", "", str(task.get("task") or "")),
                    re.sub(r"\s+", "", str(task.get("target") or "")),
                )
            )
            completed = completed_by_key.get((account_id, dedup_key))
            if completed and completed.get("completion_snapshot_id") == baseline_snapshot_id:
                skipped.append({"task": task, "reason": "同一确认快照下已完成"})
                continue
            scores = self._task_scores(category, strategic_goal)
            result = self.analysis_repository.add_growth_task(
                {
                    "group_id": int(group_id),
                    "account_id": account_id,
                    "task_name": str(task.get("task") or "待确认养成任务"),
                    "source_type": "AI_SUGGESTION",
                    "related_type": RELATED_TYPE_BY_CATEGORY.get(category, "OTHER"),
                    "related_ref": str(task.get("missing") or ""),
                    "priority": str(task.get("priority") or "YELLOW"),
                    "current_state": str(task.get("current_status") or ""),
                    "target_text": str(task.get("target") or "待确认目标"),
                    "estimated_cost_text": str(task.get("cost") or "待核算"),
                    "reason": str(task.get("impact") or "AI基于当前事实生成"),
                    "expected_effect": str(task.get("impact") or ""),
                    "source_evidence": _source_evidence(str(task.get("source") or "")),
                    "source_analysis_run_id": source_analysis_run_id,
                    "baseline_snapshot_id": baseline_snapshot_id,
                    "dedup_key": dedup_key,
                    **scores,
                }
            )
            (created if result.pop("created", False) else reused).append(result)
        return {"created": created, "reused": reused, "skipped": skipped}

    def create_user_task(self, group_id: int, payload: Mapping[str, Any]) -> dict[str, Any]:
        account_id = payload.get("account_id")
        baseline_snapshot_id = None
        if account_id not in (None, ""):
            snapshot = self.repository.get_latest_snapshot(int(account_id))
            baseline_snapshot_id = snapshot.get("snapshot_id") if snapshot else None
        return self.analysis_repository.add_growth_task(
            {
                "group_id": int(group_id),
                "account_id": account_id,
                "task_name": payload.get("task_name"),
                "source_type": "USER_CREATED",
                "related_type": payload.get("related_type") or "OTHER",
                "priority": payload.get("priority") or "YELLOW",
                "current_state": payload.get("current_state") or "用户创建",
                "target_text": payload.get("target_text"),
                "estimated_cost_text": payload.get("estimated_cost_text") or "待核算",
                "estimated_game_coin_wan": payload.get("estimated_game_coin_wan"),
                "reason": payload.get("reason") or "用户主动创建",
                "expected_effect": payload.get("expected_effect") or "",
                "source_evidence": payload.get("source_evidence") or [],
                "baseline_snapshot_id": baseline_snapshot_id,
                "dedup_key": payload.get("dedup_key"),
            }
        )

    @staticmethod
    def _task_match_score(
        text: str, task: Mapping[str, Any], account: Mapping[str, Any] | None
    ) -> int:
        score = 0
        compact = re.sub(r"\s+", "", text)
        task_text = re.sub(
            r"\s+", "", " ".join(
                str(task.get(key) or "")
                for key in ("task_name", "related_ref", "target_text")
            )
        )
        if account:
            name = str(account.get("character_name") or "")
            if name and (name in compact or (len(name) >= 2 and name[:2] in compact)):
                score += 6
            slot_no = account.get("slot_no")
            if slot_no and re.search(rf"(?:^|\D){int(slot_no)}号", compact):
                score += 5
        keyword_groups = (
            ("攻修", "攻击修炼"), ("法修", "法术修炼"), ("修炼",),
            ("装备", "武器", "衣服", "头盔", "项链", "腰带", "鞋子", "灵饰"),
            ("宝宝", "宠物", "召唤兽"), ("宠装", "宝宝装备"), ("符石",),
        )
        for group in keyword_groups:
            if any(token in compact for token in group) and any(token in task_text for token in group):
                score += 3
        target_number = re.search(r"(?:到|至|→|修|等级)\s*(\d+)", compact)
        if target_number and target_number.group(1) in task_text:
            score += 2
        return score

    def complete_from_text(self, group_id: int, text: str) -> dict[str, Any] | None:
        if not re.search(r"已经|已完成|完成了|做好了|提升到|升到|补齐了|搞定了", text):
            return None
        tasks = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=("NOT_STARTED", "IN_PROGRESS", "PAUSED"), limit=300
        )
        if not tasks:
            return None
        accounts = {
            int(item["account_id"]): item
            for item in self.repository.list_accounts(int(group_id))
        }
        scored = [
            (
                self._task_match_score(
                    text, task, accounts.get(int(task["account_id"])) if task.get("account_id") else None
                ),
                task,
            )
            for task in tasks
        ]
        scored.sort(key=lambda item: (-item[0], int(item[1]["growth_task_id"])))
        if not scored or scored[0][0] < 3:
            return {"matched": False, "reason": "没有找到足够匹配的进行中任务"}
        if len(scored) > 1 and scored[1][0] == scored[0][0]:
            return {
                "matched": False,
                "reason": "匹配到多个任务，需要用户明确账号或任务名称",
                "candidate_task_ids": [item[1]["growth_task_id"] for item in scored[:3]],
            }
        task = scored[0][1]
        return self.complete_task(
            int(task["growth_task_id"]), note=f"用户通过AI对话确认：{text}"
        )

    def complete_task(self, growth_task_id: int, *, note: str) -> dict[str, Any]:
        task = self.analysis_repository.get_growth_task(int(growth_task_id))
        if task is None:
            return {"matched": False, "reason": "养成任务不存在"}
        latest_snapshot = None
        if task.get("account_id"):
            latest_snapshot = self.repository.get_latest_snapshot(int(task["account_id"]))
        after_snapshot_id = latest_snapshot.get("snapshot_id") if latest_snapshot else None
        updated = self.analysis_repository.update_growth_task_status(
            int(task["growth_task_id"]),
            "COMPLETED",
            note=note,
            completion_snapshot_id=after_snapshot_id,
            evidence=(
                [{"type": "snapshot_id", "id": str(after_snapshot_id)}]
                if after_snapshot_id else []
            ),
        )
        review = self._review_completed_task(updated, latest_snapshot)
        return {"matched": True, "task": updated, "review": review}

    def _review_completed_task(
        self, task: Mapping[str, Any], latest_snapshot: Mapping[str, Any] | None
    ) -> dict[str, Any]:
        before = None
        if task.get("account_id") and task.get("baseline_snapshot_id"):
            before = self.repository.get_snapshot(
                int(task["account_id"]), int(task["baseline_snapshot_id"])
            )
        after = latest_snapshot
        before_id = before.get("snapshot_id") if before else None
        after_id = after.get("snapshot_id") if after else None
        if not after or before_id == after_id:
            actual_effect = (
                "用户已反馈任务完成，但当前账号仍是同一份确认快照；实际属性变化尚未验证。"
            )
            status = "NOT_VERIFIED"
        else:
            left = _flatten_snapshot(before)
            right = _flatten_snapshot(after)
            changes = [
                f"{key}:{left.get(key, '未记录')}→{right.get(key, '未记录')}"
                for key in sorted(set(left) | set(right))
                if left.get(key) != right.get(key)
            ]
            actual_effect = "；".join(changes[:20]) or "新快照未显示可量化字段变化"
            status = "ACHIEVED" if changes else "NOT_VERIFIED"
        review_id = self.analysis_repository.add_growth_task_review(
            {
                "growth_task_id": int(task["growth_task_id"]),
                "before_snapshot_id": before_id,
                "after_snapshot_id": after_id,
                "expected_effect": task.get("expected_effect") or "",
                "actual_effect": actual_effect,
                "result_status": status,
                "evidence": [
                    value for value in (
                        {"type": "snapshot_id", "id": str(before_id)} if before_id else None,
                        {"type": "snapshot_id", "id": str(after_id)} if after_id else None,
                    ) if value is not None
                ],
            }
        )
        return {
            "task_review_id": review_id,
            "result_status": status,
            "actual_effect": actual_effect,
            "before_snapshot_id": before_id,
            "after_snapshot_id": after_id,
        }

    def record_decision_from_text(
        self,
        group_id: int,
        text: str,
        conversation: Sequence[Mapping[str, str]],
    ) -> dict[str, Any] | None:
        match = re.search(r"(暂缓|先不|不买|不做|以后再说|采用|选择|接受|拒绝|取消)", text)
        if not match:
            return None
        prior = next(
            (
                str(item.get("content") or "").strip()
                for item in reversed(conversation)
                if item.get("role") == "assistant" and item.get("content")
            ),
            "",
        )
        if not prior:
            return None
        choice = match.group(1)
        tags = []
        if choice in {"暂缓", "先不", "不买", "不做", "以后再说"}:
            tags.append("偏好暂缓投入")
        if "最低" in text or "省钱" in text:
            tags.append("偏好低成本")
        decision_id = self.analysis_repository.add_user_decision(
            {
                "group_id": int(group_id),
                "recommendation": prior[:2000],
                "user_choice": choice,
                "reason": text,
                "preference_tags": tags,
                "evidence": [],
            }
        )
        return {"user_decision_id": decision_id, "choice": choice, "preference_tags": tags}

    def task_context(self, group_id: int) -> dict[str, Any]:
        active = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=("NOT_STARTED", "IN_PROGRESS", "PAUSED"), limit=100
        )
        completed = self.analysis_repository.list_growth_tasks(
            int(group_id), statuses=("COMPLETED",), limit=50
        )
        decisions = self.analysis_repository.list_user_decisions(int(group_id), limit=30)
        return {
            "active_tasks": active,
            "completed_tasks": completed,
            "user_decisions": decisions,
            "policy": "已完成任务若没有新确认快照，效果只标记为未验证；用户偏好仅影响方案排序，不覆盖账号事实。",
        }


def task_to_home_item(task: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "growth_task_id": task.get("growth_task_id"),
        "priority": task.get("priority") or "YELLOW",
        "priority_score": task.get("priority_score"),
        "task": task.get("task_name") or "未命名任务",
        "current_status": task.get("current_state") or STATUS_LABELS.get(
            str(task.get("status") or ""), "待确认"
        ),
        "missing": task.get("related_ref") or "",
        "target": task.get("target_text") or "待确认",
        "cost": task.get("estimated_cost_text") or "待核算",
        "impact": task.get("reason") or task.get("expected_effect") or "",
        "status": task.get("status"),
        "account_id": task.get("account_id"),
    }
