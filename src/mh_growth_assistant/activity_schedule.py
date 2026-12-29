from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from .analysis_database import connect_analysis_database
from .analysis_repository import AnalysisRepository
from .daily_activity import ActivityFactStore
from .repository import ValidationError


RULE_SOURCE_URL = "user-confirmed://weekly-activity-table-v2"
RULE_SOURCE_TITLE = "用户提供《梦幻西游电脑版完整周活动总表》V2"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(_json(dict(payload)).encode("utf-8")).hexdigest()


def _decode(row: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(row)
    result["weekdays"] = list(json.loads(str(result.pop("weekdays_json", "[]"))))
    result["time_windows"] = list(
        json.loads(str(result.pop("time_windows_json", "[]")))
    )
    result["week_of_month"] = list(
        json.loads(str(result.pop("week_of_month_json", "[]")))
    )
    result["all_day"] = bool(result.get("all_day"))
    return result


class ActivityRuleStore:
    """Reviewed calendar rules; never derives a date from guide content."""

    def __init__(self, analysis_repository: AnalysisRepository):
        self.analysis_repository = analysis_repository
        self.database_path = analysis_repository.database_path

    @staticmethod
    def seed_path() -> Path:
        return Path(__file__).with_name("activity_schedule_rules_v2.json")

    def sync_default_rules(self, path: Path | None = None) -> dict[str, int]:
        source = Path(path or self.seed_path())
        payload = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValidationError("活动规则文件必须是数组")
        guide_by_code = {
            str(row.get("activity_code") or ""): str(
                row.get("source_document_id") or ""
            )
            for row in self.analysis_repository.list_activity_rules()
        }
        counts = {"scanned": len(payload), "created": 0, "updated": 0, "unchanged": 0}
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            for raw in payload:
                row = self._normalize(raw, guide_by_code)
                previous = connection.execute(
                    "SELECT source_hash FROM activity_schedule_rules "
                    "WHERE schedule_rule_key=?",
                    (row["schedule_rule_key"],),
                ).fetchone()
                if previous is not None and str(previous["source_hash"]) == row["source_hash"]:
                    counts["unchanged"] += 1
                    continue
                connection.execute(
                    """
                    INSERT INTO activity_schedule_rules(
                        schedule_rule_key, activity_code, activity_name, activity_type,
                        weekdays_json, time_windows_json, month_rule,
                        week_of_month_json, guild_battle_condition, all_day,
                        reward_level, reward_summary, source_type, source_url,
                        source_title, source_trust_level, guide_document_id,
                        source_hash, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(schedule_rule_key) DO UPDATE SET
                        activity_code=excluded.activity_code,
                        activity_name=excluded.activity_name,
                        activity_type=excluded.activity_type,
                        weekdays_json=excluded.weekdays_json,
                        time_windows_json=excluded.time_windows_json,
                        month_rule=excluded.month_rule,
                        week_of_month_json=excluded.week_of_month_json,
                        guild_battle_condition=excluded.guild_battle_condition,
                        all_day=excluded.all_day,
                        reward_level=excluded.reward_level,
                        reward_summary=excluded.reward_summary,
                        source_type=excluded.source_type,
                        source_url=excluded.source_url,
                        source_title=excluded.source_title,
                        source_trust_level=excluded.source_trust_level,
                        guide_document_id=excluded.guide_document_id,
                        source_hash=excluded.source_hash,
                        status=excluded.status,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    """,
                    (
                        row["schedule_rule_key"], row["activity_code"],
                        row["activity_name"], row["activity_type"],
                        _json(row["weekdays"]), _json(row["time_windows"]),
                        row["month_rule"], _json(row["week_of_month"]),
                        row["guild_battle_condition"], int(row["all_day"]),
                        row["reward_level"], row["reward_summary"], row["source_type"],
                        row["source_url"], row["source_title"],
                        row["source_trust_level"], row["guide_document_id"],
                        row["source_hash"], row["status"],
                    ),
                )
                counts["updated" if previous is not None else "created"] += 1
            if counts["created"] or counts["updated"]:
                connection.execute("DELETE FROM activity_daily_cache")
                connection.execute("DELETE FROM activity_reminder_cache")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return counts

    @staticmethod
    def _normalize(
        raw: Mapping[str, Any], guide_by_code: Mapping[str, str]
    ) -> dict[str, Any]:
        row = {
            "schedule_rule_key": str(raw.get("schedule_rule_key") or "").strip(),
            "activity_code": str(raw.get("activity_code") or "").strip(),
            "activity_name": str(raw.get("activity_name") or "").strip(),
            "activity_type": str(raw.get("activity_type") or "").strip().upper(),
            "weekdays": sorted({int(value) for value in raw.get("weekdays") or []}),
            "time_windows": list(raw.get("time_windows") or []),
            "month_rule": str(raw.get("month_rule") or "ANY").strip().upper(),
            "week_of_month": sorted(
                {int(value) for value in raw.get("week_of_month") or []}
            ),
            "guild_battle_condition": str(
                raw.get("guild_battle_condition") or "ANY"
            ).strip().upper(),
            "all_day": bool(raw.get("all_day")),
            "reward_level": str(raw.get("reward_level") or "B").strip().upper(),
            "reward_summary": str(raw.get("reward_summary") or "").strip(),
            "source_type": "USER_CONFIRMED",
            "source_url": RULE_SOURCE_URL,
            "source_title": RULE_SOURCE_TITLE,
            "source_trust_level": "A",
            "guide_document_id": str(
                guide_by_code.get(str(raw.get("activity_code") or ""), "")
            ),
            "status": "CONFIRMED",
        }
        required = ("schedule_rule_key", "activity_code", "activity_name")
        if any(not row[key] for key in required):
            raise ValidationError("活动规则缺少标识、代码或名称")
        if row["activity_type"] not in {"WEEKLY", "MONTHLY_SUNDAY", "DAILY_RESIDENT"}:
            raise ValidationError(f"活动规则类型不合法：{row['activity_type']}")
        if any(value not in range(1, 8) for value in row["weekdays"]):
            raise ValidationError("星期必须为1到7")
        if row["guild_battle_condition"] not in {"ANY", "GUILD_WEEK", "NON_GUILD_WEEK"}:
            raise ValidationError("帮战周条件不合法")
        if row["reward_level"] not in {"S", "A", "B"}:
            raise ValidationError("活动奖励等级不合法")
        row["source_hash"] = _hash(row)
        return row

    def list_rules(self, *, status: str = "CONFIRMED") -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM activity_schedule_rules WHERE status=? "
                "ORDER BY activity_type, activity_name, schedule_rule_key",
                (status,),
            ).fetchall()
        return [_decode(row) for row in rows]

    @staticmethod
    def _week_of_month(target: date) -> int:
        return ((target.day - 1) // 7) + 1

    @classmethod
    def _matches(
        cls,
        rule: Mapping[str, Any],
        target: date,
        guild_battle_week: bool | None,
    ) -> bool:
        if str(rule.get("status") or "") != "CONFIRMED":
            return False
        if target.isoweekday() not in {int(value) for value in rule.get("weekdays") or []}:
            return False
        week_numbers = {int(value) for value in rule.get("week_of_month") or []}
        if week_numbers and cls._week_of_month(target) not in week_numbers:
            return False
        condition = str(rule.get("guild_battle_condition") or "ANY")
        if condition == "GUILD_WEEK":
            return guild_battle_week is True
        if condition == "NON_GUILD_WEEK":
            return guild_battle_week is False
        return True

    def rules_for_date(
        self, target: date, *, guild_battle_week: bool | None = None
    ) -> dict[str, Any]:
        matched: list[dict[str, Any]] = []
        unresolved: list[dict[str, Any]] = []
        for rule in self.list_rules():
            condition = str(rule.get("guild_battle_condition") or "ANY")
            same_day = target.isoweekday() in {
                int(value) for value in rule.get("weekdays") or []
            }
            if same_day and condition != "ANY" and guild_battle_week is None:
                unresolved.append(rule)
                continue
            if self._matches(rule, target, guild_battle_week):
                matched.append(rule)
        return {
            "date": target.isoformat(),
            "rules": matched,
            "unresolved_guild_rules": unresolved,
            "guild_battle_week": guild_battle_week,
        }

    def materialize_date(
        self,
        fact_store: ActivityFactStore,
        target: date,
        *,
        guild_battle_week: bool | None = None,
    ) -> dict[str, Any]:
        selection = self.rules_for_date(
            target, guild_battle_week=guild_battle_week
        )
        facts: list[dict[str, Any]] = []
        for rule in selection["rules"]:
            is_routine = str(rule["activity_type"]) == "DAILY_RESIDENT"
            facts.append(
                {
                    "activity_id": f"schedule:{rule['schedule_rule_key']}:{target.isoformat()}",
                    "activity_code": rule["activity_code"],
                    "activity_name": rule["activity_name"],
                    "activity_type": "DAILY_ROUTINE" if is_routine else "SPECIAL",
                    "schedule_kind": "DATE_RANGE",
                    "start_date": target.isoformat(),
                    "end_date": target.isoformat(),
                    "weekdays": [target.isoweekday()],
                    "time_windows": rule["time_windows"],
                    "is_limited_event": not is_routine,
                    "description": (
                        f"由已确认日历规则{rule['schedule_rule_key']}匹配；"
                        f"奖励等级{rule['reward_level']}。{rule['reward_summary']}"
                    ),
                    "source_type": "USER_CONFIRMED",
                    "source_url": rule["source_url"],
                    "source_title": rule["source_title"],
                    "source_published_at": "2026-08-15",
                    "source_trust_level": rule["source_trust_level"],
                    "status": "CONFIRMED",
                    "guide_activity_code": rule["activity_code"],
                    "confirmed_by": "用户提供活动总表V2",
                }
            )
        report = fact_store.upsert_facts(
            facts, source=f"ActivityRuleStore:{target.isoformat()}"
        )
        return {
            **selection,
            "facts": facts,
            "upsert": report,
        }

    def profile_for_code(self, activity_code: str) -> dict[str, Any]:
        candidates = [
            row for row in self.list_rules()
            if str(row.get("activity_code") or "") == str(activity_code)
        ]
        if not candidates:
            return {"reward_level": "B", "reward_summary": "未记录奖励等级"}
        candidates.sort(key=lambda row: {"S": 0, "A": 1, "B": 2}.get(row["reward_level"], 9))
        return dict(candidates[0])


__all__ = ["ActivityRuleStore", "RULE_SOURCE_TITLE", "RULE_SOURCE_URL"]
