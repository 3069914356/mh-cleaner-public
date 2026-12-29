from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence


PROFILE_CATEGORIES = frozenset(
    {
        "OUTPUT_PREFERENCE",
        "INVESTMENT_STYLE",
        "GAME_STYLE",
        "ACTIVITY_INTEREST",
        "EQUIPMENT_PREFERENCE",
        "RISK_PREFERENCE",
    }
)
PROFILE_CANDIDATE_THRESHOLD = 3
PROFILE_OBSERVATION_DAYS = 180
PROFILE_DECAY_HALF_LIFE_DAYS = 180.0
PROFILE_CONTEXT_VERSION = "USER_BEHAVIOR_PROFILE_V1"


def _contains_any(text: str, tokens: Sequence[str]) -> bool:
    normalized = str(text or "").casefold()
    return any(str(token).casefold() in normalized for token in tokens)


def detect_behavior_signals(text: str) -> list[dict[str, str]]:
    """Extract conservative preference signals from one explicit user message.

    These are observations only.  They never become an active preference until
    the user confirms a generated candidate.
    """

    raw = str(text or "").strip()
    signals: list[dict[str, str]] = []
    definitions = (
        (
            "OUTPUT_PREFERENCE",
            "DETAILED_EVIDENCE_REPORT",
            "偏好详细、分项并带依据的分析报告",
            ("详细分析", "完整报告", "详细报告", "展开说明", "逐项分析"),
        ),
        (
            "INVESTMENT_STYLE",
            "LOW_COST_GAME_COIN_LOOP",
            "优先低成本、性价比和游戏币自循环方案",
            ("低成本", "性价比", "零人民币", "不投人民币", "游戏币循环", "省钱"),
        ),
        (
            "GAME_STYLE",
            "EFFICIENCY_AND_RESALE",
            "优先五开效率、低成本养号和未来出售价值",
            ("效率", "养号出售", "账号价值", "五开收益"),
        ),
        (
            "ACTIVITY_INTEREST",
            "ACTIVITY_VALUE_AND_FIT",
            "优先关注高奖励活动及当前五开的活动适配性",
            ("活动", "周末任务", "高奖励", "今天适合做什么", "明日活动"),
        ),
        (
            "EQUIPMENT_PREFERENCE",
            "EQUIPMENT_FIT_AND_VALUE",
            "优先获得装备适配、替换差值和购买价值分析",
            ("装备", "武器", "项链", "鞋子", "灵饰", "宝石", "符石"),
        ),
        (
            "RISK_PREFERENCE",
            "CAUTIOUS_INVESTMENT",
            "偏好谨慎投入、先看风险并保留运营资金",
            ("暂缓", "先不买", "不买", "拒绝", "风险", "保守"),
        ),
    )
    for category, key, preference, tokens in definitions:
        if _contains_any(raw, tokens):
            signals.append(
                {
                    "category": category,
                    "preference_key": key,
                    "preference": preference,
                }
            )
    return signals


