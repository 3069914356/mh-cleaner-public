from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from .analysis_database import connect_analysis_database
from .analysis_repository import AnalysisRepository
from .repository import ValidationError


DISPLAYABLE_TRUST_LEVELS = frozenset({"S", "A"})
ACTIVITY_TYPES = frozenset({"SPECIAL", "DAILY_ROUTINE", "DUNGEON", "CHALLENGE"})
SCHEDULE_KINDS = frozenset(
    {"DATE_RANGE", "RECURRING_DAILY", "WEEKDAY", "REFERENCE_ONLY"}
)
SOURCE_TYPES = frozenset(
    {
        "OFFICIAL_ANNOUNCEMENT",
        "OFFICIAL_ACTIVITY_PAGE",
        "APPROVED_ACTIVITY_RULE",
        "USER_CONFIRMED",
    }
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _parse_json(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(str(value or ""))
    except (TypeError, ValueError):
        return fallback
    return parsed


def _iso_date(value: Any, label: str, *, optional: bool = True) -> str | None:
    text = str(value or "").strip()
    if not text and optional:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{label}必须为YYYY-MM-DD") from exc


def _fact_hash(payload: Mapping[str, Any]) -> str:
    stable = {
        key: payload.get(key)
        for key in (
            "activity_id",
            "activity_code",
            "activity_name",
            "activity_type",
            "schedule_kind",
            "start_date",
            "end_date",
            "weekdays",
            "time_windows",
            "is_limited_event",
            "description",
            "source_type",
            "source_url",
            "source_title",
            "source_published_at",
            "source_trust_level",
            "status",
            "guide_activity_code",
            "confirmed_by",
        )
    }
    return hashlib.sha256(_canonical_json(stable).encode("utf-8")).hexdigest()


def _normalize_fact(payload: Mapping[str, Any]) -> dict[str, Any]:
    result = {
        "activity_id": str(payload.get("activity_id") or "").strip(),
        "activity_code": str(payload.get("activity_code") or "").strip(),
        "activity_name": str(payload.get("activity_name") or "").strip(),
        "activity_type": str(payload.get("activity_type") or "").strip().upper(),
        "schedule_kind": str(payload.get("schedule_kind") or "").strip().upper(),
        "start_date": _iso_date(payload.get("start_date"), "开放日期"),
        "end_date": _iso_date(payload.get("end_date"), "结束日期"),
        "weekdays": sorted(
            {int(value) for value in payload.get("weekdays") or [] if 1 <= int(value) <= 7}
        ),
        "time_windows": list(payload.get("time_windows") or []),
        "is_limited_event": bool(payload.get("is_limited_event")),
        "description": str(payload.get("description") or "").strip(),
        "source_type": str(payload.get("source_type") or "").strip().upper(),
        "source_url": str(payload.get("source_url") or "").strip(),
        "source_title": str(payload.get("source_title") or "").strip(),
        "source_published_at": str(payload.get("source_published_at") or "").strip(),
        "source_trust_level": str(payload.get("source_trust_level") or "").strip().upper(),
        "status": str(payload.get("status") or "CONFIRMED").strip().upper(),
        "guide_activity_code": str(payload.get("guide_activity_code") or "").strip(),
        "confirmed_by": str(payload.get("confirmed_by") or "").strip(),
    }
    for key, label in (
        ("activity_id", "活动ID"),
        ("activity_code", "活动代码"),
        ("activity_name", "活动名称"),
        ("source_url", "来源地址"),
        ("source_title", "来源标题"),
    ):
        if not result[key]:
            raise ValidationError(f"{label}不能为空")
    if not result["source_url"].lower().startswith(("https://", "http://", "user-confirmed://")):
        raise ValidationError("活动来源必须是HTTP/HTTPS网址或用户确认记录")
    if result["activity_type"] not in ACTIVITY_TYPES:
        raise ValidationError("活动类型不合法")
    if result["schedule_kind"] not in SCHEDULE_KINDS:
        raise ValidationError("活动日程类型不合法")
    if result["source_type"] not in SOURCE_TYPES:
        raise ValidationError("活动来源类型不合法")
    if result["source_trust_level"] not in {"S", "A", "B", "C"}:
        raise ValidationError("活动来源可信等级不合法")
    if result["status"] not in {"PENDING", "CONFIRMED", "REJECTED", "EXPIRED"}:
        raise ValidationError("活动状态不合法")
    if result["schedule_kind"] == "DATE_RANGE" and not result["start_date"]:
        raise ValidationError("日期范围活动必须填写开放日期")
    if result["start_date"] and result["end_date"]:
        if result["start_date"] > result["end_date"]:
            raise ValidationError("活动结束日期不能早于开放日期")
    result["source_hash"] = _fact_hash(result)
    return result


def _decode_fact(row: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(row)
    result["weekdays"] = list(_parse_json(result.pop("weekdays_json", "[]"), []))
    result["time_windows"] = list(
        _parse_json(result.pop("time_windows_json", "[]"), [])
    )
    result["is_limited_event"] = bool(result.get("is_limited_event"))
    return result


class ActivityFactStore:
    """Source-bound activity facts and date cache stored in the analysis DB.

    This store never derives an opening schedule from guide prose.  A guide link
    is useful only after a fact with an explicit source and schedule already
    exists.
    """

    def __init__(self, analysis_repository: AnalysisRepository):
        self.analysis_repository = analysis_repository
        self.database_path = analysis_repository.database_path

    @staticmethod
    def seed_path() -> Path:
        return Path(__file__).with_name("activity_facts_v1.json")

    def sync_seed_facts(self, seed_path: Path | None = None) -> dict[str, int]:
        path = Path(seed_path or self.seed_path())
        if not path.exists():
            return {"scanned": 0, "created": 0, "updated": 0, "unchanged": 0}
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValidationError("活动事实初始化文件必须是数组")
        counts = {"scanned": len(payload), "created": 0, "updated": 0, "unchanged": 0}
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            for raw in payload:
                fact = _normalize_fact(dict(raw))
                previous_row = connection.execute(
                    "SELECT * FROM activity_facts WHERE activity_id=?",
                    (fact["activity_id"],),
                ).fetchone()
                previous = _decode_fact(previous_row) if previous_row is not None else None
                if previous and previous.get("source_hash") == fact["source_hash"]:
                    counts["unchanged"] += 1
                    continue
                action = "UPDATED" if previous else "CREATED"
                connection.execute(
                    """
                    INSERT INTO activity_facts(
                        activity_id, activity_code, activity_name, activity_type,
                        schedule_kind, start_date, end_date, weekdays_json,
                        time_windows_json, is_limited_event, description,
                        source_type, source_url, source_title, source_published_at,
                        source_trust_level, source_hash, status, guide_activity_code,
                        confirmed_by, confirmed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                              CASE WHEN ?='CONFIRMED' THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') END)
                    ON CONFLICT(activity_id) DO UPDATE SET
                        activity_code=excluded.activity_code,
                        activity_name=excluded.activity_name,
                        activity_type=excluded.activity_type,
                        schedule_kind=excluded.schedule_kind,
                        start_date=excluded.start_date,
                        end_date=excluded.end_date,
                        weekdays_json=excluded.weekdays_json,
                        time_windows_json=excluded.time_windows_json,
                        is_limited_event=excluded.is_limited_event,
                        description=excluded.description,
                        source_type=excluded.source_type,
                        source_url=excluded.source_url,
                        source_title=excluded.source_title,
                        source_published_at=excluded.source_published_at,
                        source_trust_level=excluded.source_trust_level,
                        source_hash=excluded.source_hash,
                        status=excluded.status,
                        guide_activity_code=excluded.guide_activity_code,
                        confirmed_by=excluded.confirmed_by,
                        confirmed_at=CASE
                            WHEN excluded.status='CONFIRMED'
                            THEN COALESCE(activity_facts.confirmed_at,
                                strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                            ELSE activity_facts.confirmed_at END,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    """,
                    (
                        fact["activity_id"], fact["activity_code"], fact["activity_name"],
                        fact["activity_type"], fact["schedule_kind"], fact["start_date"],
                        fact["end_date"], _canonical_json(fact["weekdays"]),
                        _canonical_json(fact["time_windows"]), int(fact["is_limited_event"]),
                        fact["description"], fact["source_type"], fact["source_url"],
                        fact["source_title"], fact["source_published_at"],
                        fact["source_trust_level"], fact["source_hash"], fact["status"],
                        fact["guide_activity_code"], fact["confirmed_by"], fact["status"],
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO activity_fact_audit(
                        activity_id, action, before_json, after_json, source
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        fact["activity_id"], action,
                        _canonical_json(previous or {}), _canonical_json(fact), str(path),
                    ),
                )
                counts["updated" if previous else "created"] += 1
            if counts["created"] or counts["updated"]:
                connection.execute("DELETE FROM activity_daily_cache")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        self.sync_exact_guide_links()
        return counts

    def upsert_facts(
        self,
        payloads: Sequence[Mapping[str, Any]],
        *,
        source: str,
    ) -> dict[str, int]:
        """Upsert verified facts without inferring dates from guide prose."""
        counts = {"scanned": len(payloads), "created": 0, "updated": 0, "unchanged": 0}
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            for raw in payloads:
                fact = _normalize_fact(dict(raw))
                previous_row = connection.execute(
                    "SELECT * FROM activity_facts WHERE activity_id=?",
                    (fact["activity_id"],),
                ).fetchone()
                previous = _decode_fact(previous_row) if previous_row is not None else None
                if previous and previous.get("source_hash") == fact["source_hash"]:
                    counts["unchanged"] += 1
                    continue
                action = "UPDATED" if previous else "CREATED"
                connection.execute(
                    """
                    INSERT INTO activity_facts(
                        activity_id, activity_code, activity_name, activity_type,
                        schedule_kind, start_date, end_date, weekdays_json,
                        time_windows_json, is_limited_event, description,
                        source_type, source_url, source_title, source_published_at,
                        source_trust_level, source_hash, status, guide_activity_code,
                        confirmed_by, confirmed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                              CASE WHEN ?='CONFIRMED'
                              THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') END)
                    ON CONFLICT(activity_id) DO UPDATE SET
                        activity_code=excluded.activity_code,
                        activity_name=excluded.activity_name,
                        activity_type=excluded.activity_type,
                        schedule_kind=excluded.schedule_kind,
                        start_date=excluded.start_date,
                        end_date=excluded.end_date,
                        weekdays_json=excluded.weekdays_json,
                        time_windows_json=excluded.time_windows_json,
                        is_limited_event=excluded.is_limited_event,
                        description=excluded.description,
                        source_type=excluded.source_type,
                        source_url=excluded.source_url,
                        source_title=excluded.source_title,
                        source_published_at=excluded.source_published_at,
                        source_trust_level=excluded.source_trust_level,
                        source_hash=excluded.source_hash,
                        status=excluded.status,
                        guide_activity_code=excluded.guide_activity_code,
                        confirmed_by=excluded.confirmed_by,
                        confirmed_at=CASE WHEN excluded.status='CONFIRMED'
                            THEN COALESCE(activity_facts.confirmed_at,
                                strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                            ELSE activity_facts.confirmed_at END,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    """,
                    (
                        fact["activity_id"], fact["activity_code"], fact["activity_name"],
                        fact["activity_type"], fact["schedule_kind"], fact["start_date"],
                        fact["end_date"], _canonical_json(fact["weekdays"]),
                        _canonical_json(fact["time_windows"]), int(fact["is_limited_event"]),
                        fact["description"], fact["source_type"], fact["source_url"],
                        fact["source_title"], fact["source_published_at"],
                        fact["source_trust_level"], fact["source_hash"], fact["status"],
                        fact["guide_activity_code"], fact["confirmed_by"], fact["status"],
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO activity_fact_audit(
                        activity_id, action, before_json, after_json, source
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        fact["activity_id"], action, _canonical_json(previous or {}),
                        _canonical_json(fact), str(source),
                    ),
                )
                counts["updated" if previous else "created"] += 1
            if counts["created"] or counts["updated"]:
                connection.execute("DELETE FROM activity_daily_cache")
                connection.execute("DELETE FROM activity_reminder_cache")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        self.sync_exact_guide_links()
        return counts

    def sync_exact_guide_links(self) -> dict[str, int]:
        rules = {
            str(row["activity_code"]): row
            for row in self.analysis_repository.list_activity_rules()
        }
        linked = unresolved = 0
        with connect_analysis_database(self.database_path) as connection:
            facts = connection.execute(
                "SELECT activity_id, activity_code, guide_activity_code FROM activity_facts "
                "WHERE status='CONFIRMED'"
            ).fetchall()
            for fact in facts:
                code = str(fact["guide_activity_code"] or fact["activity_code"])
                rule = rules.get(code)
                document_id = str((rule or {}).get("source_document_id") or "")
                if not document_id:
                    unresolved += 1
                    continue
                connection.execute(
                    """
                    INSERT INTO activity_guide_links(
                        activity_id, activity_code, guide_document_id,
                        link_status, match_method, source_note
                    ) VALUES (?, ?, ?, 'CONFIRMED', 'EXACT_ACTIVITY_CODE', ?)
                    ON CONFLICT(activity_id, guide_document_id) DO UPDATE SET
                        activity_code=excluded.activity_code,
                        link_status='CONFIRMED',
                        source_note=excluded.source_note,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    """,
                    (
                        fact["activity_id"], code, document_id,
                        "由已确认activity_code精确关联现有activity_rules，不使用相似关键词",
                    ),
                )
                linked += 1
        return {"linked": linked, "unresolved": unresolved}

    def list_facts(self, *, status: str = "CONFIRMED") -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM activity_facts WHERE status=? "
                "ORDER BY is_limited_event DESC, activity_type, activity_name",
                (status,),
            ).fetchall()
        return [_decode_fact(row) for row in rows]

    def get_fact(self, activity_id: str) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM activity_facts WHERE activity_id=?",
                (str(activity_id),),
            ).fetchone()
        return _decode_fact(row) if row is not None else None

    def find_exact(self, value: str) -> dict[str, Any] | None:
        needle = str(value or "").strip().casefold()
        if not needle:
            return None
        for fact in self.list_facts():
            candidates = {
                str(fact.get("activity_id") or "").strip().casefold(),
                str(fact.get("activity_code") or "").strip().casefold(),
                str(fact.get("activity_name") or "").strip().casefold(),
            }
            if needle in candidates:
                return fact
        return None

    def list_guide_links(self, activity_id: str) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM activity_guide_links
                WHERE activity_id=? AND link_status='CONFIRMED'
                ORDER BY activity_guide_link_id
                """,
                (str(activity_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _matches_day(fact: Mapping[str, Any], target: date) -> bool:
        if fact.get("status") != "CONFIRMED":
            return False
        if fact.get("source_trust_level") not in DISPLAYABLE_TRUST_LEVELS:
            return False
        if not fact.get("source_url") or not fact.get("source_title"):
            return False
        schedule = str(fact.get("schedule_kind") or "")
        if schedule == "REFERENCE_ONLY":
            return False
        start = date.fromisoformat(fact["start_date"]) if fact.get("start_date") else None
        end = date.fromisoformat(fact["end_date"]) if fact.get("end_date") else None
        if start and target < start:
            return False
        if end and target > end:
            return False
        weekdays = {int(value) for value in fact.get("weekdays") or []}
        if weekdays and target.isoweekday() not in weekdays:
            return False
        return schedule in {"DATE_RANGE", "RECURRING_DAILY", "WEEKDAY"}

    def _signature(self, facts: Sequence[Mapping[str, Any]]) -> str:
        material = [
            (fact.get("activity_id"), fact.get("source_hash"), fact.get("status"))
            for fact in facts
        ]
        return hashlib.sha256(_canonical_json(material).encode("utf-8")).hexdigest()

    def day_view(self, target_date: date | None = None) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        facts = self.list_facts()
        signature = self._signature(facts)
        with connect_analysis_database(self.database_path) as connection:
            cached = connection.execute(
                "SELECT * FROM activity_daily_cache WHERE cache_date=?",
                (target.isoformat(),),
            ).fetchone()
            if cached is not None and str(cached["fact_signature"]) == signature:
                payload = dict(_parse_json(cached["payload_json"], {}))
                payload["cache_hit"] = True
                payload["refreshed_at"] = cached["refreshed_at"]
                return payload

        matched = [fact for fact in facts if self._matches_day(fact, target)]
        # A daily rule and an official announcement may describe the same event.
        # Keep one visible fact per activity_code, preferring the stronger source.
        trust_rank = {"S": 0, "A": 1, "B": 2, "C": 3}
        matched.sort(
            key=lambda item: (
                trust_rank.get(str(item.get("source_trust_level") or "C"), 9),
                0 if str(item.get("source_type") or "").startswith("OFFICIAL") else 1,
                str(item.get("updated_at") or ""),
            )
        )
        by_code: dict[str, dict[str, Any]] = {}
        for fact in matched:
            by_code.setdefault(str(fact.get("activity_code") or fact.get("activity_id")), fact)
        today = list(by_code.values())
        special = [fact for fact in today if fact.get("is_limited_event")]
        routines = [fact for fact in today if not fact.get("is_limited_event")]
        historical_by_code: dict[str, dict[str, Any]] = {}
        for fact in facts:
            if fact in today or not self.list_guide_links(fact["activity_id"]):
                continue
            if str(fact.get("schedule_kind") or "") != "REFERENCE_ONLY" and not fact.get(
                "is_limited_event"
            ):
                continue
            historical_by_code.setdefault(str(fact.get("activity_code") or ""), fact)
        historical = list(historical_by_code.values())
        payload = {
            "date": target.isoformat(),
            "weekday": target.isoweekday(),
            "special_events": special,
            "daily_routines": routines,
            "historical_guides": historical,
            "confirmed_fact_count": len(facts),
            "fact_signature": signature,
            "cache_hit": False,
        }
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO activity_daily_cache(cache_date, fact_signature, payload_json)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_date) DO UPDATE SET
                    fact_signature=excluded.fact_signature,
                    payload_json=excluded.payload_json,
                    refreshed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                """,
                (target.isoformat(), signature, _canonical_json(payload)),
            )
        payload["refreshed_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        return payload


def _extract_lines(text: str, keywords: Sequence[str], limit: int = 8) -> list[str]:
    rows = []
    for raw in re.split(r"[\r\n]+", str(text or "")):
        line = re.sub(r"\s+", " ", raw).strip(" -|#\t")
        if len(line) < 3 or not any(token in line for token in keywords):
            continue
        if line not in rows:
            rows.append(line[:500])
        if len(rows) >= limit:
            break
    return rows


class DailyActivityService:
    def __init__(
        self,
        fact_store: ActivityFactStore,
        activity_recommendation_engine: Any,
        guide_decision_engine: Any,
    ):
        self.fact_store = fact_store
        self.activity_engine = activity_recommendation_engine
        self.guide_decision_engine = guide_decision_engine

    def _activity_rule(self, code: str) -> dict[str, Any] | None:
        return next(
            (
                dict(row)
                for row in self.fact_store.analysis_repository.list_activity_rules()
                if str(row.get("activity_code") or "") == str(code)
            ),
            None,
        )

    def _guide_detail(self, document_id: str) -> dict[str, Any] | None:
        center = getattr(self.guide_decision_engine, "guide_center", None)
        if center is None:
            return None
        for card in center.list_guides(limit=5000):
            if str(card.get("document_id") or "") != str(document_id):
                continue
            detail = center.get_guide_detail(str(card["document_key"]))
            return {**dict(card), **dict(detail)}
        return None

    def get_activity_detail(
        self,
        activity_id: str,
        *,
        group_id: int,
        target_date: date | None = None,
    ) -> dict[str, Any]:
        fact = self.fact_store.get_fact(activity_id)
        if fact is None or fact.get("status") != "CONFIRMED":
            raise ValidationError("未找到对应活动")
        target = target_date or datetime.now().astimezone().date()
        open_today = self.fact_store._matches_day(fact, target)
        links = self.fact_store.list_guide_links(str(fact["activity_id"]))
        rule_code = str(fact.get("guide_activity_code") or fact.get("activity_code") or "")
        rule = self._activity_rule(rule_code)
        exact_link = next(
            (
                link for link in links
                if str(link.get("activity_code") or "") == rule_code
                and str(link.get("match_method") or "") == "EXACT_ACTIVITY_CODE"
            ),
            None,
        )
        document_id = str((exact_link or {}).get("guide_document_id") or "")
        guide = self._guide_detail(document_id) if document_id else None
        guide_decision: dict[str, Any] = {}
        if exact_link:
            guide_decision = self.guide_decision_engine.analyze_question(
                int(group_id),
                f"活动攻略：{fact['activity_name']}；活动ID：{rule_code}",
                limit=8,
            )
        recommendation = None
        if rule is not None:
            report = self.activity_engine.recommend(
                int(group_id), f"判断{fact['activity_name']}是否适合当前五开参与"
            )
            recommendation = next(
                (
                    item for item in report.get("results") or []
                    if str(item.get("activity_code") or "") == rule_code
                ),
                None,
            )
        content = str((guide or {}).get("content") or "")
        sections = {
            "introduction": content[:1200].strip(),
            "entry_conditions": _extract_lines(
                content, ("条件", "等级", "人数", "领取", "NPC"), 10
            ),
            "process": _extract_lines(
                content, ("流程", "步骤", "首先", "随后", "然后", "完成"), 12
            ),
            "rewards": _extract_lines(content, ("奖励", "经验", "金钱", "物品"), 10),
            "cautions": _extract_lines(
                content, ("注意", "特别说明", "不建议", "避免", "限制"), 10
            ),
        }
        return {
            "activity": fact,
            "target_date": target.isoformat(),
            "open_today": open_today,
            "display_status": (
                "今日推荐" if open_today and guide else
                "今日开放·暂无攻略" if open_today else
                "历史攻略" if guide else "暂无攻略"
            ),
            "activity_rule": rule or {},
            "guide_link": exact_link or {},
            "guide_match_verified": bool(exact_link and rule and guide),
            "guide_decision": guide_decision,
            "v4_guide_called": bool(
                guide_decision.get("knowledge_layer", {}).get("v4")
                or str(guide_decision.get("engine_version") or "").startswith("V4")
                or guide_decision.get("decision_rules")
            ),
            "guide": guide or {},
            "guide_sections": sections,
            "account_recommendation": recommendation or {},
            "safety": (
                "活动开放状态只来自ActivityFactStore；攻略与账号适配不能反推活动日期。"
            ),
        }
