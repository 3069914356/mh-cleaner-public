from __future__ import annotations

import gzip
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from html import unescape
from typing import Any, Mapping, Sequence

from .activity_schedule import ActivityRuleStore
from .analysis_database import connect_analysis_database
from .daily_activity import ActivityFactStore
from .behavior_profiles import UserBehaviorProfileService


DEFAULT_ACTIVITY_SEARCH_SOURCES = (
    {
        "source_id": "XYQ_OFFICIAL_NEWS",
        "source_name": "梦幻西游电脑版官网新闻",
        "source_url": "https://xyq.163.com/news/",
        "source_type": "OFFICIAL_ANNOUNCEMENT",
        "trust_level": "S",
    },
    {
        "source_id": "XYQ_OFFICIAL_MAINTENANCE",
        "source_name": "梦幻西游电脑版维护公告",
        "source_url": "https://xyq.163.com/wh/",
        "source_type": "OFFICIAL_ANNOUNCEMENT",
        "trust_level": "S",
    },
    {
        "source_id": "XYQ_OFFICIAL_FORUM",
        "source_name": "梦幻西游官方论坛",
        "source_url": "https://xyq.netease.com/",
        "source_type": "OFFICIAL_FORUM",
        "trust_level": "A",
    },
)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _parse_json(value: Any, fallback: Any) -> Any:
    try:
        return json.loads(str(value or ""))
    except (TypeError, ValueError):
        return fallback


def _date_tokens(target: date) -> tuple[str, ...]:
    return (
        target.isoformat(),
        target.strftime("%Y/%m/%d"),
        f"{target.year}年{target.month}月{target.day}日",
        f"{target.month}月{target.day}日",
        f"{target.month}.{target.day}",
        f"{target.month}-{target.day}",
    )


def _clean_html_text(value: str) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", value, flags=re.I | re.S)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