def _parse_time(value: Any) -> datetime:
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class UserBehaviorProfileService:
    """Confirmed-only preference memory layered on top of existing AI memory."""

    def __init__(self, analysis_repository):
        self.repository = analysis_repository

    def observe_message(
        self,
        group_id: int,
        text: str,
        *,
        conversation_id: str = "",
        message_id: int | None = None,
    ) -> list[dict[str, Any]]:
        raw = str(text or "").strip()
        if not raw:
            return []
        source_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        candidates: list[dict[str, Any]] = []
        for signal in detect_behavior_signals(raw):
            self.repository.add_user_behavior_observation(
                {
                    "group_id": int(group_id),
                    "conversation_id": str(conversation_id or ""),
                    "message_id": message_id,
                    "category": signal["category"],
                    "preference_key": signal["preference_key"],
                    "source_text": raw,
                    "source_hash": source_hash,
                }
            )
            observations = self.repository.list_user_behavior_observations(
                int(group_id),
                category=signal["category"],
                preference_key=signal["preference_key"],
                since_days=PROFILE_OBSERVATION_DAYS,
                limit=20,
            )
            if len(observations) < PROFILE_CANDIDATE_THRESHOLD:
                continue
            existing = self.repository.list_user_behavior_profiles(
                int(group_id),
                statuses=("PENDING", "ACTIVE"),
                category=signal["category"],
            )
            if any(row.get("preference_key") == signal["preference_key"] for row in existing):
                continue
            support = len(observations)
            confidence = min(0.95, 0.68 + 0.07 * support)
            profile_id = self.repository.create_user_behavior_profile_candidate(
                {
                    "group_id": int(group_id),
                    **signal,
                    "confidence": confidence,
                    "source": "AI_CHAT_REPEATED_BEHAVIOR",
                    "support_count": support,
                    "evidence": [
                        {
                            "observation_id": row.get("observation_id"),
                            "message_id": row.get("message_id"),
                            "conversation_id": row.get("conversation_id"),
                            "created_time": row.get("created_time"),
                            "source_hash": row.get("source_hash"),
                        }
                        for row in observations[:10]
                    ],
                }
            )
            candidate = self.repository.get_user_behavior_profile(profile_id)
            if candidate and candidate.get("status") == "PENDING":
                candidates.append(candidate)
        return candidates

    def confirm(self, profile_id: int, *, note: str = "用户在AI对话确认卡中明确确认") -> dict[str, Any]:
        return self.repository.transition_user_behavior_profile(
            int(profile_id), "CONFIRM", note=note
        )

    def reject(self, profile_id: int, *, note: str = "用户拒绝保存该长期偏好") -> dict[str, Any]:
        return self.repository.transition_user_behavior_profile(
            int(profile_id), "REJECT", note=note
        )

    def revoke(self, profile_id: int, *, note: str = "用户撤销已确认长期偏好") -> dict[str, Any]:
        return self.repository.transition_user_behavior_profile(
            int(profile_id), "REVOKE", note=note
        )

    def active_profiles(self, group_id: int) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        profiles = self.repository.list_user_behavior_profiles(
            int(group_id), statuses=("ACTIVE",)
        )
        observations = self.repository.list_user_behavior_observations(
            int(group_id), since_days=3650, limit=1000
        )
        latest: dict[tuple[str, str], datetime] = {}
        for row in observations:
            key = (str(row.get("category") or ""), str(row.get("preference_key") or ""))
            seen = _parse_time(row.get("created_time"))
            if key not in latest or seen > latest[key]:
                latest[key] = seen
        result: list[dict[str, Any]] = []
        for profile in profiles:
            key = (str(profile.get("category") or ""), str(profile.get("preference_key") or ""))
            anchor = latest.get(key, _parse_time(profile.get("confirmed_time") or profile.get("created_time")))
            age_days = max(0.0, (now - anchor).total_seconds() / 86400.0)
            factor = math.pow(0.5, age_days / PROFILE_DECAY_HALF_LIFE_DAYS)
            item = dict(profile)
            item["effective_confidence"] = round(float(profile.get("confidence") or 0) * factor, 4)
            item["decay_factor"] = round(factor, 4)
            item["last_observed_time"] = anchor.isoformat()
            item["influence_scope"] = ["建议排序", "表达方式", "提醒优先级"]
            result.append(item)
        return result

    def analysis_context_summary(self, group_id: int) -> dict[str, Any]:
        profiles = self.active_profiles(int(group_id))
        return {
            "context_type": PROFILE_CONTEXT_VERSION,
            "confirmed_only": True,
            "profiles": profiles,
            "profile_count": len(profiles),
            "policy": (
                "只能影响建议排序、表达方式和提醒优先级；"
                "不得修改账号事实、数据库事实或游戏规则。"
            ),
        }

    @staticmethod
    def apply_advice_ordering(
        priorities: Sequence[Mapping[str, Any]],
        summary: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        profiles = [dict(row) for row in summary.get("profiles") or []]
        keys = {str(row.get("preference_key") or "") for row in profiles}

        def score(indexed: tuple[int, Mapping[str, Any]]) -> tuple[float, int]:
            index, row = indexed
            text = f"{row.get('project', '')} {row.get('reason', '')}"
            boost = 0.0
            if "LOW_COST_GAME_COIN_LOOP" in keys and _contains_any(
                text, ("低成本", "游戏币", "储备金", "现金流", "修炼")
            ):
                boost += 3.0
            if "EQUIPMENT_FIT_AND_VALUE" in keys and _contains_any(
                text, ("装备", "武器", "项链", "鞋子", "灵饰")
            ):
                boost += 2.0
            if "CAUTIOUS_INVESTMENT" in keys and _contains_any(
                text, ("风险", "先确认", "暂缓", "保留", "核对")
            ):
                boost += 2.5
            return (-boost, index)

        return [dict(row) for _, row in sorted(enumerate(priorities), key=score)]

    def activity_interest(self, group_id: int, activity: Mapping[str, Any]) -> dict[str, Any]:
        profiles = [
            row for row in self.active_profiles(int(group_id))
            if row.get("category") == "ACTIVITY_INTEREST"
        ]
        if not profiles:
            return {"weight": 0.0, "reason": "", "profile_ids": []}
        text = " ".join(
            str(activity.get(key) or "")
            for key in ("activity_name", "reward_level", "reward_summary", "activity_type")
        )
        weight = max(float(row.get("effective_confidence") or 0) for row in profiles)
        if _contains_any(text, ("周末", "高奖励", "S")):
            weight += 0.25
        return {
            "weight": round(min(weight, 1.5), 4),
            "reason": "已确认的活动兴趣仅提高提醒排序",
            "profile_ids": [int(row["profile_id"]) for row in profiles],
        }