class OfficialActivitySearchAdapter:
    """Fetch official listing pages; accepts only explicit date + exact activity name."""

    def __init__(self, *, timeout_seconds: int = 12):
        self.timeout_seconds = max(3, int(timeout_seconds))

    def fetch(self, source: Mapping[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            str(source["source_url"]),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/127 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Encoding": "gzip",
            },
        )
        started = datetime.now().astimezone()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read(2_500_000)
                if str(response.headers.get("Content-Encoding") or "").lower() == "gzip":
                    body = gzip.decompress(body)
                charset = response.headers.get_content_charset() or "utf-8"
                try:
                    html = body.decode(charset, errors="replace")
                except LookupError:
                    html = body.decode("utf-8", errors="replace")
                return {
                    "ok": True,
                    "source": dict(source),
                    "http_status": int(getattr(response, "status", 200)),
                    "resolved_url": str(response.geturl()),
                    "html": html,
                    "content_hash": hashlib.sha256(body).hexdigest(),
                    "checked_at": started.isoformat(timespec="seconds"),
                    "error": "",
                }
        except urllib.error.HTTPError as exc:
            error = f"HTTP {exc.code}: {exc.reason}"
            http_status = int(exc.code)
        except urllib.error.URLError as exc:
            error = f"网络连接失败：{exc.reason}"
            http_status = None
        except Exception as exc:  # defensive boundary around the desktop network stack
            error = f"读取失败：{exc}"
            http_status = None
        return {
            "ok": False,
            "source": dict(source),
            "http_status": http_status,
            "resolved_url": str(source["source_url"]),
            "html": "",
            "content_hash": "",
            "checked_at": started.isoformat(timespec="seconds"),
            "error": error,
        }

    @staticmethod
    def extract_verified_facts(
        fetch_result: Mapping[str, Any],
        targets: Sequence[date],
        activity_rules: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        if not fetch_result.get("ok"):
            return []
        html = str(fetch_result.get("html") or "")
        source = dict(fetch_result.get("source") or {})
        facts: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        anchor_pattern = re.compile(
            r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>",
            flags=re.I | re.S,
        )
        base_url = str(fetch_result.get("resolved_url") or source.get("source_url") or "")
        allowed_suffixes = (".163.com", ".netease.com")
        for match in anchor_pattern.finditer(html):
            href = urllib.parse.urljoin(base_url, unescape(match.group(1)).strip())
            hostname = (urllib.parse.urlparse(href).hostname or "").lower()
            if not any(hostname == suffix[1:] or hostname.endswith(suffix) for suffix in allowed_suffixes):
                continue
            anchor_text = _clean_html_text(match.group(2))
            surrounding = _clean_html_text(
                html[max(0, match.start() - 160): min(len(html), match.end() + 160)]
            )
            for target in targets:
                if not any(token in surrounding for token in _date_tokens(target)):
                    continue
                for rule in activity_rules:
                    name = str(rule.get("activity_name") or "")
                    if not name or name not in f"{anchor_text} {surrounding}":
                        continue
                    key = (str(rule["activity_code"]), target.isoformat(), href)
                    if key in seen:
                        continue
                    seen.add(key)
                    digest = hashlib.sha256("|".join(key).encode("utf-8")).hexdigest()[:20]
                    is_routine = str(rule.get("activity_type") or "") == "DAILY_RESIDENT"
                    facts.append(
                        {
                            "activity_id": f"official:{digest}",
                            "activity_code": rule["activity_code"],
                            "activity_name": name,
                            "activity_type": "DAILY_ROUTINE" if is_routine else "SPECIAL",
                            "schedule_kind": "DATE_RANGE",
                            "start_date": target.isoformat(),
                            "end_date": target.isoformat(),
                            "weekdays": [target.isoweekday()],
                            "time_windows": list(rule.get("time_windows") or []),
                            "is_limited_event": not is_routine,
                            "description": "官方页面中同时出现明确日期与精确活动名称。",
                            "source_type": "OFFICIAL_ANNOUNCEMENT",
                            "source_url": href,
                            "source_title": anchor_text or name,
                            "source_published_at": target.isoformat(),
                            "source_trust_level": str(source.get("trust_level") or "S"),
                            "status": "CONFIRMED",
                            "guide_activity_code": rule["activity_code"],
                            "confirmed_by": "每日活动官方来源验证器",
                        }
                    )
        return facts


class DailyActivityUpdateService:
    def __init__(
        self,
        fact_store: ActivityFactStore,
        rule_store: ActivityRuleStore,
        *,
        search_adapter: OfficialActivitySearchAdapter | None = None,
        sources: Sequence[Mapping[str, Any]] = DEFAULT_ACTIVITY_SEARCH_SOURCES,
    ):
        self.fact_store = fact_store
        self.rule_store = rule_store
        self.database_path = fact_store.database_path
        self.search_adapter = search_adapter or OfficialActivitySearchAdapter()
        self.sources = tuple(dict(item) for item in sources)
        self.sync_sources()

    def sync_sources(self) -> None:
        with connect_analysis_database(self.database_path) as connection:
            for source in self.sources:
                connection.execute(
                    """
                    INSERT INTO activity_search_sources(
                        source_id, source_name, source_url, source_type, trust_level
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(source_id) DO UPDATE SET
                        source_name=excluded.source_name,
                        source_url=excluded.source_url,
                        source_type=excluded.source_type,
                        trust_level=excluded.trust_level,
                        enabled=1,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    """,
                    (
                        source["source_id"], source["source_name"], source["source_url"],
                        source["source_type"], source["trust_level"],
                    ),
                )

    def _last_run(self, target: date) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM activity_update_runs WHERE update_date=?",
                (target.isoformat(),),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["details"] = dict(_parse_json(result.pop("details_json", "{}"), {}))
        return result

    def _last_update_date(self) -> str:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT value FROM analysis_meta WHERE key='last_activity_update_date'"
            ).fetchone()
        return str(row["value"] if row is not None else "")

    def ensure_updated(
        self,
        target_date: date | None = None,
        *,
        trigger_type: str = "FIRST_STARTUP",
        force: bool = False,
        guild_battle_week: bool | None = None,
    ) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        previous = self._last_run(target)
        if (
            not force
            and self._last_update_date() == target.isoformat()
            and previous
            and previous.get("status") in {
            "COMPLETED", "COMPLETED_WITH_WARNINGS"
            }
        ):
            return {**previous, **previous.get("details", {}), "cache_hit": True}

        with connect_analysis_database(self.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO activity_update_runs(update_date, trigger_type, status)
                VALUES (?, ?, 'RUNNING')
                ON CONFLICT(update_date) DO UPDATE SET
                    trigger_type=excluded.trigger_type,
                    status='RUNNING', source_count=0, source_success_count=0,
                    discovered_count=0, verified_count=0, rule_fact_count=0,
                    today_fact_count=0, tomorrow_fact_count=0,
                    details_json='{}',
                    started_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), finished_at=NULL
                """,
                (target.isoformat(), str(trigger_type)),
            )
            connection.commit()

        tomorrow = target + timedelta(days=1)
        source_results: list[dict[str, Any]] = []
        verified_facts: list[dict[str, Any]] = []
        error: Exception | None = None
        try:
            today_rules = self.rule_store.materialize_date(
                self.fact_store, target, guild_battle_week=guild_battle_week
            )
            tomorrow_rules = self.rule_store.materialize_date(
                self.fact_store, tomorrow, guild_battle_week=guild_battle_week
            )
            all_rules = self.rule_store.list_rules()
            for source in self.sources:
                fetched = self.search_adapter.fetch(source)
                source_results.append(
                    {key: value for key, value in fetched.items() if key != "html"}
                )
                verified_facts.extend(
                    self.search_adapter.extract_verified_facts(
                        fetched, (target, tomorrow), all_rules
                    )
                )
                self._save_source_status(fetched)
            official_report = self.fact_store.upsert_facts(
                verified_facts, source=f"official-search:{target.isoformat()}"
            ) if verified_facts else {
                "scanned": 0, "created": 0, "updated": 0, "unchanged": 0
            }
            today_view = self.fact_store.day_view(target)
            tomorrow_view = self.fact_store.day_view(tomorrow)
            warnings = [row["error"] for row in source_results if not row.get("ok")]
            details = {
                "update_date": target.isoformat(),
                "tomorrow_date": tomorrow.isoformat(),
                "source_results": source_results,
                "official_fact_upsert": official_report,
                "today_rule_selection": {
                    "fact_count": len(today_rules["facts"]),
                    "unresolved_guild_rules": [
                        row["activity_name"] for row in today_rules["unresolved_guild_rules"]
                    ],
                },
                "tomorrow_rule_selection": {
                    "fact_count": len(tomorrow_rules["facts"]),
                    "unresolved_guild_rules": [
                        row["activity_name"] for row in tomorrow_rules["unresolved_guild_rules"]
                    ],
                },
                "today_activity_names": [
                    row["activity_name"]
                    for row in (today_view["special_events"] + today_view["daily_routines"])
                ],
                "tomorrow_activity_names": [
                    row["activity_name"]
                    for row in (
                        tomorrow_view["special_events"] + tomorrow_view["daily_routines"]
                    )
                ],
                "warnings": warnings,
                "safety": "未发现明确日期与精确活动名称的官方页面时，不生成官方活动事实。",
            }
            status = "COMPLETED_WITH_WARNINGS" if warnings else "COMPLETED"
            self._finish_run(
                target,
                status=status,
                source_count=len(source_results),
                source_success_count=sum(bool(row.get("ok")) for row in source_results),
                discovered_count=len(verified_facts),
                verified_count=len(verified_facts),
                rule_fact_count=len(today_rules["facts"]) + len(tomorrow_rules["facts"]),
                today_fact_count=len(today_view["special_events"]) + len(today_view["daily_routines"]),
                tomorrow_fact_count=(
                    len(tomorrow_view["special_events"]) + len(tomorrow_view["daily_routines"])
                ),
                details=details,
            )
            return {**(self._last_run(target) or {}), **details, "cache_hit": False}
        except Exception as exc:
            error = exc
            self._finish_run(
                target,
                status="FAILED",
                source_count=len(source_results),
                source_success_count=sum(bool(row.get("ok")) for row in source_results),
                discovered_count=len(verified_facts),
                verified_count=0,
                rule_fact_count=0,
                today_fact_count=0,
                tomorrow_fact_count=0,
                details={"error": str(exc), "source_results": source_results},
            )
        if error is not None:
            raise error
        raise RuntimeError("活动更新未完成")

    def _save_source_status(self, fetched: Mapping[str, Any]) -> None:
        source = dict(fetched.get("source") or {})
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                UPDATE activity_search_sources
                SET last_checked_at=?, last_status=?, last_http_status=?,
                    last_error=?, last_content_hash=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE source_id=?
                """,
                (
                    fetched.get("checked_at"), "OK" if fetched.get("ok") else "FAILED",
                    fetched.get("http_status"), fetched.get("error") or "",
                    fetched.get("content_hash") or "", source.get("source_id"),
                ),
            )

    def _finish_run(self, target: date, **values: Any) -> None:
        with connect_analysis_database(self.database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE activity_update_runs
                SET status=?, source_count=?, source_success_count=?,
                    discovered_count=?, verified_count=?, rule_fact_count=?,
                    today_fact_count=?, tomorrow_fact_count=?, details_json=?,
                    finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE update_date=?
                """,
                (
                    values["status"], values["source_count"], values["source_success_count"],
                    values["discovered_count"], values["verified_count"],
                    values["rule_fact_count"], values["today_fact_count"],
                    values["tomorrow_fact_count"], _json(values["details"]),
                    target.isoformat(),
                ),
            )
            connection.execute(
                """
                INSERT INTO analysis_meta(key, value)
                VALUES('last_activity_update_date', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (target.isoformat(),),
            )
            connection.commit()

    def status(self, target_date: date | None = None) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        return self._last_run(target) or {
            "update_date": target.isoformat(), "status": "NOT_UPDATED", "details": {}
        }


class ActivityReminderService:
    def __init__(
        self,
        fact_store: ActivityFactStore,
        rule_store: ActivityRuleStore,
        activity_recommendation_engine: Any,
        behavior_profile_service: UserBehaviorProfileService | None = None,
    ):
        self.fact_store = fact_store
        self.rule_store = rule_store
        self.activity_engine = activity_recommendation_engine
        self.database_path = fact_store.database_path
        self.behavior_profile_service = behavior_profile_service

    def build(self, group_id: int, target_date: date | None = None) -> dict[str, Any]:
        target = target_date or datetime.now().astimezone().date()
        tomorrow = target + timedelta(days=1)
        today_view = self.fact_store.day_view(target)
        tomorrow_view = self.fact_store.day_view(tomorrow)
        behavior_summary = (
            self.behavior_profile_service.analysis_context_summary(int(group_id))
            if self.behavior_profile_service is not None
            else {"profiles": [], "profile_count": 0}
        )
        behavior_signature = hashlib.sha256(
            json.dumps(
                [
                    {
                        "profile_id": row.get("profile_id"),
                        "effective_confidence": row.get("effective_confidence"),
                        "status": row.get("status"),
                    }
                    for row in behavior_summary.get("profiles") or []
                    if row.get("category") == "ACTIVITY_INTEREST"
                ],
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        signature = hashlib.sha256(
            (
                f"{today_view['fact_signature']}|{tomorrow_view['fact_signature']}|"
                f"{behavior_signature}"
            ).encode("utf-8")
        ).hexdigest()
        with connect_analysis_database(self.database_path) as connection:
            cached = connection.execute(
                "SELECT * FROM activity_reminder_cache WHERE reminder_date=? AND group_id=?",
                (target.isoformat(), int(group_id)),
            ).fetchone()
            if cached is not None and str(cached["fact_signature"]) == signature:
                payload = dict(_parse_json(cached["payload_json"], {}))
                payload["cache_hit"] = True
                payload["refreshed_at"] = cached["refreshed_at"]
                return payload

        recommendations: dict[str, dict[str, Any]] = {}
        try:
            report = self.activity_engine.recommend(
                int(group_id), "判断今日和明日活动是否适合威海卫109五开"
            )
            recommendations = {
                str(row.get("activity_code") or ""): dict(row)
                for row in report.get("results") or []
            }
        except Exception:
            recommendations = {}

        reward_rank = {"S": 0, "A": 1, "B": 2}
        profiles_by_code: dict[str, dict[str, Any]] = {}
        for row in self.rule_store.list_rules():
            code = str(row.get("activity_code") or "")
            current = profiles_by_code.get(code)
            if current is None or reward_rank.get(str(row.get("reward_level")), 9) < reward_rank.get(
                str(current.get("reward_level")), 9
            ):
                profiles_by_code[code] = dict(row)

        def decorate(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
            result: list[dict[str, Any]] = []
            for fact in rows:
                profile = profiles_by_code.get(
                    str(fact.get("activity_code") or ""),
                    {"reward_level": "B", "reward_summary": "未记录奖励等级"},
                )
                recommendation = recommendations.get(str(fact.get("activity_code") or ""), {})
                interest = (
                    self.behavior_profile_service.activity_interest(int(group_id), fact)
                    if self.behavior_profile_service is not None
                    else {"weight": 0.0, "reason": "", "profile_ids": []}
                )
                result.append(
                    {
                        **dict(fact),
                        "reward_level": profile.get("reward_level") or "B",
                        "reward_summary": profile.get("reward_summary") or "未记录奖励说明",
                        "account_fit": recommendation.get("status_label") or "暂无精确适配规则",
                        "account_fit_reason": recommendation.get("reason") or (
                            "当前活动没有精确activity_code适配规则，不使用相似攻略补充。"
                        ),
                        "account_scope": "1、2、3、4、6号参战；5号仅摆摊、收益与变现",
                        "interest_weight": float(interest.get("weight") or 0),
                        "interest_reason": str(interest.get("reason") or ""),
                        "behavior_profile_ids": list(interest.get("profile_ids") or []),
                    }
                )
            result.sort(
                key=lambda row: (
                    {"S": 0, "A": 1, "B": 2}.get(str(row["reward_level"]), 9),
                    -float(row.get("interest_weight") or 0),
                    str(row["activity_name"]),
                )
            )
            return result

        today_rows = decorate(today_view["special_events"] + today_view["daily_routines"])
        tomorrow_rows = decorate(
            tomorrow_view["special_events"] + tomorrow_view["daily_routines"]
        )
        payload = {
            "date": target.isoformat(),
            "tomorrow_date": tomorrow.isoformat(),
            "today": today_rows,
            "tomorrow": tomorrow_rows,
            "tomorrow_high_reward": [
                row for row in tomorrow_rows if row.get("reward_level") == "S"
            ],
            "account_scope": "战斗分析仅1、2、3、4、6号；5号只分析摆摊、库存和变现。",
            "safety": "无来源、日期不匹配或仅有历史攻略的活动不会进入提醒。",
            "confirmed_user_behavior_profile": behavior_summary,
            "cache_hit": False,
        }
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO activity_reminder_cache(
                    reminder_date, group_id, fact_signature, payload_json
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(reminder_date, group_id) DO UPDATE SET
                    fact_signature=excluded.fact_signature,
                    payload_json=excluded.payload_json,
                    refreshed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                """,
                (target.isoformat(), int(group_id), signature, _json(payload)),
            )
        payload["refreshed_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        return payload


def format_activity_reminders(payload: Mapping[str, Any], *, limit: int = 5) -> str:
    today = list(payload.get("today") or [])
    tomorrow = list(payload.get("tomorrow_high_reward") or [])
    lines = ["今日活动"]
    if today:
        for row in today[:limit]:
            windows = row.get("time_windows") or []
            time_text = "全天" if not windows else "、".join(
                f"{item.get('start', '')}-{item.get('end', '')}" for item in windows
            )
            lines.append(
                f"[{row.get('reward_level', 'B')}] {row.get('activity_name')}｜{time_text}｜"
                f"{row.get('account_fit')}"
            )
    else:
        lines.append("今日暂无已确认活动。")
    lines.append("")
    lines.append("明日高奖励")
    if tomorrow:
        for row in tomorrow[:limit]:
            lines.append(
                f"[S] {row.get('activity_name')}｜{row.get('reward_summary')}｜"
                f"{row.get('account_fit')}"
            )
    else:
        lines.append("明日暂无已确认S级活动。")
    return "\n".join(lines)


__all__ = [
    "ActivityReminderService",
    "DailyActivityUpdateService",
    "DEFAULT_ACTIVITY_SEARCH_SOURCES",
    "OfficialActivitySearchAdapter",
    "format_activity_reminders",
]
