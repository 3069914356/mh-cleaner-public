from __future__ import annotations

import json
import hashlib
import math
import re
import sqlite3
import statistics
from contextlib import closing
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .ai_provider import normalize_compatibility_mode
from .analysis_database import connect_analysis_database, initialize_analysis_database
from .currency import cny_to_game_coin, game_coin_to_cny
from .price_parser import normalize_identity
from .repository import ValidationError
from .secret_store import protect_secret, secret_hint, unprotect_secret
from .model_router import infer_model_metadata
from .provider_catalog import normalize_provider_fields


PRICE_CURRENCIES = frozenset({"CNY", "GAME_COIN_WAN"})
PRICE_STATUSES = frozenset({"ACTIVE", "VOID"})
PRICE_CREDIBILITY_GRADES = frozenset({"A", "B", "C", "D"})
MODEL_ADOPTION_STATUSES = frozenset(
    {"UNDECIDED", "ADOPTED_A", "ADOPTED_B", "ADOPTED_C", "REJECTED"}
)
GROWTH_TASK_STATUSES = frozenset(
    {"NOT_STARTED", "IN_PROGRESS", "COMPLETED", "PAUSED", "CANCELLED"}
)
GROWTH_TASK_PRIORITIES = frozenset({"RED", "YELLOW", "GREEN"})
GROWTH_TASK_SOURCES = frozenset({"AI_SUGGESTION", "USER_CREATED"})
GROWTH_TASK_RELATED_TYPES = frozenset(
    {"ACCOUNT", "EQUIPMENT", "PET", "PET_EQUIPMENT", "CULTIVATION", "RESOURCE", "OTHER"}
)
IMPROVEMENT_SCHEME_STATUSES = frozenset(
    {"DRAFT", "ACTIVE", "COMPLETED", "PAUSED", "CANCELLED"}
)
IMPROVEMENT_SCHEME_TYPES = frozenset(
    {"EQUIPMENT", "PET", "CULTIVATION", "RUNE", "RESOURCE", "OTHER"}
)
IMPROVEMENT_ITEM_TYPES = frozenset(
    {"EQUIPMENT", "PET", "RUNE", "GEM", "MATERIAL", "OTHER"}
)


def _required(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError(f"{label}不能为空")
    return text


def _provider_key(value: Any) -> str:
    key = re.sub(r"[^0-9a-z]+", "", str(value or "").casefold())
    return key or "provider"


def _positive_float(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label}必须填写数字") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValidationError(f"{label}必须大于0")
    return number


def _nonnegative_float(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label}必须填写数字") from exc
    if not math.isfinite(number) or number < 0:
        raise ValidationError(f"{label}不能小于0")
    return number


def _optional_nonnegative_int(value: Any, label: str) -> int | None:
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label}必须填写整数") from exc
    if number < 0:
        raise ValidationError(f"{label}不能小于0")
    return number


def _iso_date(value: Any, label: str) -> str:
    text = _required(value, label)
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{label}必须是YYYY-MM-DD格式") from exc
    return text


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(float(value) for value in values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _weighted_median(samples: Sequence[Mapping[str, Any]]) -> float:
    ordered = sorted(samples, key=lambda item: float(item["unit_price"]))
    total = sum(float(item.get("time_weight") or 0) for item in ordered)
    if total <= 0:
        return float(statistics.median([float(item["unit_price"]) for item in ordered]))
    cumulative = 0.0
    threshold = total / 2
    for item in ordered:
        cumulative += float(item.get("time_weight") or 0)
        if cumulative >= threshold:
            return float(item["unit_price"])
    return float(ordered[-1]["unit_price"])


def _apply_time_weights(samples: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not samples:
        return []
    parsed_dates = [
        date.fromisoformat(str(item["observed_date"])[:10]) for item in samples
    ]
    newest = max(parsed_dates)
    weighted: list[dict[str, Any]] = []
    for item, observed in zip(samples, parsed_dates):
        age_days = max(0, (newest - observed).days)
        weighted.append(
            {
                **dict(item),
                "age_days": age_days,
                "time_weight": math.pow(0.5, age_days / 90.0),
            }
        )
    return weighted


def _price_credibility_grade(payload: Mapping[str, Any], *, default: str = "C") -> str:
    explicit = str(payload.get("credibility_grade") or "").strip().upper()
    if explicit:
        if explicit not in PRICE_CREDIBILITY_GRADES:
            raise ValidationError("价格可信等级只能是A、B、C或D")
        return explicit
    text = " ".join(
        str(payload.get(key) or "")
        for key in ("source", "history_category", "source_kind", "user_note")
    )
    if "成交" in text:
        return "A"
    if any(token in text for token in ("摆摊", "观察")):
        return "B"
    if "预算" in text:
        return "D"
    return default


def _score_0_100(value: Any, label: str, *, default: float = 50) -> float:
    if value in (None, ""):
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{label}必须是0到100的数字") from exc
    if not math.isfinite(number) or not 0 <= number <= 100:
        raise ValidationError(f"{label}必须在0到100之间")
    return round(number, 2)


class AnalysisRepository:
    """Persistence boundary for all third-stage data.

    The account and knowledge databases are intentionally not attached here.
    External identifiers are stored as evidence strings, so the existing phase
    one and phase two databases are never migrated or modified.
    """

    def __init__(self, database_path: Path):
        path = Path(database_path).resolve()
        # Fail closed when a maintenance script accidentally points the
        # analysis repository at another established domain database.  This
        # prevents a decoded/wildcarded Windows path from silently adding
        # analysis tables to the formula, rule, level, or import database.
        if path.is_file() and path.stat().st_size:
            uri = f"file:{path.as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                tables = {
                    str(row[0])
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
            foreign_markers = {
                "formula_meta",
                "game_rule_meta",
                "level_strategy_meta",
                "import_meta",
            }
            markers = tables.intersection(foreign_markers)
            if markers and "analysis_meta" not in tables:
                raise ValidationError(
                    "拒绝在其他业务数据库中初始化分析库："
                    f"{path.name}（检测到 {', '.join(sorted(markers))}）"
                )
        self.database_path = initialize_analysis_database(path)

    # ----- game coin exchange rates -----

    def add_exchange_rate(
        self,
        game_coin_wan_amount: Any,
        cny_amount: Any,
        source: Any,
        *,
        effective_at: str = "",
    ) -> int:
        coin = _positive_float(game_coin_wan_amount, "游戏币数量")
        cny = _positive_float(cny_amount, "人民币数量")
        source_text = _required(source, "兑换比例来源")
        timestamp = str(effective_at or "").strip() or datetime.now().astimezone().isoformat(
            timespec="seconds"
        )
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO currency_exchange_rates(
                    game_coin_wan_amount, cny_amount, cny_per_game_coin_wan,
                    source, effective_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (coin, cny, cny / coin, source_text, timestamp),
            )
            return int(cursor.lastrowid)

    def get_exchange_rate(self, exchange_rate_id: int | None = None) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            if exchange_rate_id is None:
                row = connection.execute(
                    "SELECT * FROM currency_exchange_rates "
                    "ORDER BY exchange_rate_id DESC LIMIT 1"
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT * FROM currency_exchange_rates WHERE exchange_rate_id = ?",
                    (int(exchange_rate_id),),
                ).fetchone()
        if row is None:
            raise ValidationError("游戏币兑换比例不存在")
        return dict(row)

    def list_exchange_rates(self, *, limit: int = 500) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM currency_exchange_rates "
                "ORDER BY effective_at DESC, exchange_rate_id DESC LIMIT ?",
                (max(1, min(int(limit), 5000)),),
            ).fetchall()
        return [dict(row) for row in rows]

    # ----- price records -----

    @staticmethod
    def _clean_price_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
        currency = str(payload.get("currency") or "GAME_COIN_WAN").strip().upper()
        if currency not in PRICE_CURRENCIES:
            raise ValidationError("币种只能是人民币或游戏币（万）")
        return {
            "item_type": _required(payload.get("item_type"), "物品类型"),
            "standard_name": _required(payload.get("standard_name"), "标准名称"),
            "item_level": _optional_nonnegative_int(payload.get("item_level"), "物品等级"),
            "attribute_spec": str(payload.get("attribute_spec") or "").strip(),
            "server_name": _required(payload.get("server_name"), "服务器"),
            "price_amount": _positive_float(payload.get("price_amount"), "价格"),
            "currency": currency,
            "quantity": _positive_float(payload.get("quantity") or 1, "数量"),
            "price_unit": _required(payload.get("price_unit") or "件", "单位"),
            "observed_date": _iso_date(payload.get("observed_date"), "价格时间"),
            "source": _required(payload.get("source"), "价格来源"),
            "user_note": str(payload.get("user_note") or "").strip(),
            "raw_text": str(payload.get("raw_text") or "").strip(),
            "credibility_grade": _price_credibility_grade(payload),
        }

    def add_price_record(
        self,
        payload: Mapping[str, Any],
        *,
        corrects_record_id: int | None = None,
        correction_reason: str = "",
    ) -> int:
        cleaned = self._clean_price_payload(payload)
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            requested_rate_id = payload.get("exchange_rate_id")
            if requested_rate_id in (None, ""):
                rate = connection.execute(
                    "SELECT * FROM currency_exchange_rates "
                    "ORDER BY exchange_rate_id DESC LIMIT 1"
                ).fetchone()
            else:
                rate = connection.execute(
                    "SELECT * FROM currency_exchange_rates WHERE exchange_rate_id = ?",
                    (int(requested_rate_id),),
                ).fetchone()
            if rate is None:
                raise ValidationError("缺少可用的游戏币兑换比例")
            input_currency = cleaned["currency"]
            if input_currency == "GAME_COIN_WAN":
                game_coin_amount = cleaned["price_amount"]
                cny_equivalent = game_coin_to_cny(game_coin_amount, rate)
            else:
                cny_equivalent = cleaned["price_amount"]
                game_coin_amount = cny_to_game_coin(cny_equivalent, rate)
            if corrects_record_id is not None:
                old = connection.execute(
                    "SELECT status FROM price_records WHERE price_record_id = ?",
                    (int(corrects_record_id),),
                ).fetchone()
                if old is None:
                    raise ValidationError("要修正的价格记录不存在")
                if old["status"] != "ACTIVE":
                    raise ValidationError("只能修正仍然有效的价格记录")
                correction_reason = _required(correction_reason, "修正原因")
            cursor = connection.execute(
                """
                INSERT INTO price_records(
                    item_type, standard_name, normalized_name, item_level, attribute_spec,
                    normalized_spec, server_name, price_amount, currency, quantity,
                    price_unit, observed_date, source, user_note, raw_text,
                    corrects_record_id, primary_currency, secondary_currency,
                    game_coin_amount_wan, cny_equivalent, input_currency,
                    exchange_rate_id, credibility_grade
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cleaned["item_type"],
                    cleaned["standard_name"],
                    normalize_identity(cleaned["standard_name"]),
                    cleaned["item_level"],
                    cleaned["attribute_spec"],
                    normalize_identity(cleaned["attribute_spec"]),
                    cleaned["server_name"],
                    game_coin_amount,
                    "GAME_COIN_WAN",
                    cleaned["quantity"],
                    cleaned["price_unit"],
                    cleaned["observed_date"],
                    cleaned["source"],
                    cleaned["user_note"],
                    cleaned["raw_text"],
                    corrects_record_id,
                    "GAME_COIN_WAN",
                    "CNY",
                    game_coin_amount,
                    cny_equivalent,
                    input_currency,
                    int(rate["exchange_rate_id"]),
                    cleaned["credibility_grade"],
                ),
            )
            new_id = int(cursor.lastrowid)
            if corrects_record_id is not None:
                connection.execute(
                    """
                    UPDATE price_records
                    SET status = 'VOID', void_reason = ?,
                        voided_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        superseded_by_record_id = ?
                    WHERE price_record_id = ?
                    """,
                    (correction_reason, new_id, int(corrects_record_id)),
                )
            connection.commit()
            return new_id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def add_historical_price_records(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        server_name: str,
    ) -> tuple[int, ...]:
        """Atomically persist confirmed, non-realtime historical samples.

        Zero-cost planning rows are retained for traceability but immediately
        marked VOID so they cannot influence a market reference calculation.
        """
        server = _required(server_name, "服务器")
        cleaned_records: list[dict[str, Any]] = []
        for index, record in enumerate(records, start=1):
            name = _required(record.get("item_name"), f"第{index}条物品名称")
            amount = _nonnegative_float(
                record.get("game_coin_wan"), f"第{index}条游戏币价格"
            )
            observed = _iso_date(record.get("observed_at"), f"第{index}条价格时间")
            source_kind = str(record.get("source_kind") or "历史价格").strip()
            source_path = str(record.get("source_path") or "").strip()
            source_file = str(record.get("source_file") or Path(source_path).name).strip()
            source_position = str(record.get("source_position") or "").strip()
            source = " | ".join(
                part for part in (source_file, source_path, source_position) if part
            )
            if not source:
                raise ValidationError(f"第{index}条价格缺少来源")
            lowered = f"{name} {record.get('attributes') or ''}"
            if any(token in lowered for token in ("宝宝", "召唤兽", "须弥", "吸血鬼")):
                item_type = "宝宝"
            elif any(token in lowered for token in ("武器", "装备", "鞋", "腰带", "项链", "衣")):
                item_type = "装备"
            elif any(token in lowered for token in ("法宝", "灵宝")):
                item_type = "法宝"
            elif any(token in lowered for token in ("游戏币", "梦幻币")):
                item_type = "游戏币"
            else:
                item_type = "其他"
            cleaned_records.append(
                {
                    "item_type": item_type,
                    "standard_name": name,
                    "item_level": _optional_nonnegative_int(
                        record.get("item_level"), f"第{index}条物品等级"
                    ),
                    "attribute_spec": str(record.get("attributes") or "").strip(),
                    "price_amount": amount,
                    "observed_date": observed,
                    "source": source,
                    "history_category": source_kind,
                    "credibility_grade": _price_credibility_grade(
                        record, default="C"
                    ),
                    "user_note": f"历史样本分类：{source_kind}；非实时行情",
                    "raw_text": _json(dict(record)),
                }
            )

        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            rate = connection.execute(
                "SELECT * FROM currency_exchange_rates "
                "ORDER BY exchange_rate_id DESC LIMIT 1"
            ).fetchone()
            if rate is None:
                raise ValidationError("缺少可用的游戏币兑换比例")
            ids: list[int] = []
            for record in cleaned_records:
                amount = float(record["price_amount"])
                status = "ACTIVE" if amount > 0 else "VOID"
                void_reason = (
                    "零成本或无成交价记录，仅保留历史，不参与行情" if amount == 0 else ""
                )
                cursor = connection.execute(
                    """
                    INSERT INTO price_records(
                        item_type, standard_name, normalized_name, item_level, attribute_spec,
                        normalized_spec, server_name, price_amount, currency,
                        primary_currency, secondary_currency, game_coin_amount_wan,
                        cny_equivalent, input_currency, exchange_rate_id, quantity,
                        price_unit, observed_date, source, user_note, raw_text,
                        history_category, is_realtime, status, void_reason, voided_at
                        , credibility_grade
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, 'GAME_COIN_WAN',
                        'GAME_COIN_WAN', 'CNY', ?, ?, 'GAME_COIN_WAN', ?, 1,
                        '件', ?, ?, ?, ?, ?, 0, ?, ?,
                        CASE WHEN ? = 'VOID'
                             THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now') END, ?
                    )
                    """,
                    (
                        record["item_type"],
                        record["standard_name"],
                        normalize_identity(record["standard_name"]),
                        record["item_level"],
                        record["attribute_spec"],
                        normalize_identity(record["attribute_spec"]),
                        server,
                        amount,
                        amount,
                        game_coin_to_cny(amount, rate),
                        int(rate["exchange_rate_id"]),
                        record["observed_date"],
                        record["source"],
                        record["user_note"],
                        record["raw_text"],
                        record["history_category"],
                        status,
                        void_reason,
                        status,
                        record["credibility_grade"],
                    ),
                )
                ids.append(int(cursor.lastrowid))
            connection.commit()
            return tuple(ids)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def validate_historical_price_records(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        server_name: str,
    ) -> int:
        """Dry-run validation used before any cross-database formal import."""
        _required(server_name, "服务器")
        for index, record in enumerate(records, start=1):
            _required(record.get("item_name"), f"第{index}条物品名称")
            _optional_nonnegative_int(record.get("item_level"), f"第{index}条物品等级")
            _nonnegative_float(record.get("game_coin_wan"), f"第{index}条游戏币价格")
            _iso_date(record.get("observed_at"), f"第{index}条价格时间")
            if not any(
                str(record.get(key) or "").strip()
                for key in ("source_file", "source_path", "source_position")
            ):
                raise ValidationError(f"第{index}条价格缺少来源")
        self.get_exchange_rate()
        return len(records)

    def get_price_record(self, price_record_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM price_records WHERE price_record_id = ?",
                (int(price_record_id),),
            ).fetchone()
            return dict(row) if row is not None else None

    def list_price_records(
        self,
        *,
        date_from: str = "",
        date_to: str = "",
        server_name: str = "",
        item_type: str = "",
        name_query: str = "",
        status: str = "",
        credibility_grade: str = "",
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        conditions = ["1 = 1"]
        parameters: list[Any] = []
        if date_from:
            conditions.append("observed_date >= ?")
            parameters.append(_iso_date(date_from, "开始日期"))
        if date_to:
            conditions.append("observed_date <= ?")
            parameters.append(_iso_date(date_to, "结束日期"))
        if server_name.strip():
            conditions.append("server_name LIKE ?")
            parameters.append(f"%{server_name.strip()}%")
        if item_type.strip():
            conditions.append("item_type = ?")
            parameters.append(item_type.strip())
        if name_query.strip():
            conditions.append("(standard_name LIKE ? OR attribute_spec LIKE ?)")
            token = f"%{name_query.strip()}%"
            parameters.extend((token, token))
        if status:
            status = status.strip().upper()
            if status not in PRICE_STATUSES:
                raise ValidationError("价格记录状态不合法")
            conditions.append("status = ?")
            parameters.append(status)
        if credibility_grade:
            grade = credibility_grade.strip().upper()
            if grade not in PRICE_CREDIBILITY_GRADES:
                raise ValidationError("价格可信等级筛选不合法")
            conditions.append("credibility_grade = ?")
            parameters.append(grade)
        limit = max(1, min(int(limit), 5000))
        parameters.append(limit)
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM price_records
                WHERE {' AND '.join(conditions)}
                ORDER BY observed_date DESC, price_record_id DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
            return [dict(row) for row in rows]

    def void_price_record(self, price_record_id: int, reason: str) -> None:
        reason = _required(reason, "作废原因")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE price_records
                SET status = 'VOID', void_reason = ?,
                    voided_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE price_record_id = ? AND status = 'ACTIVE'
                """,
                (reason, int(price_record_id)),
            )
            if cursor.rowcount != 1:
                raise ValidationError("记录不存在或已经作废")

    def calculate_reference(
        self,
        anchor_price_record_id: int,
        *,
        date_from: str = "",
        date_to: str = "",
        save_snapshot: bool = True,
    ) -> dict[str, Any]:
        anchor = self.get_price_record(anchor_price_record_id)
        if anchor is None:
            raise ValidationError("请选择一条价格记录")
        conditions = [
            "normalized_name = ?",
            "normalized_spec = ?",
            "server_name = ?",
            "currency = ?",
            "price_unit = ?",
            "status = 'ACTIVE'",
        ]
        parameters: list[Any] = [
            anchor["normalized_name"],
            anchor["normalized_spec"],
            anchor["server_name"],
            anchor["currency"],
            anchor["price_unit"],
        ]
        if date_from:
            conditions.append("observed_date >= ?")
            parameters.append(_iso_date(date_from, "开始日期"))
        if date_to:
            conditions.append("observed_date <= ?")
            parameters.append(_iso_date(date_to, "结束日期"))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT price_record_id, price_amount, quantity, observed_date,
                       credibility_grade, source
                FROM price_records WHERE {' AND '.join(conditions)}
                ORDER BY observed_date, price_record_id
                """,
                parameters,
            ).fetchall()
        if not rows:
            raise ValidationError("当前筛选条件没有有效价格记录")

        all_samples = [
            {
                "price_record_id": int(row["price_record_id"]),
                "unit_price": float(row["price_amount"]) / float(row["quantity"]),
                "observed_date": row["observed_date"],
                "credibility_grade": str(row["credibility_grade"] or "C"),
                "source": str(row["source"] or ""),
            }
            for row in rows
        ]
        grade_distribution = {
            grade: sum(1 for sample in all_samples if sample["credibility_grade"] == grade)
            for grade in ("A", "B", "C", "D")
        }
        budget_samples = [
            sample for sample in all_samples if sample["credibility_grade"] == "D"
        ]
        evidence_samples = [
            sample for sample in all_samples if sample["credibility_grade"] != "D"
        ]
        if not evidence_samples:
            raise ValidationError(
                "只有D级预算记录，预算不能作为市场成交依据，无法生成参考价格。"
            )
        by_grade = {
            grade: [
                sample for sample in evidence_samples
                if sample["credibility_grade"] == grade
            ]
            for grade in ("A", "B", "C")
        }
        if len(by_grade["A"]) >= 2:
            selected_grades = ("A",)
        elif by_grade["A"]:
            selected_grades = ("A", "B") if by_grade["B"] else ("A", "C")
        elif len(by_grade["B"]) >= 2:
            selected_grades = ("B",)
        elif by_grade["B"]:
            selected_grades = ("B", "C")
        else:
            selected_grades = ("C",)
        selected_samples = [
            sample for grade in selected_grades for sample in by_grade[grade]
        ]
        usable = list(selected_samples)
        excluded: list[dict[str, Any]] = []
        method = (
            "按相同名称、规格、服务器、币种和单位筛选；按数量折算单价；"
            "可信等级优先A真实成交、其次B摆摊观察、再次C历史估值；D预算完全排除"
        )
        if len(selected_samples) >= 5:
            values = [sample["unit_price"] for sample in selected_samples]
            q1 = _percentile(values, 0.25)
            q3 = _percentile(values, 0.75)
            iqr = q3 - q1
            low_fence = q1 - 1.5 * iqr
            high_fence = q3 + 1.5 * iqr
            usable = [
                sample for sample in selected_samples
                if low_fence <= sample["unit_price"] <= high_fence
            ]
            excluded = [sample for sample in selected_samples if sample not in usable]
            if not usable:
                usable = list(selected_samples)
                excluded = []
            method += "；样本不少于5条时使用IQR识别异常值"

        usable = _apply_time_weights(usable)
        values = [sample["unit_price"] for sample in usable]
        sample_count = len(evidence_samples)
        usable_count = len(usable)
        if usable_count == 1:
            result = {
                "state": "OBSERVATION_ONLY",
                "observation_price": values[0],
                "median_price": None,
                "range_low": None,
                "range_high": None,
                "confidence": "仅观察值",
                "message": "只有1条有效记录，不能生成参考价格，只显示观察价格。",
            }
        else:
            if selected_grades == ("A",) and usable_count >= 5:
                confidence = "高"
            elif "C" not in selected_grades and usable_count >= 3:
                confidence = "中"
            else:
                confidence = "低"
            result = {
                "state": "REFERENCE_AVAILABLE",
                "observation_price": None,
                "median_price": statistics.median(values),
                "time_weighted_reference_price": _weighted_median(usable),
                "range_low": min(values),
                "range_high": max(values),
                "confidence": confidence,
                "message": "参考区间基于已确认历史样本并降低旧样本权重，不代表自动估价或成交保证。",
            }
        result.update(
            {
                "anchor_price_record_id": int(anchor_price_record_id),
                "standard_name": anchor["standard_name"],
                "attribute_spec": anchor["attribute_spec"],
                "server_name": anchor["server_name"],
                "currency": anchor["currency"],
                "price_unit": anchor["price_unit"],
                "sample_count": sample_count,
                "usable_sample_count": usable_count,
                "sample_record_ids": [s["price_record_id"] for s in usable],
                "excluded_record_ids": [
                    s["price_record_id"]
                    for s in (
                        excluded
                        + [
                            item for item in evidence_samples
                            if item not in selected_samples
                        ]
                        + budget_samples
                    )
                ],
                "selected_grades": list(selected_grades),
                "selected_grade": "/".join(selected_grades),
                "grade_distribution": grade_distribution,
                "budget_excluded_count": len(budget_samples),
                "date_from": date_from or None,
                "date_to": date_to or None,
                "calculation_method": method + "；按观察日期使用90天半衰期计算时间加权中位数",
                "time_weights": [
                    {
                        "price_record_id": sample["price_record_id"],
                        "observed_date": sample["observed_date"],
                        "age_days": sample["age_days"],
                        "weight": sample["time_weight"],
                    }
                    for sample in usable
                ],
            }
        )
        segmented_samples = _apply_time_weights(evidence_samples)
        transaction_samples = [
            sample for sample in segmented_samples if sample["credibility_grade"] == "A"
        ]
        listing_samples = [
            sample for sample in segmented_samples if sample["credibility_grade"] == "B"
        ]
        quick_sale_samples = [
            sample for sample in segmented_samples
            if any(token in str(sample.get("source") or "") for token in ("快速出售", "急售", "秒价"))
        ]
        result["transaction_price"] = (
            _weighted_median(transaction_samples) if transaction_samples else None
        )
        result["listing_price"] = (
            _weighted_median(listing_samples) if listing_samples else None
        )
        result["quick_sale_price"] = (
            _weighted_median(quick_sale_samples) if quick_sale_samples else None
        )
        current_rate = self.get_exchange_rate()
        for key in (
            "observation_price", "median_price", "range_low", "range_high",
            "time_weighted_reference_price",
            "transaction_price", "listing_price", "quick_sale_price",
        ):
            value = result.get(key)
            result[f"{key}_cny"] = (
                game_coin_to_cny(value, current_rate) if value is not None else None
            )
        result["exchange_rate_id"] = current_rate["exchange_rate_id"]
        if save_snapshot:
            with connect_analysis_database(self.database_path) as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO price_reference_snapshots(
                        anchor_price_record_id, normalized_name, normalized_spec,
                        server_name, currency, price_unit, date_from, date_to,
                        sample_count, usable_sample_count, excluded_record_ids_json,
                        sample_record_ids_json, observation_price, median_price,
                        range_low, range_high, confidence, calculation_method
                        , selected_grade, grade_distribution_json,
                        budget_excluded_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        anchor_price_record_id,
                        anchor["normalized_name"],
                        anchor["normalized_spec"],
                        anchor["server_name"],
                        anchor["currency"],
                        anchor["price_unit"],
                        date_from or None,
                        date_to or None,
                        sample_count,
                        usable_count,
                        _json(result["excluded_record_ids"]),
                        _json(result["sample_record_ids"]),
                        result["observation_price"],
                        result["median_price"],
                        result["range_low"],
                        result["range_high"],
                        result["confidence"],
                        result["calculation_method"],
                        result["selected_grade"],
                        _json(result["grade_distribution"]),
                        result["budget_excluded_count"],
                    ),
                )
                result["reference_snapshot_id"] = int(cursor.lastrowid)
        return result

    # ----- market observations and purchase analysis -----

    def add_market_observation(self, payload: Mapping[str, Any]) -> int:
        item_kind = str(payload.get("item_kind") or "").strip().upper()
        if item_kind not in {"EQUIPMENT", "PET"}:
            raise ValidationError("市场观察类型只能是装备或宝宝")
        input_currency = str(payload.get("input_currency") or "GAME_COIN_WAN").upper()
        if input_currency not in PRICE_CURRENCIES:
            raise ValidationError("市场价格币种不合法")
        input_price = _positive_float(payload.get("price_amount"), "市场价格")
        rate = self.get_exchange_rate(
            int(payload["exchange_rate_id"])
            if payload.get("exchange_rate_id") not in (None, "")
            else None
        )
        if input_currency == "GAME_COIN_WAN":
            game_coin_price = input_price
            cny_equivalent = game_coin_to_cny(input_price, rate)
        else:
            cny_equivalent = input_price
            game_coin_price = cny_to_game_coin(input_price, rate)

        def optional_number(key: str, label: str, *, integer: bool = False):
            value = payload.get(key)
            if value in (None, ""):
                return None
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"{label}必须填写数字") from exc
            if not math.isfinite(number) or number < 0:
                raise ValidationError(f"{label}不能小于0")
            return int(number) if integer else number

        standard_name = _required(payload.get("standard_name"), "标准名称")
        attribute_spec = str(payload.get("attribute_spec") or "").strip()
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO market_observations(
                    item_kind, item_type, standard_name, normalized_name,
                    attribute_spec, normalized_spec, item_level, sect_requirement,
                    primary_attributes, special_effects, set_effect, gem_summary,
                    growth, qualification_summary, skill_count, skill_combo,
                    pet_equipment, game_coin_price_wan, cny_equivalent,
                    input_currency, exchange_rate_id, server_name, observed_at,
                    source, user_note, raw_text, credibility_grade
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item_kind,
                    _required(payload.get("item_type"), "物品类型"),
                    standard_name,
                    normalize_identity(standard_name),
                    attribute_spec,
                    normalize_identity(attribute_spec),
                    optional_number("item_level", "等级", integer=True),
                    str(payload.get("sect_requirement") or "").strip(),
                    str(payload.get("primary_attributes") or "").strip(),
                    str(payload.get("special_effects") or "").strip(),
                    str(payload.get("set_effect") or "").strip(),
                    str(payload.get("gem_summary") or "").strip(),
                    optional_number("growth", "成长"),
                    str(payload.get("qualification_summary") or "").strip(),
                    optional_number("skill_count", "技能数量", integer=True),
                    str(payload.get("skill_combo") or "").strip(),
                    str(payload.get("pet_equipment") or "").strip(),
                    game_coin_price,
                    cny_equivalent,
                    input_currency,
                    int(rate["exchange_rate_id"]),
                    str(payload.get("server_name") or "").strip(),
                    _required(payload.get("observed_at"), "观察时间"),
                    _required(payload.get("source"), "市场来源"),
                    str(payload.get("user_note") or "").strip(),
                    _required(payload.get("raw_text"), "原始输入文字"),
                    _price_credibility_grade(payload, default="B"),
                ),
            )
            return int(cursor.lastrowid)

    def get_market_observation(self, market_observation_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM market_observations WHERE market_observation_id = ?",
                (int(market_observation_id),),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_market_observations(
        self,
        *,
        item_kind: str = "",
        name_query: str = "",
        server_name: str = "",
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        conditions = ["1 = 1"]
        parameters: list[Any] = []
        if item_kind:
            conditions.append("item_kind = ?")
            parameters.append(str(item_kind).upper())
        if name_query.strip():
            token = f"%{name_query.strip()}%"
            conditions.append("(standard_name LIKE ? OR attribute_spec LIKE ?)")
            parameters.extend((token, token))
        if server_name.strip():
            conditions.append("server_name LIKE ?")
            parameters.append(f"%{server_name.strip()}%")
        parameters.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM market_observations
                WHERE {' AND '.join(conditions)}
                ORDER BY observed_at DESC, market_observation_id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def find_similar_market_observations(
        self, observation: Mapping[str, Any], *, exclude_current: bool = True, limit: int = 100
    ) -> list[dict[str, Any]]:
        conditions = ["item_kind = ?", "normalized_name = ?"]
        parameters: list[Any] = [
            observation["item_kind"], observation["normalized_name"]
        ]
        if observation.get("server_name"):
            conditions.append("server_name = ?")
            parameters.append(observation["server_name"])
        if observation.get("item_level") is not None:
            conditions.append("(item_level IS NULL OR ABS(item_level - ?) <= 10)")
            parameters.append(int(observation["item_level"]))
        if exclude_current and observation.get("market_observation_id") is not None:
            conditions.append("market_observation_id <> ?")
            parameters.append(int(observation["market_observation_id"]))
        parameters.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM market_observations
                WHERE {' AND '.join(conditions)}
                ORDER BY observed_at DESC, market_observation_id DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def save_market_purchase_analysis(self, payload: Mapping[str, Any]) -> int:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO market_purchase_analyses(
                    market_observation_id, group_id, recommended_account_id,
                    fit_score, price_judgement, sample_observation_ids_json,
                    sample_price_record_ids_json, guide_document_ids_json,
                    result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["market_observation_id"]),
                    int(payload["group_id"]),
                    payload.get("recommended_account_id"),
                    payload.get("fit_score"),
                    _required(payload.get("price_judgement"), "价格判断"),
                    _json(payload.get("sample_observation_ids", [])),
                    _json(payload.get("sample_price_record_ids", [])),
                    _json(payload.get("guide_document_ids", [])),
                    _json(payload.get("result", {})),
                ),
            )
            return int(cursor.lastrowid)

    # ----- activity rules and recommendation history -----

    def upsert_activity_rules(self, rules: Sequence[Mapping[str, Any]]) -> int:
        with connect_analysis_database(self.database_path) as connection:
            for rule in rules:
                connection.execute(
                    """
                    INSERT INTO activity_rules(
                        activity_code, activity_name, activity_type,
                        level_requirement, team_requirement, sect_requirement,
                        cultivation_requirement, pet_requirement, equipment_requirement,
                        time_requirement, risk_level, min_level, min_team_size,
                        min_core_cultivation, min_equipment_count, min_pet_count,
                        estimated_minutes, source_query
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(activity_code) DO UPDATE SET
                        activity_name = excluded.activity_name,
                        activity_type = excluded.activity_type,
                        level_requirement = excluded.level_requirement,
                        team_requirement = excluded.team_requirement,
                        sect_requirement = excluded.sect_requirement,
                        cultivation_requirement = excluded.cultivation_requirement,
                        pet_requirement = excluded.pet_requirement,
                        equipment_requirement = excluded.equipment_requirement,
                        time_requirement = excluded.time_requirement,
                        risk_level = excluded.risk_level,
                        min_level = excluded.min_level,
                        min_team_size = excluded.min_team_size,
                        min_core_cultivation = excluded.min_core_cultivation,
                        min_equipment_count = excluded.min_equipment_count,
                        min_pet_count = excluded.min_pet_count,
                        estimated_minutes = excluded.estimated_minutes,
                        source_query = excluded.source_query,
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (
                        rule["activity_code"], rule["activity_name"], rule["activity_type"],
                        rule["level_requirement"], rule["team_requirement"],
                        rule["sect_requirement"], rule["cultivation_requirement"],
                        rule["pet_requirement"], rule["equipment_requirement"],
                        rule["time_requirement"], rule["risk_level"],
                        rule["min_level"], rule.get("min_team_size", 5),
                        rule["min_core_cultivation"], rule["min_equipment_count"],
                        rule["min_pet_count"], rule["estimated_minutes"],
                        rule["source_query"],
                    ),
                )
        return len(rules)

    def update_activity_source(self, activity_code: str, source: Mapping[str, Any]) -> None:
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                UPDATE activity_rules
                SET source_document_id = ?, source_file_name = ?, source_position = ?,
                    source_snippet = ?,
                    source_synced_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE activity_code = ?
                """,
                (
                    source.get("document_id", ""), source.get("file_name", ""),
                    source.get("source_position", ""), source.get("snippet", ""),
                    activity_code,
                ),
            )

    def list_activity_rules(self, activity_type: str = "") -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            if activity_type:
                rows = connection.execute(
                    """
                    SELECT * FROM activity_rules
                    WHERE is_active = 1 AND activity_type = ? ORDER BY activity_name
                    """,
                    (activity_type,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM activity_rules WHERE is_active = 1 ORDER BY activity_type, activity_name"
                ).fetchall()
            return [dict(row) for row in rows]

    def save_activity_recommendations(
        self,
        *,
        group_id: int,
        user_goal: str,
        snapshot_ids: Sequence[int],
        status: str,
        results: Sequence[Mapping[str, Any]],
    ) -> int:
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                INSERT INTO activity_recommendation_runs(
                    group_id, user_goal, snapshot_ids_json, status
                ) VALUES (?, ?, ?, ?)
                """,
                (group_id, _required(user_goal, "用户目标"), _json(list(snapshot_ids)), status),
            )
            run_id = int(cursor.lastrowid)
            for result in results:
                connection.execute(
                    """
                    INSERT INTO activity_recommendation_results(
                        recommendation_run_id, activity_rule_id, recommendation_status,
                        score, reason, strengths_json, shortfalls_json, preparation_cost,
                        source_document_id, source_position
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id, result["activity_rule_id"], result["status"],
                        result["score"], result["reason"], _json(result["strengths"]),
                        _json(result["shortfalls"]), result["preparation_cost"],
                        result["source_document_id"], result["source_position"],
                    ),
                )
            connection.commit()
            return run_id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # ----- model profiles -----

    @staticmethod
    def _clean_model_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
        normalized_provider = normalize_provider_fields(dict(payload))
        try:
            temperature = float(payload.get("temperature", 0.2))
            max_tokens = int(payload.get("max_output_tokens", 4000))
            timeout = int(payload.get("timeout_seconds", 90))
            retries = int(payload.get("retry_count", 1))
        except (TypeError, ValueError) as exc:
            raise ValidationError("模型参数必须填写有效数字") from exc
        if not 0 <= temperature <= 2:
            raise ValidationError("温度必须在0到2之间")
        if max_tokens <= 0:
            raise ValidationError("最大输出长度必须大于0")
        if not 1 <= timeout <= 600:
            raise ValidationError("超时必须在1到600秒之间")
        if not 0 <= retries <= 5:
            raise ValidationError("重试次数必须在0到5之间")
        reasoning_effort = str(payload.get("reasoning_effort") or "").strip().lower()
        if reasoning_effort not in {"", "low", "medium", "high"}:
            raise ValidationError("推理强度只能为low、medium或high")
        thinking_mode = str(payload.get("thinking_mode") or "disabled").strip().lower()
        if thinking_mode not in {"enabled", "disabled"}:
            raise ValidationError("思考模式只能为enabled或disabled")
        try:
            compatibility_mode = normalize_compatibility_mode(
                payload.get("compatibility_mode")
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        url = _required(normalized_provider.get("api_base_url"), "API地址").rstrip("/")
        if not (url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
            raise ValidationError("API地址必须使用HTTPS；仅本机测试可使用HTTP")
        return {
            "profile_name": _required(payload.get("profile_name"), "配置名称"),
            "provider_key": _required(normalized_provider.get("provider_key"), "服务商标识"),
            "provider_name": _required(normalized_provider.get("provider_name"), "服务商"),
            "provider_kind": _required(normalized_provider.get("provider_kind"), "接口类型"),
            "auth_scheme": _required(normalized_provider.get("auth_scheme"), "认证方式"),
            "api_base_url": url,
            "model_name": _required(payload.get("model_name"), "模型名称"),
            "model_release": str(payload.get("model_release") or "").strip(),
            "temperature": temperature,
            "max_output_tokens": max_tokens,
            "timeout_seconds": timeout,
            "retry_count": retries,
            "reasoning_effort": reasoning_effort,
            "thinking_mode": thinking_mode,
            "compatibility_mode": compatibility_mode,
            "extra_parameters": dict(payload.get("extra_parameters") or {}),
            "is_default": bool(payload.get("is_default")),
        }

    def save_model_profile(
        self,
        payload: Mapping[str, Any],
        *,
        api_key: str = "",
        model_profile_id: int | None = None,
    ) -> dict[str, int]:
        cleaned = self._clean_model_payload(payload)
        provider_key = _provider_key(cleaned.get("provider_key") or cleaned["provider_name"])
        model_id = cleaned["model_name"]
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            identity_profile = connection.execute(
                """
                SELECT model_profile_id FROM model_profiles
                WHERE provider_key=? AND model_id=? AND is_active=1
                """,
                (provider_key, model_id),
            ).fetchone()
            if model_profile_id is None and identity_profile is not None:
                # Provider + actual API model id is the stable identity.  A
                # repeated save is an UPSERT, never another profile insert.
                model_profile_id = int(identity_profile["model_profile_id"])
            elif (
                model_profile_id is not None
                and identity_profile is not None
                and int(identity_profile["model_profile_id"]) != int(model_profile_id)
            ):
                raise ValidationError(
                    "该服务商的这个Model ID已经存在，请直接编辑已有模型配置"
                )

            previous = None
            if model_profile_id is not None:
                previous = connection.execute(
                    """
                    SELECT v.* FROM model_profiles p
                    JOIN model_profile_versions v
                      ON v.model_version_id = p.current_version_id
                    WHERE p.model_profile_id = ? AND p.is_active=1
                    """,
                    (int(model_profile_id),),
                ).fetchone()
                if previous is None:
                    raise ValidationError("要更新的模型配置不存在")

            credential = connection.execute(
                """
                SELECT * FROM provider_credentials
                WHERE provider_key=? AND api_base_url=? AND is_active=1
                """,
                (provider_key, cleaned["api_base_url"]),
            ).fetchone()
            if api_key:
                key_cipher = protect_secret(api_key)
                key_hint = secret_hint(api_key)
                connection.execute(
                    """
                    INSERT INTO provider_credentials(
                        provider_key, provider_name, provider_kind, auth_scheme, api_base_url,
                        api_key_cipher, api_key_hint
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider_key, api_base_url) DO UPDATE SET
                        provider_name=excluded.provider_name,
                        provider_kind=excluded.provider_kind,
                        auth_scheme=excluded.auth_scheme,
                        api_key_cipher=excluded.api_key_cipher,
                        api_key_hint=excluded.api_key_hint,
                        is_active=1,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (
                        provider_key, cleaned["provider_name"],
                        cleaned["provider_kind"], cleaned["auth_scheme"],
                        cleaned["api_base_url"], key_cipher, key_hint,
                    ),
                )
                credential = connection.execute(
                    "SELECT * FROM provider_credentials "
                    "WHERE provider_key=? AND api_base_url=?",
                    (provider_key, cleaned["api_base_url"]),
                ).fetchone()
            elif credential is not None:
                key_cipher = bytes(credential["api_key_cipher"])
                key_hint = str(credential["api_key_hint"] or "")
            elif previous is not None:
                # Compatibility migration for a profile created before the
                # shared ProviderCredential table existed.
                key_cipher = bytes(previous["api_key_cipher"])
                key_hint = str(previous["api_key_hint"] or "")
                connection.execute(
                    """
                    INSERT INTO provider_credentials(
                        provider_key, provider_name, provider_kind, auth_scheme, api_base_url,
                        api_key_cipher, api_key_hint
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        provider_key, cleaned["provider_name"],
                        cleaned["provider_kind"], cleaned["auth_scheme"],
                        cleaned["api_base_url"], key_cipher, key_hint,
                    ),
                )
                credential = connection.execute(
                    "SELECT * FROM provider_credentials "
                    "WHERE provider_key=? AND api_base_url=?",
                    (provider_key, cleaned["api_base_url"]),
                ).fetchone()
            else:
                raise ValidationError(
                    "该服务商还没有共享API Key，请先在任意一个模型配置中填写一次"
                )

            desired_name = cleaned["profile_name"]
            name_owner = connection.execute(
                "SELECT model_profile_id FROM model_profiles WHERE profile_name=?",
                (desired_name,),
            ).fetchone()
            if name_owner is not None and (
                model_profile_id is None
                or int(name_owner["model_profile_id"]) != int(model_profile_id)
            ):
                base_name = f"{desired_name} · {model_id}"
                desired_name = base_name
                suffix = 2
                while connection.execute(
                    "SELECT 1 FROM model_profiles WHERE profile_name=?",
                    (desired_name,),
                ).fetchone() is not None:
                    desired_name = f"{base_name} ({suffix})"
                    suffix += 1

            if model_profile_id is None:
                cursor = connection.execute(
                    """
                    INSERT INTO model_profiles(
                        profile_name, provider_key, model_id, credential_id
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        desired_name, provider_key, model_id,
                        int(credential["credential_id"]),
                    ),
                )
                model_profile_id = int(cursor.lastrowid)
                version_no = 1
            else:
                version_no = int(previous["version_no"]) + 1
                connection.execute(
                    """
                    UPDATE model_profiles
                    SET profile_name=?, provider_key=?, model_id=?,
                        credential_id=?, is_active=1,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE model_profile_id=?
                    """,
                    (
                        desired_name, provider_key, model_id,
                        int(credential["credential_id"]), int(model_profile_id),
                    ),
                )
            cursor = connection.execute(
                """
                INSERT INTO model_profile_versions(
                    model_profile_id, version_no, provider_name, provider_kind,
                    auth_scheme, api_base_url,
                    model_name, model_release, compatibility_mode,
                    temperature, max_output_tokens,
                    timeout_seconds, retry_count, reasoning_effort, thinking_mode,
                    extra_parameters_json, api_key_cipher, api_key_hint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    model_profile_id, version_no, cleaned["provider_name"],
                    cleaned["provider_kind"], cleaned["auth_scheme"],
                    cleaned["api_base_url"], cleaned["model_name"],
                    cleaned["model_release"], cleaned["compatibility_mode"],
                    cleaned["temperature"],
                    cleaned["max_output_tokens"], cleaned["timeout_seconds"],
                    cleaned["retry_count"], cleaned["reasoning_effort"],
                    cleaned["thinking_mode"], _json(cleaned["extra_parameters"]),
                    key_cipher, key_hint,
                ),
            )
            model_version_id = int(cursor.lastrowid)
            connection.execute(
                """
                UPDATE model_profiles
                SET current_version_id = ?, connection_status = 'UNTESTED',
                    last_connection_test_at = NULL, last_connection_error = '',
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE model_profile_id = ?
                """,
                (model_version_id, model_profile_id),
            )
            if cleaned["is_default"]:
                connection.execute("UPDATE model_profiles SET is_default = 0")
                connection.execute(
                    "UPDATE model_profiles SET is_default = 1 WHERE model_profile_id = ?",
                    (model_profile_id,),
                )
            connection.commit()
            return {
                "model_profile_id": int(model_profile_id),
                "model_version_id": model_version_id,
                "version_no": version_no,
                "credential_id": int(credential["credential_id"]),
            }
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list_model_profiles(self) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT p.model_profile_id, p.profile_name, p.provider_key,
                       p.model_id, p.credential_id, p.is_default, p.is_active,
                       p.current_version_id, p.connection_status,
                       p.last_connection_test_at, p.last_connection_error,
                       p.created_at, p.updated_at, v.version_no, v.provider_name,
                       v.provider_kind, v.auth_scheme, v.api_base_url,
                       v.model_name, v.model_release, v.temperature,
                       v.max_output_tokens, v.timeout_seconds, v.retry_count,
                       v.reasoning_effort, v.thinking_mode, v.compatibility_mode,
                       v.extra_parameters_json,
                       COALESCE(pc.api_key_hint, v.api_key_hint) AS api_key_hint,
                       v.created_at AS version_created_at
                FROM model_profiles p
                JOIN model_profile_versions v ON v.model_version_id = p.current_version_id
                LEFT JOIN provider_credentials pc ON pc.credential_id=p.credential_id
                WHERE p.is_active = 1
                ORDER BY p.is_default DESC, p.profile_name
                """
            ).fetchall()
            results = []
            for row in rows:
                item = dict(row)
                item["extra_parameters"] = json.loads(item.pop("extra_parameters_json"))
                results.append(item)
            return results

    def get_model_profile(self, model_profile_id: int | None = None) -> dict[str, Any] | None:
        profiles = self.list_model_profiles()
        if model_profile_id is None:
            return next((profile for profile in profiles if profile["is_default"]), None)
        return next(
            (profile for profile in profiles if profile["model_profile_id"] == int(model_profile_id)),
            None,
        )

    def get_model_api_key(self, model_version_id: int) -> str:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT COALESCE(pc.api_key_cipher, v.api_key_cipher) AS api_key_cipher
                FROM model_profile_versions v
                JOIN model_profiles p ON p.model_profile_id=v.model_profile_id
                LEFT JOIN provider_credentials pc ON pc.credential_id=p.credential_id
                WHERE v.model_version_id=?
                """,
                (int(model_version_id),),
            ).fetchone()
            if row is None:
                raise ValidationError("模型版本不存在")
            return unprotect_secret(bytes(row["api_key_cipher"]))

    def list_provider_credentials(self) -> list[dict[str, Any]]:
        """Return provider accounts without ever exposing encrypted secrets."""

        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT pc.credential_id, pc.provider_key, pc.provider_name,
                           pc.provider_kind, pc.auth_scheme,
                           pc.api_base_url, pc.api_key_hint, pc.is_active,
                           pc.created_at, pc.updated_at,
                           COUNT(p.model_profile_id) AS model_count
                    FROM provider_credentials pc
                    LEFT JOIN model_profiles p
                      ON p.credential_id=pc.credential_id AND p.is_active=1
                    WHERE pc.is_active=1
                    GROUP BY pc.credential_id
                    ORDER BY pc.provider_name, pc.api_base_url
                    """
                ).fetchall()
            ]

    def save_available_models(
        self,
        model_profile_id: int,
        models: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        """Upsert one provider's advertised catalog without storing secrets."""

        profile_id = int(model_profile_id)
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for source in models:
            model_id = _required(source.get("model_id"), "model_id")
            if model_id in seen:
                continue
            seen.add(model_id)
            inferred = infer_model_metadata(model_id)
            normalized.append(
                {
                    **inferred,
                    "model_name": str(source.get("model_name") or model_id).strip(),
                    "owned_by": str(source.get("owned_by") or "").strip(),
                    "provider_created_at": source.get("provider_created_at"),
                }
            )
        if not normalized:
            raise ValidationError("模型接口没有返回可保存的模型")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM model_profiles WHERE model_profile_id=? AND is_active=1",
                (profile_id,),
            ).fetchone() is None:
                raise ValidationError("模型配置不存在")
            connection.execute(
                "UPDATE ai_model_catalog SET is_available=0 WHERE model_profile_id=?",
                (profile_id,),
            )
            for item in normalized:
                connection.execute(
                    """
                    INSERT INTO ai_model_catalog(
                        model_profile_id, model_id, model_name, model_type,
                        capability_tags_json, capability_source, owned_by,
                        provider_created_at, is_available
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                    ON CONFLICT(model_profile_id, model_id) DO UPDATE SET
                        model_name=excluded.model_name,
                        model_type=excluded.model_type,
                        capability_tags_json=excluded.capability_tags_json,
                        capability_source=excluded.capability_source,
                        owned_by=excluded.owned_by,
                        provider_created_at=excluded.provider_created_at,
                        is_available=1,
                        last_seen_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (
                        profile_id, item["model_id"], item["model_name"],
                        item["model_type"], _json(item["capability_tags"]),
                        item["capability_source"], item["owned_by"],
                        item["provider_created_at"],
                    ),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return self.list_available_models(model_profile_id=profile_id)

    def list_available_models(
        self,
        *,
        model_profile_id: int | None = None,
        include_unavailable: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = []
        parameters: list[Any] = []
        if model_profile_id is not None:
            clauses.append("c.model_profile_id=?")
            parameters.append(int(model_profile_id))
        if not include_unavailable:
            clauses.append("c.is_available=1")
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                f"""
                SELECT c.*, p.profile_name, p.is_default AS is_profile_default,
                       v.provider_name, v.api_base_url
                FROM ai_model_catalog c
                JOIN model_profiles p ON p.model_profile_id=c.model_profile_id
                JOIN model_profile_versions v ON v.model_version_id=p.current_version_id
                {where}
                ORDER BY p.is_default DESC, c.model_type, c.model_id
                """,
                parameters,
            ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["capability_tags"] = json.loads(item.pop("capability_tags_json") or "[]")
            results.append(item)
        return results

    def get_model_routing_settings(self) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM ai_model_routing_settings WHERE setting_id=1"
            ).fetchone()
        return dict(row) if row is not None else {
            "setting_id": 1,
            "selection_mode": "AUTO",
            "manual_model_profile_id": None,
            "manual_model_id": "",
        }

    def save_model_routing_settings(
        self,
        *,
        selection_mode: str,
        manual_model_profile_id: int | None = None,
        manual_model_id: str = "",
    ) -> dict[str, Any]:
        mode = str(selection_mode or "AUTO").strip().upper()
        if mode not in {"AUTO", "MANUAL"}:
            raise ValidationError("模型选择模式只支持自动或手动")
        profile_id = int(manual_model_profile_id) if manual_model_profile_id else None
        model_id = str(manual_model_id or "").strip()
        with connect_analysis_database(self.database_path) as connection:
            if mode == "MANUAL":
                if not profile_id or not model_id:
                    raise ValidationError("手动模式必须选择一个可用模型")
                available = connection.execute(
                    "SELECT 1 FROM ai_model_catalog WHERE model_profile_id=? "
                    "AND model_id=? AND is_available=1",
                    (profile_id, model_id),
                ).fetchone()
                if available is None:
                    raise ValidationError("手动模型当前不可用")
            connection.execute(
                """
                INSERT INTO ai_model_routing_settings(
                    setting_id, selection_mode, manual_model_profile_id,
                    manual_model_id, updated_at
                ) VALUES (1, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                ON CONFLICT(setting_id) DO UPDATE SET
                    selection_mode=excluded.selection_mode,
                    manual_model_profile_id=excluded.manual_model_profile_id,
                    manual_model_id=excluded.manual_model_id,
                    updated_at=excluded.updated_at
                """,
                (mode, profile_id if mode == "MANUAL" else None, model_id if mode == "MANUAL" else ""),
            )
        return self.get_model_routing_settings()

    def record_model_usage(self, payload: Mapping[str, Any]) -> int:
        usage = dict(payload.get("usage") or {})
        complexity = str(payload.get("complexity") or "MEDIUM").upper()
        if complexity not in {"SIMPLE", "MEDIUM", "COMPLEX"}:
            complexity = "MEDIUM"
        error_text = " ".join(str(payload.get("error_text") or "").split())[:500]
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO ai_model_usage_records(
                    conversation_id, group_id, task_type, complexity,
                    model_profile_id, model_id, requested_provider, actual_provider,
                    requested_model_id, actual_model_id,
                    selection_mode, selection_reason,
                    prompt_tokens, completion_tokens, total_tokens, latency_ms,
                    cache_hit, success, error_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload.get("conversation_id") or ""), payload.get("group_id"),
                    str(payload.get("task_type") or "UNKNOWN"), complexity,
                    payload.get("model_profile_id"),
                    _required(payload.get("model_id"), "使用模型"),
                    str(payload.get("requested_provider") or ""),
                    str(payload.get("actual_provider") or ""),
                    str(payload.get("requested_model_id") or payload.get("model_id") or ""),
                    str(payload.get("actual_model_id") or ""),
                    str(payload.get("selection_mode") or "AUTO"),
                    str(payload.get("selection_reason") or ""),
                    usage.get("prompt_tokens"), usage.get("completion_tokens"),
                    usage.get("total_tokens"), int(payload.get("latency_ms") or 0),
                    int(bool(payload.get("cache_hit"))), int(bool(payload.get("success", True))),
                    error_text,
                ),
            )
            return int(cursor.lastrowid)

    def list_model_usage(self, limit: int = 100) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM ai_model_usage_records "
                    "ORDER BY model_usage_id DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
            ]

    def model_usage_statistics(self) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            summary = connection.execute(
                """
                SELECT COUNT(*) AS call_count,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                       COALESCE(SUM(CASE WHEN complexity='SIMPLE' THEN 1 ELSE 0 END), 0) AS simple_calls,
                       COALESCE(SUM(CASE WHEN complexity='MEDIUM' THEN 1 ELSE 0 END), 0) AS medium_calls,
                       COALESCE(SUM(CASE WHEN complexity='COMPLEX' THEN 1 ELSE 0 END), 0) AS complex_calls
                FROM ai_model_usage_records
                """
            ).fetchone()
            by_model = [
                dict(row) for row in connection.execute(
                    """
                    SELECT CASE WHEN actual_model_id<>'' THEN actual_model_id ELSE model_id END AS model_id,
                           COUNT(*) AS call_count,
                           COALESCE(SUM(total_tokens), 0) AS total_tokens
                    FROM ai_model_usage_records
                    GROUP BY CASE WHEN actual_model_id<>'' THEN actual_model_id ELSE model_id END
                    ORDER BY call_count DESC, model_id
                    """
                ).fetchall()
            ]
        return {**dict(summary), "by_model": by_model}

    def set_default_model(self, model_profile_id: int) -> None:
        with connect_analysis_database(self.database_path) as connection:
            exists = connection.execute(
                "SELECT 1 FROM model_profiles WHERE model_profile_id = ? AND is_active = 1",
                (int(model_profile_id),),
            ).fetchone()
            if exists is None:
                raise ValidationError("模型配置不存在")
            connection.execute("UPDATE model_profiles SET is_default = 0")
            connection.execute(
                "UPDATE model_profiles SET is_default = 1 WHERE model_profile_id = ?",
                (int(model_profile_id),),
            )

    def record_model_connection_test(
        self,
        model_profile_id: int,
        *,
        connected: bool,
        error: str = "",
    ) -> None:
        safe_error = " ".join(str(error or "").split())[:500]
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE model_profiles
                SET connection_status = ?,
                    last_connection_test_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                    last_connection_error = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE model_profile_id = ? AND is_active = 1
                """,
                ("CONNECTED" if connected else "FAILED", safe_error, int(model_profile_id)),
            )
            if cursor.rowcount != 1:
                raise ValidationError("模型配置不存在")

    def delete_model_profile(self, model_profile_id: int) -> dict[str, Any]:
        """Delete an unused model and cryptographically erase its saved key.

        Completed analysis history retains exact model/version references, so a
        profile already used by any analysis cannot be physically deleted.
        """
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE")
            profile = connection.execute(
                """
                SELECT profile_name, is_default, credential_id
                FROM model_profiles
                WHERE model_profile_id = ? AND is_active = 1
                """,
                (int(model_profile_id),),
            ).fetchone()
            if profile is None:
                raise ValidationError("模型配置不存在或已删除")
            analysis_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM analysis_runs WHERE model_profile_id = ?",
                    (int(model_profile_id),),
                ).fetchone()[0]
            )
            if analysis_count:
                raise ValidationError(
                    f"该模型已被{analysis_count}条分析历史引用，为保护追溯记录不能删除"
                )
            connection.execute(
                """
                UPDATE model_profile_versions
                SET api_key_cipher = zeroblob(length(api_key_cipher)),
                    api_key_hint = '', extra_parameters_json = '{}',
                    reasoning_effort = '', thinking_mode = 'disabled'
                WHERE model_profile_id = ?
                """,
                (int(model_profile_id),),
            )
            connection.execute(
                "DELETE FROM model_profile_versions WHERE model_profile_id = ?",
                (int(model_profile_id),),
            )
            connection.execute(
                """
                UPDATE ai_model_routing_settings
                SET selection_mode='AUTO', manual_model_profile_id=NULL,
                    manual_model_id='',
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE manual_model_profile_id=?
                """,
                (int(model_profile_id),),
            )
            connection.execute(
                "DELETE FROM model_profiles WHERE model_profile_id = ?",
                (int(model_profile_id),),
            )
            credential_id = profile["credential_id"]
            credential_deleted = False
            if credential_id is not None:
                remaining = int(
                    connection.execute(
                        "SELECT COUNT(*) FROM model_profiles "
                        "WHERE credential_id=? AND is_active=1",
                        (int(credential_id),),
                    ).fetchone()[0]
                )
                if remaining == 0:
                    connection.execute(
                        "UPDATE provider_credentials "
                        "SET api_key_cipher=zeroblob(length(api_key_cipher)), "
                        "api_key_hint='', is_active=0 WHERE credential_id=?",
                        (int(credential_id),),
                    )
                    connection.execute(
                        "DELETE FROM provider_credentials WHERE credential_id=?",
                        (int(credential_id),),
                    )
                    credential_deleted = True
            connection.commit()
            return {
                "model_profile_id": int(model_profile_id),
                "profile_name": str(profile["profile_name"]),
                "was_default": bool(profile["is_default"]),
                "shared_credential_deleted": credential_deleted,
            }
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # ----- AI analysis history -----

    def create_analysis_run(self, payload: Mapping[str, Any]) -> int:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO analysis_runs(
                    group_id, user_goal, model_profile_id, model_version_id, status,
                    prompt_rule_version, model_parameters_json,
                    account_snapshot_ids_json, personal_document_ids_json,
                    guide_document_ids_json, price_record_ids_json, investment_ids_json,
                    account_value_record_ids_json,
                    completeness_json, shortfalls_json, evidence_registry_json
                ) VALUES (?, ?, ?, ?, 'PREPARING', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["group_id"]), _required(payload.get("user_goal"), "用户目标"),
                    payload.get("model_profile_id"), payload.get("model_version_id"),
                    payload["prompt_rule_version"], _json(payload.get("model_parameters", {})),
                    _json(payload.get("snapshot_ids", [])),
                    _json(payload.get("personal_document_ids", [])),
                    _json(payload.get("guide_document_ids", [])),
                    _json(payload.get("price_record_ids", [])),
                    _json(payload.get("investment_ids", [])),
                    _json(payload.get("account_value_record_ids", [])),
                    _json(payload.get("completeness", {})),
                    _json(payload.get("shortfalls", [])),
                    _json(payload.get("evidence_registry", {})),
                ),
            )
            return int(cursor.lastrowid)

    def complete_analysis_run(
        self,
        analysis_run_id: int,
        *,
        status: str,
        raw_output: str,
        validation: Mapping[str, Any],
        final_output: Mapping[str, Any] | None = None,
        evidence: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        if status not in {"BLOCKED", "MODEL_FAILED", "VALIDATION_FAILED", "COMPLETED"}:
            raise ValidationError("分析完成状态不合法")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE analysis_runs
                SET status = ?, raw_model_output = ?, validation_json = ?,
                    final_output_json = ?,
                    completed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE analysis_run_id = ? AND status = 'PREPARING'
                """,
                (
                    status, raw_output, _json(validation),
                    _json(final_output) if final_output is not None else "",
                    int(analysis_run_id),
                ),
            )
            for item in evidence:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO analysis_evidence(
                        analysis_run_id, evidence_type, evidence_external_id,
                        source_position, summary
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_run_id, item["evidence_type"],
                        str(item["evidence_external_id"]), item.get("source_position", ""),
                        item.get("summary", ""),
                    ),
                )
            if status == "COMPLETED" and final_output is not None:
                for plan in final_output.get("plans", []):
                    cursor = connection.execute(
                        """
                        INSERT INTO analysis_plans(
                            analysis_run_id, plan_code, plan_title, plan_summary,
                            confidence, risk_summary, content_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            analysis_run_id, plan["plan_code"], plan["title"],
                            plan["summary"], plan["confidence"], plan["risk_summary"],
                            _json(plan),
                        ),
                    )
                    plan_id = int(cursor.lastrowid)
                    for index, step in enumerate(plan["steps"], start=1):
                        connection.execute(
                            """
                            INSERT INTO analysis_steps(
                                analysis_plan_id, step_order, action_text, reason,
                                cash_cost, game_coin_cost, time_cost,
                                expected_improvement, risk, confidence, source_ids_json
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                plan_id, index, step["action"], step["reason"],
                                step["cash_cost"], step["game_coin_cost"],
                                step["time_cost"], step["expected_improvement"],
                                step["risk"], step["confidence"],
                                _json(step["source_ids"]),
                            ),
                        )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list_analysis_runs(self, group_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            if group_id is None:
                rows = connection.execute(
                    """
                    SELECT r.*, p.profile_name, v.model_name,
                           gv.version_code AS game_version_code,
                           gv.version_name AS game_version_name
                    FROM analysis_runs r
                    LEFT JOIN model_profiles p ON p.model_profile_id = r.model_profile_id
                    LEFT JOIN model_profile_versions v ON v.model_version_id = r.model_version_id
                    LEFT JOIN analysis_game_versions gv ON gv.analysis_run_id = r.analysis_run_id
                    ORDER BY r.created_at DESC, r.analysis_run_id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT r.*, p.profile_name, v.model_name,
                           gv.version_code AS game_version_code,
                           gv.version_name AS game_version_name
                    FROM analysis_runs r
                    LEFT JOIN model_profiles p ON p.model_profile_id = r.model_profile_id
                    LEFT JOIN model_profile_versions v ON v.model_version_id = r.model_version_id
                    LEFT JOIN analysis_game_versions gv ON gv.analysis_run_id = r.analysis_run_id
                    WHERE r.group_id = ?
                    ORDER BY r.created_at DESC, r.analysis_run_id DESC LIMIT ?
                    """,
                    (int(group_id), limit),
                ).fetchall()
            return [dict(row) for row in rows]

    def get_analysis_run(self, analysis_run_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                """
                SELECT r.*, p.profile_name, v.model_name, v.version_no
                FROM analysis_runs r
                LEFT JOIN model_profiles p ON p.model_profile_id = r.model_profile_id
                LEFT JOIN model_profile_versions v ON v.model_version_id = r.model_version_id
                WHERE r.analysis_run_id = ?
                """,
                (int(analysis_run_id),),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            for field in (
                "model_parameters_json", "account_snapshot_ids_json",
                "personal_document_ids_json", "guide_document_ids_json",
                "price_record_ids_json", "investment_ids_json", "completeness_json",
                "account_value_record_ids_json",
                "shortfalls_json", "evidence_registry_json", "validation_json",
            ):
                result[field.removesuffix("_json")] = json.loads(result[field] or "{}")
            result["final_output"] = json.loads(result["final_output_json"]) if result["final_output_json"] else None
            evidence = connection.execute(
                "SELECT * FROM analysis_evidence WHERE analysis_run_id = ? ORDER BY evidence_type, evidence_external_id",
                (int(analysis_run_id),),
            ).fetchall()
            result["evidence"] = [dict(item) for item in evidence]
            version = connection.execute(
                "SELECT * FROM analysis_game_versions WHERE analysis_run_id=?",
                (int(analysis_run_id),),
            ).fetchone()
            if version is None:
                result["game_version"] = None
                result["game_version_status"] = "LEGACY_UNBOUND"
            else:
                result["game_version"] = dict(version)
                result["game_version"]["impact"] = json.loads(
                    result["game_version"].pop("impact_json") or "{}"
                )
                result["game_version_status"] = "BOUND"
            return result

    def set_analysis_adoption(self, analysis_run_id: int, adoption: str) -> None:
        adoption = str(adoption or "").upper()
        if adoption not in MODEL_ADOPTION_STATUSES:
            raise ValidationError("采纳状态不合法")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE analysis_runs
                SET user_adoption = ?,
                    adopted_at = CASE WHEN ? = 'UNDECIDED' THEN NULL
                                      ELSE strftime('%Y-%m-%dT%H:%M:%fZ', 'now') END
                WHERE analysis_run_id = ?
                """,
                (adoption, adoption, int(analysis_run_id)),
            )
            if cursor.rowcount != 1:
                raise ValidationError("分析记录不存在")

    # ----- V0.8.3 growth tasks and user decision memory -----

    @staticmethod
    def _decode_growth_task(row: Mapping[str, Any]) -> dict[str, Any]:
        result = dict(row)
        result["source_evidence"] = json.loads(result.get("source_evidence_json") or "[]")
        result["scoring_basis"] = json.loads(result.get("scoring_basis_json") or "{}")
        return result

    def add_growth_task(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("养成任务必须关联五开组合")
        account_id = payload.get("account_id")
        account_id = None if account_id in (None, "") else int(account_id)
        source_type = str(payload.get("source_type") or "USER_CREATED").upper()
        related_type = str(payload.get("related_type") or "OTHER").upper()
        requested_priority = str(payload.get("priority") or "YELLOW").upper()
        status = str(payload.get("status") or "NOT_STARTED").upper()
        if source_type not in GROWTH_TASK_SOURCES:
            raise ValidationError("养成任务来源不合法")
        if related_type not in GROWTH_TASK_RELATED_TYPES:
            raise ValidationError("养成任务关联类型不合法")
        if requested_priority not in GROWTH_TASK_PRIORITIES:
            raise ValidationError("养成任务优先级不合法")
        if status not in GROWTH_TASK_STATUSES:
            raise ValidationError("养成任务状态不合法")
        task_name = _required(payload.get("task_name"), "任务名称")
        target_text = _required(payload.get("target_text"), "任务目标")
        reason = _required(payload.get("reason"), "任务原因")
        dedup_key = _required(
            payload.get("dedup_key") or f"{related_type}|{task_name}|{target_text}",
            "任务去重标识",
        )
        estimated_game_coin_wan = payload.get("estimated_game_coin_wan")
        if estimated_game_coin_wan not in (None, ""):
            estimated_game_coin_wan = _nonnegative_float(
                estimated_game_coin_wan, "预计游戏币成本"
            )
        actual_game_coin_wan = payload.get("actual_game_coin_wan")
        if actual_game_coin_wan not in (None, ""):
            actual_game_coin_wan = _nonnegative_float(actual_game_coin_wan, "实际游戏币成本")
        evidence = list(payload.get("source_evidence") or [])
        default_scores = {
            "RED": (85, 30, 25, 75),
            "YELLOW": (65, 50, 40, 60),
            "GREEN": (30, 55, 55, 35),
        }
        defaults = default_scores[requested_priority]
        benefit_score = _score_0_100(
            payload.get("benefit_score"), "收益提升评分", default=defaults[0]
        )
        cost_score = _score_0_100(
            payload.get("cost_score"), "投入成本评分", default=defaults[1]
        )
        risk_score = _score_0_100(
            payload.get("risk_score"), "风险评分", default=defaults[2]
        )
        value_impact_score = _score_0_100(
            payload.get("value_impact_score"), "账号价值影响评分", default=defaults[3]
        )
        calculated_score = round(
            benefit_score * 0.35
            + (100 - cost_score) * 0.25
            + (100 - risk_score) * 0.20
            + value_impact_score * 0.20,
            2,
        )
        priority_score = _score_0_100(
            payload.get("priority_score"), "任务优先评分", default=calculated_score
        )
        priority = "RED" if priority_score >= 70 else (
            "YELLOW" if priority_score >= 40 else "GREEN"
        )
        scoring_basis = dict(payload.get("scoring_basis") or {})
        scoring_basis.setdefault(
            "formula",
            "收益提升35% + 低成本25% + 低风险20% + 账号价值影响20%",
        )
        scoring_basis.setdefault("cost_score_meaning", "数值越高表示成本越高")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                """
                SELECT * FROM growth_tasks
                WHERE group_id = ? AND ifnull(account_id, 0) = ifnull(?, 0)
                  AND dedup_key = ?
                  AND status IN ('NOT_STARTED', 'IN_PROGRESS', 'PAUSED')
                ORDER BY growth_task_id DESC LIMIT 1
                """,
                (group_id, account_id, dedup_key),
            ).fetchone()
            if existing is not None:
                result = self._decode_growth_task(existing)
                result["created"] = False
                connection.commit()
                return result
            cursor = connection.execute(
                """
                INSERT INTO growth_tasks(
                    group_id, account_id, task_name, source_type, related_type,
                    related_ref, priority, current_state, target_text,
                    priority_score, benefit_score, cost_score, risk_score,
                    value_impact_score, scoring_basis_json,
                    estimated_cost_text, estimated_game_coin_wan,
                    actual_cost_text, actual_game_coin_wan, reason,
                    expected_effect, status, source_evidence_json,
                    source_analysis_run_id, baseline_snapshot_id,
                    completion_snapshot_id, completion_note, dedup_key,
                    completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id, account_id, task_name, source_type, related_type,
                    str(payload.get("related_ref") or ""), priority,
                    str(payload.get("current_state") or ""), target_text,
                    priority_score, benefit_score, cost_score, risk_score,
                    value_impact_score, _json(scoring_basis),
                    str(payload.get("estimated_cost_text") or ""),
                    estimated_game_coin_wan,
                    str(payload.get("actual_cost_text") or ""), actual_game_coin_wan,
                    reason, str(payload.get("expected_effect") or ""), status,
                    _json(evidence), payload.get("source_analysis_run_id"),
                    payload.get("baseline_snapshot_id"),
                    payload.get("completion_snapshot_id"),
                    str(payload.get("completion_note") or ""), dedup_key,
                    payload.get("completed_at"),
                ),
            )
            task_id = int(cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO growth_task_events(
                    growth_task_id, event_type, old_status, new_status, note, evidence_json
                ) VALUES (?, 'CREATED', NULL, ?, ?, ?)
                """,
                (task_id, status, f"任务来源：{source_type}", _json(evidence)),
            )
            row = connection.execute(
                "SELECT * FROM growth_tasks WHERE growth_task_id = ?", (task_id,)
            ).fetchone()
            connection.commit()
            result = self._decode_growth_task(row)
            result["created"] = True
            return result
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_growth_task(self, growth_task_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM growth_tasks WHERE growth_task_id = ?",
                (int(growth_task_id),),
            ).fetchone()
            return None if row is None else self._decode_growth_task(row)

    def list_growth_tasks(
        self,
        group_id: int | None = None,
        *,
        account_id: int | None = None,
        statuses: Sequence[str] | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        values: list[Any] = []
        if group_id is not None:
            clauses.append("group_id = ?")
            values.append(int(group_id))
        if account_id is not None:
            clauses.append("account_id = ?")
            values.append(int(account_id))
        normalized_statuses = [str(item).upper() for item in (statuses or [])]
        if normalized_statuses:
            if any(item not in GROWTH_TASK_STATUSES for item in normalized_statuses):
                raise ValidationError("养成任务筛选状态不合法")
            clauses.append("status IN (" + ",".join("?" for _ in normalized_statuses) + ")")
            values.extend(normalized_statuses)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        values.append(max(1, int(limit)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM growth_tasks" + where
                + " ORDER BY priority_score DESC, created_at DESC, "
                "growth_task_id DESC LIMIT ?",
                values,
            ).fetchall()
            return [self._decode_growth_task(row) for row in rows]

    def update_growth_task_status(
        self,
        growth_task_id: int,
        status: str,
        *,
        note: str = "",
        actual_cost_text: str | None = None,
        actual_game_coin_wan: float | None = None,
        completion_snapshot_id: int | None = None,
        evidence: Sequence[Mapping[str, Any] | str] = (),
    ) -> dict[str, Any]:
        status = str(status or "").upper()
        if status not in GROWTH_TASK_STATUSES:
            raise ValidationError("养成任务状态不合法")
        if actual_game_coin_wan is not None:
            actual_game_coin_wan = _nonnegative_float(actual_game_coin_wan, "实际游戏币成本")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM growth_tasks WHERE growth_task_id = ?",
                (int(growth_task_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("养成任务不存在")
            completed_at_sql = (
                "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
                if status == "COMPLETED"
                else "NULL"
            )
            connection.execute(
                f"""
                UPDATE growth_tasks
                SET status = ?,
                    actual_cost_text = coalesce(?, actual_cost_text),
                    actual_game_coin_wan = coalesce(?, actual_game_coin_wan),
                    completion_snapshot_id = coalesce(?, completion_snapshot_id),
                    completion_note = CASE WHEN ? <> '' THEN ? ELSE completion_note END,
                    completed_at = {completed_at_sql},
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE growth_task_id = ?
                """,
                (
                    status, actual_cost_text, actual_game_coin_wan,
                    completion_snapshot_id, note, note, int(growth_task_id),
                ),
            )
            connection.execute(
                """
                INSERT INTO growth_task_events(
                    growth_task_id, event_type, old_status, new_status, note, evidence_json
                ) VALUES (?, 'STATUS_CHANGED', ?, ?, ?, ?)
                """,
                (
                    int(growth_task_id), current["status"], status,
                    str(note or ""), _json(list(evidence)),
                ),
            )
            row = connection.execute(
                "SELECT * FROM growth_tasks WHERE growth_task_id = ?",
                (int(growth_task_id),),
            ).fetchone()
            connection.commit()
            return self._decode_growth_task(row)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def list_growth_task_events(self, growth_task_id: int) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM growth_task_events
                WHERE growth_task_id = ? ORDER BY task_event_id
                """,
                (int(growth_task_id),),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["evidence"] = json.loads(item.get("evidence_json") or "[]")
                result.append(item)
            return result

    def add_growth_task_review(self, payload: Mapping[str, Any]) -> int:
        result_status = str(payload.get("result_status") or "NOT_VERIFIED").upper()
        if result_status not in {"ACHIEVED", "PARTIAL", "NOT_VERIFIED", "NOT_ACHIEVED"}:
            raise ValidationError("任务复盘结果不合法")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO growth_task_reviews(
                    growth_task_id, before_snapshot_id, after_snapshot_id,
                    expected_effect, actual_effect, result_status, evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["growth_task_id"]), payload.get("before_snapshot_id"),
                    payload.get("after_snapshot_id"),
                    str(payload.get("expected_effect") or ""),
                    _required(payload.get("actual_effect"), "实际变化"), result_status,
                    _json(list(payload.get("evidence") or [])),
                ),
            )
            return int(cursor.lastrowid)

    def list_growth_task_reviews(self, growth_task_id: int) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM growth_task_reviews
                WHERE growth_task_id = ?
                ORDER BY created_at DESC, task_review_id DESC
                """,
                (int(growth_task_id),),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["evidence"] = json.loads(item.get("evidence_json") or "[]")
                result.append(item)
            return result

    def add_user_decision(self, payload: Mapping[str, Any]) -> int:
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("用户决策必须关联五开组合")
        account_id = payload.get("account_id")
        account_id = None if account_id in (None, "") else int(account_id)
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO user_decisions(
                    group_id, account_id, recommendation, user_choice, reason,
                    preference_tags_json, source_analysis_run_id, evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id, account_id,
                    _required(payload.get("recommendation"), "AI建议"),
                    _required(payload.get("user_choice"), "用户选择"),
                    str(payload.get("reason") or ""),
                    _json(list(payload.get("preference_tags") or [])),
                    payload.get("source_analysis_run_id"),
                    _json(list(payload.get("evidence") or [])),
                ),
            )
            return int(cursor.lastrowid)

    def list_user_decisions(self, group_id: int, limit: int = 100) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM user_decisions WHERE group_id = ?
                ORDER BY created_at DESC, user_decision_id DESC LIMIT ?
                """,
                (int(group_id), max(1, int(limit))),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["preference_tags"] = json.loads(item.get("preference_tags_json") or "[]")
                item["evidence"] = json.loads(item.get("evidence_json") or "[]")
                result.append(item)
            return result

    def add_user_behavior_observation(self, payload: Mapping[str, Any]) -> int | None:
        """Append one detected behavior signal; duplicate chat messages are ignored."""

        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("行为观察必须关联五开组合")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO user_behavior_observations(
                    group_id, conversation_id, message_id, category,
                    preference_key, source_text, source_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, message_id, category, preference_key) DO NOTHING
                """,
                (
                    group_id,
                    str(payload.get("conversation_id") or ""),
                    payload.get("message_id"),
                    _required(payload.get("category"), "偏好分类"),
                    _required(payload.get("preference_key"), "偏好标识"),
                    _required(payload.get("source_text"), "原始用户文本"),
                    _required(payload.get("source_hash"), "来源摘要"),
                ),
            )
            return int(cursor.lastrowid) if cursor.rowcount else None

    def list_user_behavior_observations(
        self,
        group_id: int,
        *,
        category: str = "",
        preference_key: str = "",
        since_days: int = 180,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?", "created_time >= datetime('now', ?)"]
        params: list[Any] = [int(group_id), f"-{max(1, int(since_days))} days"]
        if category:
            clauses.append("category=?")
            params.append(str(category))
        if preference_key:
            clauses.append("preference_key=?")
            params.append(str(preference_key))
        params.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM user_behavior_observations WHERE "
                + " AND ".join(clauses)
                + " ORDER BY created_time DESC, observation_id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_user_behavior_profile_candidate(self, payload: Mapping[str, Any]) -> int:
        """Create an unconfirmed candidate.  It cannot affect analysis while pending."""

        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("行为画像必须关联五开组合")
        category = _required(payload.get("category"), "偏好分类")
        preference_key = _required(payload.get("preference_key"), "偏好标识")
        with connect_analysis_database(self.database_path) as connection:
            existing = connection.execute(
                """
                SELECT profile_id FROM user_behavior_profiles
                WHERE group_id=? AND category=? AND preference_key=?
                  AND status IN ('PENDING', 'ACTIVE')
                ORDER BY profile_id DESC LIMIT 1
                """,
                (group_id, category, preference_key),
            ).fetchone()
            if existing is not None:
                return int(existing["profile_id"])
            cursor = connection.execute(
                """
                INSERT INTO user_behavior_profiles(
                    group_id, category, preference_key, preference, confidence,
                    source, confirmed, status, support_count, evidence_json
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 'PENDING', ?, ?)
                """,
                (
                    group_id,
                    category,
                    preference_key,
                    _required(payload.get("preference"), "偏好内容"),
                    max(0.0, min(float(payload.get("confidence") or 0), 1.0)),
                    str(payload.get("source") or "USER_BEHAVIOR_DETECTION"),
                    max(1, int(payload.get("support_count") or 1)),
                    _json(list(payload.get("evidence") or [])),
                ),
            )
            profile_id = int(cursor.lastrowid)
            connection.execute(
                "INSERT INTO user_behavior_profile_events(profile_id,event_type,note) "
                "VALUES (?, 'CANDIDATE_CREATED', ?)",
                (profile_id, str(payload.get("event_note") or "重复行为达到候选阈值")),
            )
            return profile_id

    @staticmethod
    def _decode_user_behavior_profile(row: Mapping[str, Any]) -> dict[str, Any]:
        item = dict(row)
        item["confirmed"] = bool(item.get("confirmed"))
        item["evidence"] = json.loads(item.get("evidence_json") or "[]")
        return item

    def get_user_behavior_profile(self, profile_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM user_behavior_profiles WHERE profile_id=?",
                (int(profile_id),),
            ).fetchone()
        return self._decode_user_behavior_profile(row) if row is not None else None

    def list_user_behavior_profiles(
        self,
        group_id: int,
        *,
        statuses: Sequence[str] = (),
        category: str = "",
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        params: list[Any] = [int(group_id)]
        normalized_statuses = [str(value) for value in statuses if str(value)]
        if normalized_statuses:
            clauses.append("status IN (" + ",".join("?" for _ in normalized_statuses) + ")")
            params.extend(normalized_statuses)
        if category:
            clauses.append("category=?")
            params.append(str(category))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM user_behavior_profiles WHERE "
                + " AND ".join(clauses)
                + " ORDER BY updated_time DESC, profile_id DESC",
                tuple(params),
            ).fetchall()
        return [self._decode_user_behavior_profile(row) for row in rows]

    def transition_user_behavior_profile(
        self,
        profile_id: int,
        action: str,
        *,
        note: str = "",
    ) -> dict[str, Any]:
        transitions = {
            "CONFIRM": ("ACTIVE", 1, "confirmed_time", "CONFIRMED"),
            "REJECT": ("REJECTED", 0, "rejected_time", "REJECTED"),
            "REVOKE": ("REVOKED", 0, "revoked_time", "REVOKED"),
        }
        normalized = str(action or "").strip().upper()
        if normalized not in transitions:
            raise ValidationError("不支持的行为画像操作")
        status, confirmed, time_column, event_type = transitions[normalized]
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM user_behavior_profiles WHERE profile_id=?",
                (int(profile_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("行为画像不存在")
            allowed = {"CONFIRM": {"PENDING"}, "REJECT": {"PENDING"}, "REVOKE": {"ACTIVE"}}
            if str(current["status"]) not in allowed[normalized]:
                raise ValidationError(f"当前状态{current['status']}不能执行{normalized}")
            connection.execute(
                f"""
                UPDATE user_behavior_profiles
                SET status=?, confirmed=?, {time_column}=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                    updated_time=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE profile_id=?
                """,
                (status, confirmed, int(profile_id)),
            )
            connection.execute(
                "INSERT INTO user_behavior_profile_events(profile_id,event_type,note) VALUES (?,?,?)",
                (int(profile_id), event_type, str(note or "")),
            )
        updated = self.get_user_behavior_profile(int(profile_id))
        if updated is None:
            raise ValidationError("行为画像状态更新后读取失败")
        return updated

    def list_user_behavior_profile_events(self, profile_id: int) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM user_behavior_profile_events WHERE profile_id=? "
                "ORDER BY created_time, event_id",
                (int(profile_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def bind_analysis_game_version(
        self, analysis_run_id: int, game_version: Mapping[str, Any]
    ) -> int:
        """Bind once; later rule changes never rewrite historical analyses."""
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO analysis_game_versions(
                    analysis_run_id, game_version_id, version_code, version_name, impact_json
                ) VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(analysis_run_id) DO NOTHING
                """,
                (
                    int(analysis_run_id),
                    int(game_version["game_version_id"]),
                    str(game_version["version_code"]),
                    str(game_version.get("version_name") or ""),
                    _json(dict(game_version.get("impact") or {})),
                ),
            )
            if cursor.rowcount:
                return int(cursor.lastrowid)
            row = connection.execute(
                "SELECT analysis_game_version_id FROM analysis_game_versions "
                "WHERE analysis_run_id=?",
                (int(analysis_run_id),),
            ).fetchone()
            return int(row["analysis_game_version_id"])

    def get_analysis_game_version(self, analysis_run_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM analysis_game_versions WHERE analysis_run_id=?",
                (int(analysis_run_id),),
            ).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["impact"] = json.loads(result.pop("impact_json") or "{}")
            return result

    def add_complex_planning_run(self, payload: Mapping[str, Any]) -> int:
        status = str(payload.get("result_status") or "INSUFFICIENT_DATA").upper()
        if status not in {"READY", "INSUFFICIENT_DATA", "BLOCKED"}:
            raise ValidationError("复杂规划状态不合法")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO complex_planning_runs(
                    group_id, question, route_type, game_version_code,
                    tool_plan_json, option_comparison_json, result_status, evidence_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["group_id"]),
                    _required(payload.get("question"), "规划问题"),
                    str(payload.get("route_type") or "INVESTMENT"),
                    str(payload.get("game_version_code") or ""),
                    _json(list(payload.get("tool_plan") or [])),
                    _json(list(payload.get("option_comparison") or [])),
                    status,
                    _json(list(payload.get("evidence") or [])),
                ),
            )
            return int(cursor.lastrowid)

    def list_complex_planning_runs(
        self, group_id: int, limit: int = 100
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM complex_planning_runs WHERE group_id=? "
                "ORDER BY complex_planning_run_id DESC LIMIT ?",
                (int(group_id), max(1, int(limit))),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["tool_plan"] = json.loads(item.pop("tool_plan_json") or "[]")
                item["option_comparison"] = json.loads(
                    item.pop("option_comparison_json") or "[]"
                )
                item["evidence"] = json.loads(item.pop("evidence_json") or "[]")
                result.append(item)
            return result

    # ----- V1.0 query routing and investment decision trace -----

    def record_query_route(
        self,
        *,
        group_id: int,
        question: str,
        route: Mapping[str, Any],
        conversation_id: str = "",
        used_sources: Sequence[str] = (),
        model_called: bool = False,
    ) -> int:
        import hashlib

        question_hash = hashlib.sha256(str(question).encode("utf-8")).hexdigest()
        primary_type = str(route["primary_type"])
        # The V1.0 audit table intentionally keeps its five stable storage
        # categories. More specific P0 sub-routes remain visible in the chat
        # diagnostic payload but map to their stable parent for persistence,
        # avoiding a business-database schema migration.
        stored_primary_type = {
            "TEAM_ANALYSIS": "ACCOUNT",
            "ACCOUNT_DIAGNOSTIC": "ACCOUNT",
            "KNOWLEDGE_QUERY": "KNOWLEDGE",
            "KNOWLEDGE_GAP_SEARCH": "KNOWLEDGE",
            "ACTIVITY_RECOMMENDATION": "KNOWLEDGE",
            "EQUIPMENT_DECISION": "INVESTMENT",
            "PET_DECISION": "INVESTMENT",
            "INVESTMENT_ANALYSIS": "INVESTMENT",
            "DOCUMENT_ADAPTATION_ANALYSIS": "ACCOUNT",
            "ASSET_REFERENCE": "INVESTMENT",
        }.get(primary_type, primary_type)
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO query_route_logs(
                    conversation_id, group_id, question_hash, primary_type,
                    required_sources_json, optional_sources_json, used_sources_json,
                    model_called
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(conversation_id), int(group_id), question_hash,
                    stored_primary_type, _json(list(route.get("required_sources") or [])),
                    _json(list(route.get("optional_sources") or [])), _json(list(used_sources)),
                    int(bool(model_called)),
                ),
            )
            return int(cursor.lastrowid)

    def save_investment_analysis(
        self,
        *,
        group_id: int,
        result: Mapping[str, Any],
        question: str = "",
        account_id: int | None = None,
        strategic_goal: str = "SELL_GROWTH",
        available_game_coin_wan: float | None = None,
        reserve_floor_game_coin_wan: float = 0,
        evidence: Sequence[str] = (),
        formula_ids: Sequence[int] = (),
    ) -> int:
        options = [dict(item) for item in result.get("options") or []]
        status = "COMPLETE" if result.get("recommended_option") else (
            "BLOCKED" if any((item.get("cash_flow") or {}).get("status") == "BLOCKED" for item in options)
            else "INSUFFICIENT_DATA"
        )
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                INSERT INTO investment_analysis_runs(
                    group_id, account_id, question, strategic_goal,
                    available_game_coin_wan, reserve_floor_game_coin_wan,
                    recommended_option_id, evidence_json, formula_ids_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(group_id), account_id, str(question), str(strategic_goal),
                    available_game_coin_wan, float(reserve_floor_game_coin_wan),
                    result.get("recommended_option"), _json(list(evidence)),
                    _json(list(formula_ids)), status,
                ),
            )
            analysis_id = int(cursor.lastrowid)
            ranked_ids = [
                str(item.get("option_id")) for item in sorted(
                    [row for row in options if (row.get("cash_flow") or {}).get("status") == "PASS"],
                    key=lambda row: (
                        (row.get("roi") or {}).get("roi") is None,
                        -((row.get("roi") or {}).get("roi") or 0),
                    ),
                )
            ]
            for item in options:
                roi_value = (item.get("roi") or {}).get("roi")
                option_code = str(item.get("option_id") or item.get("option_code") or "")
                rank_no = ranked_ids.index(option_code) + 1 if option_code in ranked_ids else None
                connection.execute(
                    """
                    INSERT INTO investment_analysis_options(
                        investment_analysis_id, option_code, option_name, funding_source,
                        game_coin_cost_wan, cash_cost_yuan, expected_improvement,
                        expected_value_gain_game_coin_wan, roi_value, cash_flow_status,
                        operating_capital_impact, risk_text, alternative_text, rank_no,
                        details_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        analysis_id, option_code, str(item.get("name") or option_code),
                        str(item.get("funding_source") or ""), item.get("cost_game_coin_wan"),
                        float(item.get("cash_cost_yuan") or 0),
                        str(item.get("expected_improvement") or ""),
                        item.get("expected_value_gain_game_coin_wan"), roi_value,
                        str((item.get("cash_flow") or {}).get("status") or "INSUFFICIENT_DATA"),
                        str((item.get("cash_flow") or {}).get("message") or ""),
                        str(item.get("risk") or ""), str(item.get("alternative") or ""),
                        rank_no, _json(item),
                    ),
                )
            connection.commit()
            return analysis_id
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # ----- V1.2 advisory improvement schemes (not daily tasks) -----

    @staticmethod
    def _decode_improvement_scheme(row: Mapping[str, Any]) -> dict[str, Any]:
        result = dict(row)
        result["source_evidence"] = json.loads(
            result.get("source_evidence_json") or "[]"
        )
        return result

    def add_improvement_scheme(
        self,
        payload: Mapping[str, Any],
        procurement_items: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("提升方案必须关联五开组合")
        account_id = payload.get("account_id")
        account_id = None if account_id in (None, "") else int(account_id)
        scheme_type = str(payload.get("scheme_type") or "OTHER").upper()
        status = str(payload.get("status") or "ACTIVE").upper()
        source_type = str(payload.get("source_type") or "USER").upper()
        if scheme_type not in IMPROVEMENT_SCHEME_TYPES:
            raise ValidationError("提升方案类型不合法")
        if status not in IMPROVEMENT_SCHEME_STATUSES:
            raise ValidationError("提升方案状态不合法")
        if source_type not in {"USER", "AI_ADVICE"}:
            raise ValidationError("提升方案来源不合法")
        scheme_name = _required(payload.get("scheme_name"), "方案名称")
        target_text = _required(payload.get("target_text"), "方案目标")
        budget = payload.get("budget_game_coin_wan")
        if budget not in (None, ""):
            budget = _nonnegative_float(budget, "方案预算")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                INSERT INTO improvement_schemes(
                    group_id, account_id, scheme_name, target_text, scheme_type,
                    budget_game_coin_wan, budget_note, expected_benefit,
                    advisor_reason, source_type, source_evidence_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    group_id, account_id, scheme_name, target_text, scheme_type,
                    budget, str(payload.get("budget_note") or ""),
                    str(payload.get("expected_benefit") or ""),
                    str(payload.get("advisor_reason") or ""), source_type,
                    _json(list(payload.get("source_evidence") or [])), status,
                ),
            )
            scheme_id = int(cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO improvement_scheme_events(
                    improvement_scheme_id, event_type, new_value, note
                ) VALUES (?, 'CREATED', ?, ?)
                """,
                (scheme_id, status, f"方案来源：{source_type}"),
            )
            for item in procurement_items:
                item_type = str(item.get("item_type") or "OTHER").upper()
                if item_type not in IMPROVEMENT_ITEM_TYPES:
                    raise ValidationError("采购项目类型不合法")
                item_name = _required(item.get("item_name"), "采购物品名称")
                required = _nonnegative_float(
                    item.get("required_quantity", 1), "需要数量"
                )
                if required <= 0:
                    raise ValidationError("需要数量必须大于0")
                purchased = _nonnegative_float(
                    item.get("purchased_quantity", 0), "已购买数量"
                )
                unit_cost = item.get("estimated_unit_cost_game_coin_wan")
                if unit_cost not in (None, ""):
                    unit_cost = _nonnegative_float(unit_cost, "预计单价")
                item_status = (
                    "COMPLETED" if purchased >= required
                    else ("PARTIAL" if purchased > 0 else "PENDING")
                )
                item_cursor = connection.execute(
                    """
                    INSERT INTO improvement_procurement_items(
                        improvement_scheme_id, account_id, item_type, item_name,
                        target_spec, required_quantity, purchased_quantity,
                        quantity_unit, estimated_unit_cost_game_coin_wan,
                        actual_cost_game_coin_wan, status, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        scheme_id,
                        item.get("account_id") if item.get("account_id") not in (None, "") else account_id,
                        item_type, item_name, str(item.get("target_spec") or ""),
                        required, purchased, str(item.get("quantity_unit") or "个"),
                        unit_cost,
                        _nonnegative_float(item.get("actual_cost_game_coin_wan", 0), "实际成本"),
                        item_status, str(item.get("source") or source_type),
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO improvement_scheme_events(
                        improvement_scheme_id, procurement_item_id, event_type,
                        new_value, note
                    ) VALUES (?, ?, 'PROCUREMENT_ADDED', ?, ?)
                    """,
                    (
                        scheme_id, int(item_cursor.lastrowid),
                        f"{purchased:g}/{required:g}", item_name,
                    ),
                )
            connection.commit()
            return self.get_improvement_scheme(scheme_id) or {}
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_improvement_scheme(
        self, improvement_scheme_id: int
    ) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM improvement_schemes WHERE improvement_scheme_id = ?",
                (int(improvement_scheme_id),),
            ).fetchone()
            if row is None:
                return None
            result = self._decode_improvement_scheme(row)
            result["procurement_items"] = [
                dict(item) for item in connection.execute(
                    """
                    SELECT * FROM improvement_procurement_items
                    WHERE improvement_scheme_id = ?
                    ORDER BY status, procurement_item_id
                    """,
                    (int(improvement_scheme_id),),
                ).fetchall()
            ]
            return result

    def list_improvement_schemes(
        self,
        group_id: int,
        *,
        account_id: int | None = None,
        statuses: Sequence[str] | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["group_id = ?"]
        values: list[Any] = [int(group_id)]
        if account_id is not None:
            clauses.append("account_id = ?")
            values.append(int(account_id))
        normalized = [str(item).upper() for item in (statuses or [])]
        if normalized:
            if any(item not in IMPROVEMENT_SCHEME_STATUSES for item in normalized):
                raise ValidationError("提升方案筛选状态不合法")
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, int(limit)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM improvement_schemes WHERE "
                + " AND ".join(clauses)
                + " ORDER BY updated_at DESC, improvement_scheme_id DESC LIMIT ?",
                values,
            ).fetchall()
        return [
            self.get_improvement_scheme(int(row["improvement_scheme_id"])) or {}
            for row in rows
        ]

    def update_improvement_procurement(
        self,
        procurement_item_id: int,
        *,
        quantity_delta: float,
        note: str,
    ) -> dict[str, Any]:
        delta = _nonnegative_float(quantity_delta, "本次数量")
        if delta <= 0:
            raise ValidationError("本次数量必须大于0")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM improvement_procurement_items WHERE procurement_item_id = ?",
                (int(procurement_item_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("采购项目不存在")
            if current["status"] == "CANCELLED":
                raise ValidationError("采购项目已取消，不能继续更新")
            old_quantity = float(current["purchased_quantity"])
            new_quantity = old_quantity + delta
            required = float(current["required_quantity"])
            new_status = "COMPLETED" if new_quantity >= required else "PARTIAL"
            connection.execute(
                """
                UPDATE improvement_procurement_items
                SET purchased_quantity = ?, status = ?,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE procurement_item_id = ?
                """,
                (new_quantity, new_status, int(procurement_item_id)),
            )
            scheme_id = int(current["improvement_scheme_id"])
            connection.execute(
                """
                INSERT INTO improvement_scheme_events(
                    improvement_scheme_id, procurement_item_id, event_type,
                    old_value, new_value, note
                ) VALUES (?, ?, 'PROCUREMENT_PROGRESS', ?, ?, ?)
                """,
                (
                    scheme_id, int(procurement_item_id), f"{old_quantity:g}",
                    f"{new_quantity:g}", str(note or "用户反馈更新"),
                ),
            )
            pending = int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM improvement_procurement_items
                    WHERE improvement_scheme_id = ?
                      AND status NOT IN ('COMPLETED', 'CANCELLED')
                    """,
                    (scheme_id,),
                ).fetchone()[0]
            )
            total = int(
                connection.execute(
                    "SELECT COUNT(*) FROM improvement_procurement_items WHERE improvement_scheme_id = ?",
                    (scheme_id,),
                ).fetchone()[0]
            )
            if total > 0 and pending == 0:
                connection.execute(
                    """
                    UPDATE improvement_schemes
                    SET status = 'COMPLETED',
                        completed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE improvement_scheme_id = ?
                    """,
                    (scheme_id,),
                )
                connection.execute(
                    """
                    INSERT INTO improvement_scheme_events(
                        improvement_scheme_id, event_type, old_value, new_value, note
                    ) VALUES (?, 'SCHEME_AUTO_COMPLETED', 'ACTIVE', 'COMPLETED', ?)
                    """,
                    (scheme_id, "全部采购缺口已补齐"),
                )
            else:
                connection.execute(
                    """
                    UPDATE improvement_schemes
                    SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE improvement_scheme_id = ?
                    """,
                    (scheme_id,),
                )
            connection.commit()
            return self.get_improvement_scheme(scheme_id) or {}
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def update_improvement_scheme_status(
        self, improvement_scheme_id: int, status: str, *, note: str = ""
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in IMPROVEMENT_SCHEME_STATUSES:
            raise ValidationError("提升方案状态不合法")
        connection = connect_analysis_database(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM improvement_schemes WHERE improvement_scheme_id = ?",
                (int(improvement_scheme_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("提升方案不存在")
            connection.execute(
                """
                UPDATE improvement_schemes
                SET status = ?,
                    completed_at = CASE WHEN ? = 'COMPLETED'
                        THEN strftime('%Y-%m-%dT%H:%M:%fZ', 'now') ELSE completed_at END,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE improvement_scheme_id = ?
                """,
                (normalized, normalized, int(improvement_scheme_id)),
            )
            connection.execute(
                """
                INSERT INTO improvement_scheme_events(
                    improvement_scheme_id, event_type, old_value, new_value, note
                ) VALUES (?, 'STATUS_CHANGED', ?, ?, ?)
                """,
                (
                    int(improvement_scheme_id), current["status"], normalized,
                    str(note or "用户调整方案状态"),
                ),
            )
            connection.commit()
            return self.get_improvement_scheme(int(improvement_scheme_id)) or {}
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def save_ai_upgrade_analysis(self, payload: Mapping[str, Any]) -> int:
        report_text = str(payload.get("report_text") or "").strip()
        if not report_text:
            raise ValidationError("AI提升分析报告不能为空")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO ai_upgrade_analyses(
                    group_id, source_signature, snapshot_ids_json, stage,
                    priorities_json, report_text, analysis_debug_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["group_id"]), str(payload.get("source_signature") or ""),
                    _json(list(payload.get("snapshot_ids") or [])),
                    str(payload.get("stage") or ""),
                    _json(list(payload.get("priorities") or [])), report_text,
                    _json(dict(payload.get("analysis_debug") or {})),
                    str(payload.get("status") or "COMPLETED"),
                ),
            )
            return int(cursor.lastrowid)

    def latest_ai_upgrade_analysis(self, group_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM ai_upgrade_analyses WHERE group_id=? "
                "ORDER BY ai_upgrade_analysis_id DESC LIMIT 1",
                (int(group_id),),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        try:
            result["snapshot_ids"] = json.loads(result.pop("snapshot_ids_json", "[]"))
        except json.JSONDecodeError:
            result["snapshot_ids"] = []
        try:
            result["priorities"] = json.loads(result.pop("priorities_json", "[]"))
        except json.JSONDecodeError:
            result["priorities"] = []
        try:
            result["analysis_debug"] = json.loads(result.pop("analysis_debug_json", "{}"))
        except json.JSONDecodeError:
            result["analysis_debug"] = {}
        return result

    @staticmethod
    def _decode_json_row(row: sqlite3.Row | Mapping[str, Any], *fields: str) -> dict[str, Any]:
        result = dict(row)
        for field in fields:
            key = f"{field}_json"
            raw = result.pop(key, "{}" if field == "payload" else "[]")
            try:
                result[field] = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                result[field] = {} if field == "payload" else []
        return result

    def save_daily_boss_briefing(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        group_id = int(payload["group_id"])
        report_date = _required(payload.get("report_date"), "汇报日期")
        signature = _required(payload.get("source_signature"), "来源签名")
        report_payload = dict(payload.get("payload") or {})
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO daily_boss_briefings(
                    group_id, report_date, source_signature, payload_json, generation_reason
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(group_id, report_date, source_signature) DO NOTHING
                """,
                (
                    group_id, report_date, signature, _json(report_payload),
                    str(payload.get("generation_reason") or "DAILY_STARTUP"),
                ),
            )
            row = connection.execute(
                "SELECT * FROM daily_boss_briefings WHERE group_id=? AND report_date=? "
                "AND source_signature=?",
                (group_id, report_date, signature),
            ).fetchone()
            return self._decode_json_row(row, "payload")

    def list_daily_boss_briefings(
        self, group_id: int, *, limit: int = 31
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM daily_boss_briefings WHERE group_id=? "
                "ORDER BY report_date DESC, briefing_id DESC LIMIT ?",
                (int(group_id), max(1, int(limit))),
            ).fetchall()
        return [self._decode_json_row(row, "payload") for row in rows]

    def save_growth_period_report(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        period_type = str(payload.get("period_type") or "").upper()
        if period_type not in {"WEEK", "MONTH"}:
            raise ValidationError("成长报告类型只能是周报或月报")
        values = (
            int(payload["group_id"]), period_type,
            _required(payload.get("period_start"), "报告开始日期"),
            _required(payload.get("period_end"), "报告结束日期"),
            _required(payload.get("source_signature"), "来源签名"),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO growth_period_reports(
                    group_id, period_type, period_start, period_end,
                    source_signature, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, period_type, period_start, period_end, source_signature)
                DO NOTHING
                """,
                (*values, _json(dict(payload.get("payload") or {}))),
            )
            row = connection.execute(
                "SELECT * FROM growth_period_reports WHERE group_id=? AND period_type=? "
                "AND period_start=? AND period_end=? AND source_signature=?",
                values,
            ).fetchone()
        return self._decode_json_row(row, "payload")

    def list_growth_period_reports(
        self, group_id: int, *, period_type: str | None = None, limit: int = 24
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if period_type:
            normalized = str(period_type).upper()
            if normalized not in {"WEEK", "MONTH"}:
                raise ValidationError("成长报告类型只能是周报或月报")
            clauses.append("period_type=?")
            values.append(normalized)
        values.append(max(1, int(limit)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM growth_period_reports WHERE " + " AND ".join(clauses)
                + " ORDER BY period_end DESC, growth_report_id DESC LIMIT ?",
                values,
            ).fetchall()
        return [self._decode_json_row(row, "payload") for row in rows]

    def record_ai_answer_feedback(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        feedback_type = str(payload.get("feedback_type") or "").upper()
        if feedback_type not in {"CORRECT", "INACCURATE", "REANALYZE"}:
            raise ValidationError("AI回答反馈类型不合法")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO ai_answer_feedback(
                    group_id, conversation_id, message_id, feedback_type,
                    question, answer_excerpt, correction_text, error_category,
                    source_signature, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(payload["group_id"]), str(payload.get("conversation_id") or ""),
                    payload.get("message_id"), feedback_type,
                    str(payload.get("question") or "")[:1000],
                    str(payload.get("answer_excerpt") or "")[:4000],
                    str(payload.get("correction_text") or "")[:2000],
                    str(payload.get("error_category") or "")[:120],
                    str(payload.get("source_signature") or ""),
                    str(payload.get("status") or "RECORDED"),
                ),
            )
            row = connection.execute(
                "SELECT * FROM ai_answer_feedback WHERE feedback_id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
            return dict(row)

    def list_ai_answer_feedback(
        self, group_id: int, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM ai_answer_feedback WHERE group_id=? "
                    "ORDER BY feedback_id DESC LIMIT ?",
                    (int(group_id), max(1, int(limit))),
                ).fetchall()
            ]

    def create_personal_experience(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO personal_experience_entries(
                    group_id, feedback_id, title, content, category,
                    confidence, source, source_signature, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
                """,
                (
                    int(payload["group_id"]), payload.get("feedback_id"),
                    _required(payload.get("title"), "经验标题"),
                    _required(payload.get("content"), "经验内容"),
                    str(payload.get("category") or "USER_CORRECTION"),
                    max(0.0, min(1.0, float(payload.get("confidence") or 0.5))),
                    str(payload.get("source") or "AI_FEEDBACK"),
                    str(payload.get("source_signature") or ""),
                ),
            )
            row = connection.execute(
                "SELECT * FROM personal_experience_entries WHERE experience_id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
            return dict(row)

    def set_personal_experience_status(
        self, experience_id: int, status: str
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in {"CONFIRMED", "REJECTED", "REVOKED"}:
            raise ValidationError("个人经验状态不合法")
        time_column = {
            "CONFIRMED": "confirmed_at", "REJECTED": "rejected_at", "REVOKED": "revoked_at"
        }[normalized]
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                f"UPDATE personal_experience_entries SET status=?, {time_column}="
                "strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), updated_at="
                "strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE experience_id=?",
                (normalized, int(experience_id)),
            )
            if cursor.rowcount != 1:
                raise ValidationError("个人经验候选不存在")
            row = connection.execute(
                "SELECT * FROM personal_experience_entries WHERE experience_id=?",
                (int(experience_id),),
            ).fetchone()
            return dict(row)

    def list_personal_experiences(
        self, group_id: int, *, statuses: Sequence[str] | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized = [str(value).upper() for value in (statuses or [])]
        if normalized:
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, int(limit)))
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM personal_experience_entries WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY updated_at DESC, experience_id DESC LIMIT ?",
                    values,
                ).fetchall()
            ]

    def record_model_failover(self, payload: Mapping[str, Any]) -> int:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO model_failover_events(
                    conversation_id, group_id, task_type, requested_model_id,
                    failed_model_id, fallback_model_id, failure_reason,
                    fallback_success, actual_model_id, latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(payload.get("conversation_id") or ""), payload.get("group_id"),
                    str(payload.get("task_type") or ""),
                    _required(payload.get("requested_model_id"), "请求模型"),
                    _required(payload.get("failed_model_id"), "失败模型"),
                    str(payload.get("fallback_model_id") or ""),
                    _required(payload.get("failure_reason"), "失败原因")[:2000],
                    int(bool(payload.get("fallback_success"))),
                    str(payload.get("actual_model_id") or ""),
                    max(0, int(payload.get("latency_ms") or 0)),
                ),
            )
            return int(cursor.lastrowid)

    def list_model_failovers(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM model_failover_events "
                    "ORDER BY failover_event_id DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
            ]

    def create_ai_error_case(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Create an inert error-learning candidate; confirmation is mandatory."""

        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO ai_error_cases(
                    group_id, conversation_id, question, original_answer,
                    user_correction, final_result, error_category,
                    source_signature, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
                """,
                (
                    int(payload["group_id"]),
                    str(payload.get("conversation_id") or ""),
                    str(payload.get("question") or "")[:2000],
                    str(payload.get("original_answer") or "")[:8000],
                    _required(payload.get("user_correction"), "用户纠正")[:4000],
                    str(payload.get("final_result") or "")[:8000],
                    str(payload.get("error_category") or "USER_CORRECTION")[:120],
                    str(payload.get("source_signature") or ""),
                ),
            )
            row = connection.execute(
                "SELECT * FROM ai_error_cases WHERE error_case_id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
        return dict(row)

    def transition_ai_error_case(
        self, error_case_id: int, status: str, *, final_result: str = ""
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in {"CONFIRMED", "REJECTED", "REVOKED"}:
            raise ValidationError("AI错误案例状态不合法")
        time_column = {
            "CONFIRMED": "confirmed_at",
            "REJECTED": "rejected_at",
            "REVOKED": "revoked_at",
        }[normalized]
        allowed = {
            "CONFIRMED": {"PENDING"},
            "REJECTED": {"PENDING"},
            "REVOKED": {"CONFIRMED"},
        }[normalized]
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM ai_error_cases WHERE error_case_id=?",
                (int(error_case_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("AI错误案例不存在")
            if str(current["status"]) not in allowed:
                raise ValidationError("当前AI错误案例状态不允许该操作")
            connection.execute(
                f"""
                UPDATE ai_error_cases
                SET status=?, {time_column}=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                    final_result=CASE WHEN ?<>'' THEN ? ELSE final_result END,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE error_case_id=?
                """,
                (normalized, str(final_result), str(final_result)[:8000], int(error_case_id)),
            )
            row = connection.execute(
                "SELECT * FROM ai_error_cases WHERE error_case_id=?",
                (int(error_case_id),),
            ).fetchone()
        return dict(row)

    def list_ai_error_cases(
        self,
        group_id: int,
        *,
        statuses: Sequence[str] = (),
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized = [str(value).upper() for value in statuses if str(value)]
        if normalized:
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, int(limit)))
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM ai_error_cases WHERE " + " AND ".join(clauses)
                    + " ORDER BY updated_at DESC, error_case_id DESC LIMIT ?",
                    values,
                ).fetchall()
            ]

    # ------------------------------------------------------------------
    # V8.0 intelligent operations records.  These methods only touch the
    # analysis database; account facts, assets and knowledge remain separate.

    @staticmethod
    def _decode_v8_json(row: Mapping[str, Any], *fields: str) -> dict[str, Any]:
        item = dict(row)
        for field in fields:
            raw = item.pop(f"{field}_json", "{}")
            try:
                item[field] = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                item[field] = [] if field in {
                    "assumptions", "risks", "past_advice", "actual_execution",
                    "next_adjustment", "evidence",
                } else {}
        return item

    def create_long_term_memory_candidate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        category = str(payload.get("memory_category") or "").upper()
        if category not in {
            "FIXED_PREFERENCE", "HISTORICAL_DECISION", "AI_CORRECTION", "LONG_TERM_GOAL",
        }:
            raise ValidationError("长期记忆分类不合法")
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("长期记忆必须关联五开组合")
        source_signature = _required(payload.get("source_signature"), "记忆来源签名")
        values = (
            group_id,
            category,
            _required(payload.get("title"), "记忆标题")[:240],
            _json(dict(payload.get("content") or {})),
            str(payload.get("source_type") or "USER_CONFIRMED_INPUT")[:120],
            str(payload.get("source_ref_id") or "")[:200],
            source_signature,
            max(0.0, min(1.0, float(payload.get("confidence") or 1.0))),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO long_term_memory_registry(
                    group_id, memory_category, title, content_json, source_type,
                    source_ref_id, source_signature, confidence, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CANDIDATE')
                ON CONFLICT(
                    group_id, memory_category, source_type, source_ref_id, source_signature
                ) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                """
                SELECT * FROM long_term_memory_registry
                WHERE group_id=? AND memory_category=? AND source_type=?
                  AND source_ref_id=? AND source_signature=?
                """,
                (values[0], values[1], values[4], values[5], values[6]),
            ).fetchone()
            if row is None:
                raise ValidationError("长期记忆候选创建失败")
            memory_id = int(row["memory_id"])
            exists = connection.execute(
                "SELECT 1 FROM long_term_memory_events WHERE memory_id=?",
                (memory_id,),
            ).fetchone()
            if exists is None:
                connection.execute(
                    "INSERT INTO long_term_memory_events(memory_id,event_type,note) "
                    "VALUES (?, 'CANDIDATE_CREATED', ?)",
                    (memory_id, str(payload.get("note") or "用户提交长期记忆候选")),
                )
        return self.get_long_term_memory(memory_id) or {}

    def list_group_chat_messages(
        self,
        group_id: int,
        *,
        roles: Sequence[str] = ("user",),
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Return bounded chat history for read-only memory discovery.

        These rows are evidence only.  They never become long-term memory until
        the user explicitly creates and confirms a candidate.
        """
        normalized_roles = [str(value) for value in roles if str(value)]
        clauses = ["c.group_id=?"]
        values: list[Any] = [int(group_id)]
        if normalized_roles:
            clauses.append(
                "m.role IN (" + ",".join("?" for _ in normalized_roles) + ")"
            )
            values.extend(normalized_roles)
        values.append(max(1, min(int(limit), 2000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT m.message_id, m.conversation_id, m.role, m.content,
                       m.question_type, m.created_at
                FROM ai_chat_messages m
                JOIN ai_conversations c ON c.conversation_id=m.conversation_id
                WHERE """
                + " AND ".join(clauses)
                + " ORDER BY m.message_id DESC LIMIT ?",
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def list_ai_long_term_memory_entries(
        self,
        group_id: int,
        *,
        memory_types: Sequence[str] = ("USER_RULES", "LONG_TERM_GOAL"),
    ) -> list[dict[str, Any]]:
        """Read original confirmed AI rules/goals for the memory center.

        ``ACCOUNT_FACTS`` is deliberately excluded: it is a structured fact
        cache rather than a user preference, requirement, or rule.
        """

        normalized = [str(value) for value in memory_types if str(value)]
        if not normalized:
            return []
        placeholders = ",".join("?" for _ in normalized)
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM ai_long_term_memory "
                f"WHERE group_id=? AND memory_type IN ({placeholders}) "
                "ORDER BY memory_id ASC",
                (int(group_id), *normalized),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["content"] = json.loads(str(item.get("content_json") or "{}"))
            except json.JSONDecodeError:
                item["content"] = {"text": str(item.get("content_json") or "")}
            result.append(item)
        return result

    def get_long_term_memory(self, memory_id: int) -> dict[str, Any] | None:
        with connect_analysis_database(self.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM long_term_memory_registry WHERE memory_id=?",
                (int(memory_id),),
            ).fetchone()
        return self._decode_v8_json(row, "content") if row is not None else None

    def list_long_term_memories(
        self,
        group_id: int,
        *,
        statuses: Sequence[str] = (),
        categories: Sequence[str] = (),
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized_statuses = [str(value).upper() for value in statuses if str(value)]
        if normalized_statuses:
            clauses.append("status IN (" + ",".join("?" for _ in normalized_statuses) + ")")
            values.extend(normalized_statuses)
        normalized_categories = [str(value).upper() for value in categories if str(value)]
        if normalized_categories:
            clauses.append(
                "memory_category IN (" + ",".join("?" for _ in normalized_categories) + ")"
            )
            values.extend(normalized_categories)
        values.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM long_term_memory_registry WHERE " + " AND ".join(clauses)
                + " ORDER BY updated_at DESC, memory_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [self._decode_v8_json(row, "content") for row in rows]

    def transition_long_term_memory(
        self, memory_id: int, action: str, *, note: str = ""
    ) -> dict[str, Any]:
        normalized = str(action or "").upper()
        transitions = {
            "CONFIRM": ("CONFIRMED", "confirmed_at", "CONFIRMED", {"CANDIDATE"}),
            "REVOKE": ("ABANDONED", "abandoned_at", "REVOKED", {"CONFIRMED"}),
            "DELETE": (
                "ABANDONED", "deleted_at", "DELETED", {"CANDIDATE", "CONFIRMED"}
            ),
        }
        if normalized not in transitions:
            raise ValidationError("不支持的长期记忆操作")
        status, time_column, event_type, allowed = transitions[normalized]
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM long_term_memory_registry WHERE memory_id=?",
                (int(memory_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("长期记忆不存在")
            if str(current["status"]) not in allowed:
                raise ValidationError(f"当前状态{current['status']}不能执行{normalized}")
            connection.execute(
                f"""
                UPDATE long_term_memory_registry
                SET status=?, {time_column}=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE memory_id=?
                """,
                (status, int(memory_id)),
            )
            connection.execute(
                "INSERT INTO long_term_memory_events(memory_id,event_type,note) VALUES (?,?,?)",
                (int(memory_id), event_type, str(note or "")),
            )
        updated = self.get_long_term_memory(int(memory_id))
        if updated is None:
            raise ValidationError("长期记忆状态更新后读取失败")
        return updated

    def list_long_term_memory_events(self, memory_id: int) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM long_term_memory_events WHERE memory_id=? "
                "ORDER BY created_at, memory_event_id",
                (int(memory_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_operating_prediction(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        prediction_type = str(payload.get("prediction_type") or "").upper()
        if prediction_type not in {"GROWTH", "INVESTMENT", "EFFICIENCY"}:
            raise ValidationError("预测类型不合法")
        horizon = int(payload.get("horizon_months") or 0)
        if horizon not in {1, 3, 6}:
            raise ValidationError("预测周期只能是1、3或6个月")
        values = (
            int(payload["group_id"]), prediction_type, horizon,
            _required(payload.get("source_signature"), "预测来源签名"),
            _json(dict(payload.get("facts") or {})),
            _json(dict(payload.get("calculations") or {})),
            _json(dict(payload.get("predictions") or {})),
            _json(list(payload.get("assumptions") or [])),
            _json(list(payload.get("risks") or [])),
            max(0.0, min(1.0, float(payload.get("confidence") or 0.5))),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO operating_predictions(
                    group_id,prediction_type,horizon_months,source_signature,
                    facts_json,calculations_json,predictions_json,
                    assumptions_json,risks_json,confidence
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(group_id,prediction_type,horizon_months,source_signature)
                DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM operating_predictions WHERE group_id=? AND "
                "prediction_type=? AND horizon_months=? AND source_signature=?",
                values[:4],
            ).fetchone()
        return self._decode_v8_json(
            row, "facts", "calculations", "predictions", "assumptions", "risks"
        )

    def list_operating_predictions(
        self, group_id: int, *, prediction_type: str = "", limit: int = 100
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if prediction_type:
            clauses.append("prediction_type=?")
            values.append(str(prediction_type).upper())
        values.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM operating_predictions WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at DESC, prediction_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [
            self._decode_v8_json(
                row, "facts", "calculations", "predictions", "assumptions", "risks"
            )
            for row in rows
        ]

    def record_five_open_operating_metric(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        metric_date = _iso_date(payload.get("metric_date"), "经营日期")
        numeric_fields = (
            "daily_income_game_coin_wan", "input_cost_game_coin_wan",
            "activity_income_game_coin_wan", "item_income_game_coin_wan",
            "resource_consumption_game_coin_wan", "card_time_cost_game_coin_wan",
            "time_minutes", "efficiency_score",
        )
        if all(payload.get(field) in (None, "") for field in numeric_fields):
            raise ValidationError("至少填写一项经营数据")
        def optional_number(name: str) -> float | None:
            value = payload.get(name)
            if value in (None, ""):
                return None
            number = float(value)
            if not math.isfinite(number) or number < 0:
                raise ValidationError(f"{name}不能小于0")
            return number
        group_id = int(payload["group_id"])
        efficiency = optional_number("efficiency_score")
        if efficiency is not None and efficiency > 100:
            raise ValidationError("效率评分不能大于100")
        time_value = optional_number("time_minutes")
        status = str(payload.get("data_status") or "CONFIRMED").upper()
        if status not in {"PENDING", "CONFIRMED", "VOID"}:
            raise ValidationError("经营数据状态不合法")
        supersedes = payload.get("supersedes_metric_id")
        supersedes_id = int(supersedes) if supersedes not in (None, "") else None
        dedupe_key = str(payload.get("dedupe_key") or "").strip()[:128]
        source = str(payload.get("source") or "USER_CONFIRMED")[:120]
        with connect_analysis_database(self.database_path) as connection:
            if dedupe_key and status != "VOID":
                duplicate = connection.execute(
                    "SELECT * FROM five_open_operating_metrics "
                    "WHERE group_id=? AND dedupe_key=? AND data_status<>'VOID' "
                    "ORDER BY operating_metric_id DESC LIMIT 1",
                    (group_id, dedupe_key),
                ).fetchone()
                if duplicate is not None:
                    item = self._decode_v8_json(
                        duplicate, "resource_consumption", "source_evidence"
                    )
                    item["duplicate"] = True
                    return item
            revision = int(
                connection.execute(
                    "SELECT COALESCE(MAX(revision_no),0)+1 FROM five_open_operating_metrics "
                    "WHERE group_id=? AND metric_date=?",
                    (group_id, metric_date),
                ).fetchone()[0]
            )
            cursor = connection.execute(
                """
                INSERT INTO five_open_operating_metrics(
                    group_id,metric_date,revision_no,daily_income_game_coin_wan,
                    input_cost_game_coin_wan,activity_income_game_coin_wan,
                    item_income_game_coin_wan,resource_consumption_game_coin_wan,
                    card_time_cost_game_coin_wan,resource_consumption_json,
                    source_evidence_json,time_minutes,efficiency_score,source,
                    data_source_detail,activity_name,data_status,dedupe_key,
                    supersedes_metric_id,void_reason,voided_at,note
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    group_id, metric_date, revision,
                    optional_number("daily_income_game_coin_wan"),
                    optional_number("input_cost_game_coin_wan"),
                    optional_number("activity_income_game_coin_wan"),
                    optional_number("item_income_game_coin_wan"),
                    optional_number("resource_consumption_game_coin_wan"),
                    optional_number("card_time_cost_game_coin_wan"),
                    _json(dict(payload.get("resource_consumption") or {})),
                    _json(list(payload.get("source_evidence") or [])),
                    int(time_value) if time_value is not None else None,
                    efficiency,
                    source,
                    str(payload.get("data_source_detail") or "")[:1000],
                    str(payload.get("activity_name") or "")[:240],
                    status,
                    dedupe_key,
                    supersedes_id,
                    str(payload.get("void_reason") or "")[:1000],
                    str(payload.get("voided_at") or "") or None,
                    str(payload.get("note") or "")[:2000],
                ),
            )
            row = connection.execute(
                "SELECT * FROM five_open_operating_metrics WHERE operating_metric_id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
            event_type = str(payload.get("event_type") or (
                "VOIDED" if status == "VOID" else "REVISED" if supersedes_id else
                "IMPORTED" if source.startswith("IMPORT_") else "CREATED"
            )).upper()
            if event_type not in {"CREATED", "IMPORTED", "REVISED", "VOIDED"}:
                event_type = "CREATED"
            before: dict[str, Any] = {}
            if supersedes_id:
                previous = connection.execute(
                    "SELECT * FROM five_open_operating_metrics WHERE operating_metric_id=?",
                    (supersedes_id,),
                ).fetchone()
                if previous is not None:
                    before = self._decode_v8_json(
                        previous, "resource_consumption", "source_evidence"
                    )
            after = self._decode_v8_json(row, "resource_consumption", "source_evidence")
            connection.execute(
                "INSERT INTO operating_metric_events(operating_metric_id,group_id,event_type,"
                "before_json,after_json,source) VALUES(?,?,?,?,?,?)",
                (
                    int(cursor.lastrowid), group_id, event_type,
                    _json(before), _json(after), source,
                ),
            )
        after["duplicate"] = False
        return after

    def list_five_open_operating_metrics(
        self, group_id: int, *, start_date: str = "", end_date: str = "", limit: int = 366
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if start_date:
            clauses.append("metric_date>=?")
            values.append(_iso_date(start_date, "开始日期"))
        if end_date:
            clauses.append("metric_date<=?")
            values.append(_iso_date(end_date, "结束日期"))
        values.append(max(1, min(int(limit) * 5, 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM five_open_operating_metrics WHERE " + " AND ".join(clauses)
                + " ORDER BY metric_date DESC, revision_no DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        latest: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows:
            item = self._decode_v8_json(row, "resource_consumption", "source_evidence")
            key = str(item["metric_date"])
            if key not in seen:
                seen.add(key)
                # V9.1 formal operating summaries use only the newest
                # confirmed revision for a date.  PENDING and VOID rows are
                # retained for audit but never become profit input.
                if str(item.get("data_status") or "CONFIRMED") == "CONFIRMED":
                    latest.append(item)
            if len(latest) >= max(1, int(limit)):
                break
        return latest

    def list_managed_operating_metrics(
        self, group_id: int, *, include_void: bool = False, limit: int = 1000
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if not include_void:
            clauses.append("data_status<>'VOID'")
        values.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM five_open_operating_metrics WHERE " + " AND ".join(clauses)
                + " ORDER BY metric_date DESC,revision_no DESC,operating_metric_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [
            self._decode_v8_json(row, "resource_consumption", "source_evidence")
            for row in rows
        ]

    def list_operating_metric_events(
        self, operating_metric_id: int, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM operating_metric_events WHERE operating_metric_id=? "
                "ORDER BY created_at,operating_metric_event_id LIMIT ?",
                (int(operating_metric_id), max(1, min(int(limit), 5000))),
            ).fetchall()
        return [self._decode_v9_json(row, "before", "after") for row in rows]

    def save_advisor_review(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        period_type = str(payload.get("period_type") or "").upper()
        if period_type not in {"DAY", "WEEK", "MONTH"}:
            raise ValidationError("复盘周期不合法")
        values = (
            int(payload["group_id"]), period_type,
            _iso_date(payload.get("period_start"), "复盘开始日期"),
            _iso_date(payload.get("period_end"), "复盘结束日期"),
            _required(payload.get("source_signature"), "复盘来源签名"),
            _json(list(payload.get("past_advice") or [])),
            _json(list(payload.get("actual_execution") or [])),
            _json(dict(payload.get("result") or {})),
            str(payload.get("evaluation") or "待确认")[:120],
            _json(list(payload.get("next_adjustment") or [])),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO advisor_review_records(
                    group_id,period_type,period_start,period_end,source_signature,
                    past_advice_json,actual_execution_json,result_json,evaluation,
                    next_adjustment_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(group_id,period_type,period_start,period_end,source_signature)
                DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM advisor_review_records WHERE group_id=? AND period_type=? "
                "AND period_start=? AND period_end=? AND source_signature=?",
                values[:5],
            ).fetchone()
        return self._decode_v8_json(
            row, "past_advice", "actual_execution", "result", "next_adjustment"
        )

    def list_advisor_reviews(
        self, group_id: int, *, period_type: str = "", limit: int = 100
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if period_type:
            clauses.append("period_type=?")
            values.append(str(period_type).upper())
        values.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM advisor_review_records WHERE " + " AND ".join(clauses)
                + " ORDER BY period_end DESC, advisor_review_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [
            self._decode_v8_json(
                row, "past_advice", "actual_execution", "result", "next_adjustment"
            )
            for row in rows
        ]

    def save_advisor_collaboration_run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        values = (
            int(payload["group_id"]), _required(payload.get("question"), "顾问问题")[:2000],
            str(payload.get("route_type") or "TEAM_ANALYSIS")[:120],
            _required(payload.get("source_signature"), "顾问来源签名"),
            _json(dict(payload.get("specialist_outputs") or {})),
            _json(dict(payload.get("cross_check") or {})),
            _json(dict(payload.get("chief_summary") or {})),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO advisor_collaboration_runs(
                    group_id,question,route_type,source_signature,
                    specialist_outputs_json,cross_check_json,chief_summary_json
                ) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(group_id,question,route_type,source_signature) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM advisor_collaboration_runs WHERE group_id=? AND question=? "
                "AND route_type=? AND source_signature=?",
                values[:4],
            ).fetchone()
        return self._decode_v8_json(
            row, "specialist_outputs", "cross_check", "chief_summary"
        )

    def list_advisor_collaboration_runs(
        self, group_id: int, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM advisor_collaboration_runs WHERE group_id=? "
                "ORDER BY created_at DESC, collaboration_run_id DESC LIMIT ?",
                (int(group_id), max(1, min(int(limit), 1000))),
            ).fetchall()
        return [
            self._decode_v8_json(row, "specialist_outputs", "cross_check", "chief_summary")
            for row in rows
        ]

    def create_advisor_decision_outcome(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO advisor_decision_outcomes(
                    group_id,recommendation_source,recommendation_ref_id,
                    recommendation,evidence_json
                ) VALUES (?,?,?,?,?)
                """,
                (
                    int(payload["group_id"]),
                    _required(payload.get("recommendation_source"), "建议来源")[:120],
                    str(payload.get("recommendation_ref_id") or "")[:200],
                    _required(payload.get("recommendation"), "建议内容")[:4000],
                    _json(list(payload.get("evidence") or [])),
                ),
            )
            row = connection.execute(
                "SELECT * FROM advisor_decision_outcomes WHERE decision_outcome_id=?",
                (int(cursor.lastrowid),),
            ).fetchone()
        return self._decode_v8_json(row, "evidence")

    def confirm_advisor_decision_outcome(
        self,
        decision_outcome_id: int,
        *,
        user_choice: str,
        final_result: str,
        quality_rating: str,
    ) -> dict[str, Any]:
        rating = str(quality_rating or "").upper()
        if rating not in {"CORRECT", "GENERAL", "ERROR"}:
            raise ValidationError("决策质量只能是正确、一般或错误")
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM advisor_decision_outcomes WHERE decision_outcome_id=?",
                (int(decision_outcome_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("决策质量记录不存在")
            if int(current["confirmed"]):
                raise ValidationError("决策质量结果已经确认")
            connection.execute(
                """
                UPDATE advisor_decision_outcomes
                SET user_choice=?,final_result=?,quality_rating=?,confirmed=1,
                    confirmed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE decision_outcome_id=?
                """,
                (
                    _required(user_choice, "用户选择")[:1000],
                    _required(final_result, "最终结果")[:4000],
                    rating,
                    int(decision_outcome_id),
                ),
            )
            row = connection.execute(
                "SELECT * FROM advisor_decision_outcomes WHERE decision_outcome_id=?",
                (int(decision_outcome_id),),
            ).fetchone()
        return self._decode_v8_json(row, "evidence")

    def list_advisor_decision_outcomes(
        self, group_id: int, *, confirmed_only: bool = False, limit: int = 500
    ) -> list[dict[str, Any]]:
        clause = " AND confirmed=1" if confirmed_only else ""
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM advisor_decision_outcomes WHERE group_id=?" + clause
                + " ORDER BY updated_at DESC, decision_outcome_id DESC LIMIT ?",
                (int(group_id), max(1, min(int(limit), 5000))),
            ).fetchall()
        return [self._decode_v8_json(row, "evidence") for row in rows]

    def save_operations_risk_alerts(
        self, group_id: int, alerts: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        saved: list[dict[str, Any]] = []
        with connect_analysis_database(self.database_path) as connection:
            for alert in alerts:
                risk_type = str(alert.get("risk_type") or "").upper()
                severity = str(alert.get("severity") or "B").upper()
                if risk_type not in {"UPGRADE", "CASH", "WASTE", "STAGNATION"}:
                    raise ValidationError("经营风险类型不合法")
                if severity not in {"S", "A", "B"}:
                    raise ValidationError("经营风险等级不合法")
                values = (
                    int(group_id), risk_type, severity,
                    _required(alert.get("title"), "风险标题")[:240],
                    _required(alert.get("reason"), "风险原因")[:2000],
                    _required(alert.get("advice"), "风险建议")[:2000],
                    _required(alert.get("source_signature"), "风险来源签名"),
                )
                connection.execute(
                    """
                    INSERT INTO operations_risk_alerts(
                        group_id,risk_type,severity,title,reason,advice,source_signature
                    ) VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(group_id,risk_type,source_signature) DO NOTHING
                    """,
                    values,
                )
                row = connection.execute(
                    "SELECT * FROM operations_risk_alerts WHERE group_id=? "
                    "AND risk_type=? AND source_signature=?",
                    (values[0], values[1], values[6]),
                ).fetchone()
                saved.append(dict(row))
        return saved

    def transition_operations_risk_alert(
        self, risk_alert_id: int, status: str
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in {"ACKNOWLEDGED", "RESOLVED", "ABANDONED"}:
            raise ValidationError("经营风险状态不合法")
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM operations_risk_alerts WHERE risk_alert_id=?",
                (int(risk_alert_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("经营风险记录不存在")
            connection.execute(
                "UPDATE operations_risk_alerts SET status=?, updated_at="
                "strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE risk_alert_id=?",
                (normalized, int(risk_alert_id)),
            )
            row = connection.execute(
                "SELECT * FROM operations_risk_alerts WHERE risk_alert_id=?",
                (int(risk_alert_id),),
            ).fetchone()
        return dict(row)

    def list_operations_risk_alerts(
        self, group_id: int, *, statuses: Sequence[str] = (), limit: int = 500
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized = [str(value).upper() for value in statuses if str(value)]
        if normalized:
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            return [
                dict(row) for row in connection.execute(
                    "SELECT * FROM operations_risk_alerts WHERE " + " AND ".join(clauses)
                    + " ORDER BY CASE severity WHEN 'S' THEN 0 WHEN 'A' THEN 1 ELSE 2 END, "
                    "updated_at DESC, risk_alert_id DESC LIMIT ?",
                    tuple(values),
                ).fetchall()
            ]

    # ------------------------------------------------------------------
    # V9.0 operating decision hub records.  These are analysis/audit
    # records only and never update account facts, assets or investments.

    @staticmethod
    def _decode_v9_json(row: Mapping[str, Any], *fields: str) -> dict[str, Any]:
        item = dict(row)
        list_fields = {
            "stages", "route_options", "limitations", "risks", "evidence",
            "recommendations", "input_fields", "output_fields", "related_models",
            "related_questions", "related_tests",
        }
        for field in fields:
            raw = item.pop(f"{field}_json", "[]" if field in list_fields else "{}")
            try:
                item[field] = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                item[field] = [] if field in list_fields else {}
        return item

    def save_strategic_goal_plan(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        group_id = int(payload.get("group_id") or 0)
        if group_id <= 0:
            raise ValidationError("战略目标必须关联五开组合")
        memory_id = payload.get("memory_id")
        if memory_id not in (None, ""):
            memory_id = int(memory_id)
        values = (
            group_id, memory_id,
            _required(payload.get("goal_title"), "战略目标标题")[:240],
            _required(payload.get("goal_content"), "战略目标内容")[:4000],
            _required(payload.get("source_signature"), "战略目标来源签名"),
            _json(list(payload.get("stages") or [])),
            str(payload.get("recommended_route") or "")[:240],
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO strategic_goal_plans(
                    group_id,memory_id,goal_title,goal_content,source_signature,
                    stages_json,recommended_route,status
                ) VALUES (?,?,?,?,?,?,?,'DRAFT')
                ON CONFLICT(group_id,memory_id,source_signature) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM strategic_goal_plans WHERE group_id=? "
                "AND memory_id IS ? AND source_signature=?",
                (group_id, memory_id, values[4]),
            ).fetchone()
        return self._decode_v9_json(row, "stages")

    def transition_strategic_goal_plan(
        self, strategic_plan_id: int, status: str
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in {"ACTIVE", "REVIEWED", "ABANDONED"}:
            raise ValidationError("战略计划状态不合法")
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM strategic_goal_plans WHERE strategic_plan_id=?",
                (int(strategic_plan_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("战略计划不存在")
            connection.execute(
                "UPDATE strategic_goal_plans SET status=?,updated_at="
                "strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE strategic_plan_id=?",
                (normalized, int(strategic_plan_id)),
            )
            row = connection.execute(
                "SELECT * FROM strategic_goal_plans WHERE strategic_plan_id=?",
                (int(strategic_plan_id),),
            ).fetchone()
        return self._decode_v9_json(row, "stages")

    def list_strategic_goal_plans(
        self, group_id: int, *, statuses: Sequence[str] = (), limit: int = 100
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized = [str(value).upper() for value in statuses if str(value)]
        if normalized:
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM strategic_goal_plans WHERE " + " AND ".join(clauses)
                + " ORDER BY updated_at DESC,strategic_plan_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [self._decode_v9_json(row, "stages") for row in rows]

    def save_strategy_comparison_run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        values = (
            int(payload["group_id"]), _required(payload.get("question"), "战略问题")[:2000],
            _required(payload.get("source_signature"), "战略比较来源签名"),
            _json(dict(payload.get("facts") or {})),
            _json(list(payload.get("route_options") or [])),
            _json(dict(payload.get("recommendation") or {})),
            _json(list(payload.get("limitations") or [])),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO strategy_comparison_runs(
                    group_id,question,source_signature,facts_json,route_options_json,
                    recommendation_json,limitations_json
                ) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(group_id,question,source_signature) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM strategy_comparison_runs WHERE group_id=? "
                "AND question=? AND source_signature=?", values[:3]
            ).fetchone()
        return self._decode_v9_json(
            row, "facts", "route_options", "recommendation", "limitations"
        )

    def list_strategy_comparison_runs(
        self, group_id: int, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM strategy_comparison_runs WHERE group_id=? "
                "ORDER BY created_at DESC,strategy_comparison_id DESC LIMIT ?",
                (int(group_id), max(1, min(int(limit), 1000))),
            ).fetchall()
        return [
            self._decode_v9_json(
                row, "facts", "route_options", "recommendation", "limitations"
            )
            for row in rows
        ]

    def save_decision_simulation_run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        scenario_type = str(payload.get("scenario_type") or "").upper()
        if scenario_type not in {"EQUIPMENT", "PET", "CULTIVATION", "LEVEL"}:
            raise ValidationError("决策模拟类型不合法")
        values = (
            int(payload["group_id"]), scenario_type,
            str(payload.get("question") or "")[:2000],
            _required(payload.get("source_signature"), "模拟来源签名"),
            _json(dict(payload.get("facts") or {})),
            _json(dict(payload.get("calculations") or {})),
            _json(dict(payload.get("predictions") or {})),
            _json(list(payload.get("risks") or [])),
            _json(dict(payload.get("recommendation") or {})),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO decision_simulation_runs(
                    group_id,scenario_type,question,source_signature,facts_json,
                    calculations_json,predictions_json,risks_json,recommendation_json
                ) VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(group_id,scenario_type,question,source_signature) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM decision_simulation_runs WHERE group_id=? "
                "AND scenario_type=? AND question=? AND source_signature=?", values[:4]
            ).fetchone()
        return self._decode_v9_json(
            row, "facts", "calculations", "predictions", "risks", "recommendation"
        )

    def list_decision_simulation_runs(
        self, group_id: int, *, scenario_type: str = "", limit: int = 100
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        if scenario_type:
            clauses.append("scenario_type=?")
            values.append(str(scenario_type).upper())
        values.append(max(1, min(int(limit), 1000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM decision_simulation_runs WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at DESC,decision_simulation_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [
            self._decode_v9_json(
                row, "facts", "calculations", "predictions", "risks", "recommendation"
            )
            for row in rows
        ]

    def append_decision_validation_event(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        event_type = str(payload.get("event_type") or "").upper()
        allowed = {
            "RECOMMENDATION_CREATED", "EXECUTION_RECORDED", "RESULT_CONFIRMED",
            "EVALUATED", "ERROR_CANDIDATE_CREATED",
        }
        if event_type not in allowed:
            raise ValidationError("决策验证事件类型不合法")
        with connect_analysis_database(self.database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO decision_validation_events(
                    decision_outcome_id,group_id,event_type,event_payload_json,source
                ) VALUES (?,?,?,?,?)
                """,
                (
                    int(payload["decision_outcome_id"]), int(payload["group_id"]),
                    event_type, _json(dict(payload.get("event_payload") or {})),
                    str(payload.get("source") or "USER_CONFIRMED")[:120],
                ),
            )
            row = connection.execute(
                "SELECT * FROM decision_validation_events "
                "WHERE decision_validation_event_id=?", (int(cursor.lastrowid),)
            ).fetchone()
        return self._decode_v9_json(row, "event_payload")

    def list_decision_validation_events(
        self, decision_outcome_id: int
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM decision_validation_events WHERE decision_outcome_id=? "
                "ORDER BY created_at,decision_validation_event_id",
                (int(decision_outcome_id),),
            ).fetchall()
        return [self._decode_v9_json(row, "event_payload") for row in rows]

    def save_proactive_issue_findings(
        self, group_id: int, findings: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        saved: list[dict[str, Any]] = []
        allowed = {"STAGNATION", "WASTE", "INVESTMENT_RISK", "DATA_GAP", "OMISSION"}
        with connect_analysis_database(self.database_path) as connection:
            for finding in findings:
                issue_type = str(finding.get("issue_type") or "").upper()
                severity = str(finding.get("severity") or "B").upper()
                if issue_type not in allowed:
                    raise ValidationError("主动问题类型不合法")
                if severity not in {"S", "A", "B"}:
                    raise ValidationError("主动问题等级不合法")
                values = (
                    int(group_id), issue_type, severity,
                    _required(finding.get("title"), "问题标题")[:240],
                    _required(finding.get("cause"), "问题原因")[:2000],
                    _required(finding.get("advice"), "问题建议")[:2000],
                    _json(list(finding.get("evidence") or [])),
                    _required(finding.get("source_signature"), "问题来源签名"),
                )
                connection.execute(
                    """
                    INSERT INTO proactive_issue_findings(
                        group_id,issue_type,severity,title,cause,advice,evidence_json,
                        source_signature
                    ) VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(group_id,issue_type,title,source_signature) DO NOTHING
                    """,
                    values,
                )
                row = connection.execute(
                    "SELECT * FROM proactive_issue_findings WHERE group_id=? "
                    "AND issue_type=? AND title=? AND source_signature=?",
                    (values[0], values[1], values[3], values[7]),
                ).fetchone()
                saved.append(self._decode_v9_json(row, "evidence"))
        return saved

    def transition_proactive_issue(
        self, proactive_issue_id: int, status: str
    ) -> dict[str, Any]:
        normalized = str(status or "").upper()
        if normalized not in {"ACKNOWLEDGED", "RESOLVED", "ABANDONED"}:
            raise ValidationError("主动问题状态不合法")
        with connect_analysis_database(self.database_path) as connection:
            current = connection.execute(
                "SELECT * FROM proactive_issue_findings WHERE proactive_issue_id=?",
                (int(proactive_issue_id),),
            ).fetchone()
            if current is None:
                raise ValidationError("主动问题不存在")
            connection.execute(
                "UPDATE proactive_issue_findings SET status=?,updated_at="
                "strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE proactive_issue_id=?",
                (normalized, int(proactive_issue_id)),
            )
            row = connection.execute(
                "SELECT * FROM proactive_issue_findings WHERE proactive_issue_id=?",
                (int(proactive_issue_id),),
            ).fetchone()
        return self._decode_v9_json(row, "evidence")

    def list_proactive_issue_findings(
        self, group_id: int, *, statuses: Sequence[str] = (), limit: int = 500
    ) -> list[dict[str, Any]]:
        clauses = ["group_id=?"]
        values: list[Any] = [int(group_id)]
        normalized = [str(value).upper() for value in statuses if str(value)]
        if normalized:
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        values.append(max(1, min(int(limit), 5000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM proactive_issue_findings WHERE " + " AND ".join(clauses)
                + " ORDER BY CASE severity WHEN 'S' THEN 0 WHEN 'A' THEN 1 ELSE 2 END,"
                "updated_at DESC,proactive_issue_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        return [self._decode_v9_json(row, "evidence") for row in rows]

    # ------------------------------------------------------------------
    # V9.1 evidence index.  Records are append-only references to existing
    # facts/rules/formulas/prices; they do not replace those source stores.

    def save_evidence_record(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        evidence_types = {
            "ACCOUNT_FACT", "EQUIPMENT", "PET", "ACCESSORY", "OPERATIONS",
            "PRICE", "GAME_RULE", "FORMULA", "USER_EXPERIENCE", "AI_PREDICTION",
        }
        statuses = {
            "OFFICIAL", "AUDITED", "REFERENCE", "CANDIDATE", "CONFLICTED", "EXPIRED",
        }
        conflict_states = {"CLEAR", "CONFLICTED", "RESOLVED"}
        evidence_key = _required(payload.get("evidence_key"), "证据标识")[:240]
        evidence_type = str(payload.get("evidence_type") or "").upper()
        status = str(payload.get("status") or "REFERENCE").upper()
        conflict_status = str(payload.get("conflict_status") or "CLEAR").upper()
        if evidence_type not in evidence_types:
            raise ValidationError("证据类型不合法")
        if status not in statuses:
            raise ValidationError("证据状态不合法")
        if conflict_status not in conflict_states:
            raise ValidationError("证据冲突状态不合法")
        content = _required(payload.get("content"), "证据内容")
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        confidence = float(payload.get("confidence_score") or 0)
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValidationError("证据可信度必须在0到1之间")
        supersedes = payload.get("supersedes_record_id")
        supersedes_id = int(supersedes) if supersedes not in (None, "") else None
        with connect_analysis_database(self.database_path) as connection:
            duplicate = connection.execute(
                "SELECT * FROM evidence_records WHERE evidence_key=? AND content_hash=?",
                (evidence_key, content_hash),
            ).fetchone()
            if duplicate is not None:
                item = self._decode_v9_json(
                    duplicate, "input_fields", "output_fields", "related_models",
                    "related_questions", "related_tests",
                )
                item["duplicate"] = True
                return item
            if supersedes_id is not None:
                previous = connection.execute(
                    "SELECT evidence_key FROM evidence_records WHERE evidence_record_id=?",
                    (supersedes_id,),
                ).fetchone()
                if previous is None or str(previous["evidence_key"]) != evidence_key:
                    raise ValidationError("被替代证据不存在或不属于同一证据标识")
            version_no = int(
                connection.execute(
                    "SELECT COALESCE(MAX(version_no),0)+1 FROM evidence_records "
                    "WHERE evidence_key=?", (evidence_key,),
                ).fetchone()[0]
            )
            values = (
                evidence_key, version_no, _required(payload.get("name"), "证据名称")[:240],
                evidence_type, status, str(payload.get("source_file") or "")[:500],
                str(payload.get("source_path") or "")[:2000],
                str(payload.get("source_position") or "")[:500],
                str(payload.get("source_date") or "")[:40],
                str(payload.get("game_version") or "")[:120],
                str(payload.get("applicable_level") or "")[:120],
                str(payload.get("applicable_server") or "")[:120], content,
                _json(list(payload.get("input_fields") or [])),
                _json(list(payload.get("output_fields") or [])), conflict_status,
                str(payload.get("last_reviewed_at") or "") or None,
                str(payload.get("expires_at") or "") or None,
                str(payload.get("reviewer") or "")[:240],
                _json(list(payload.get("related_models") or [])),
                _json(list(payload.get("related_questions") or [])),
                _json(list(payload.get("related_tests") or [])), confidence,
                content_hash, supersedes_id,
            )
            cursor = connection.execute(
                """
                INSERT INTO evidence_records(
                    evidence_key,version_no,name,evidence_type,status,source_file,source_path,
                    source_position,source_date,game_version,applicable_level,applicable_server,
                    content,input_fields_json,output_fields_json,conflict_status,last_reviewed_at,
                    expires_at,reviewer,related_models_json,related_questions_json,
                    related_tests_json,confidence_score,content_hash,supersedes_record_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                values,
            )
            record_id = int(cursor.lastrowid)
            event_type = (
                "EXPIRED" if status == "EXPIRED" else
                "CONFLICTED" if status == "CONFLICTED" or conflict_status == "CONFLICTED" else
                "SUPERSEDED" if supersedes_id is not None else
                "REVIEWED" if status in {"OFFICIAL", "AUDITED"} else "CREATED"
            )
            connection.execute(
                "INSERT INTO evidence_record_events(evidence_record_id,event_type,"
                "event_payload_json,source) VALUES(?,?,?,?)",
                (record_id, event_type, _json({"version_no": version_no, "status": status}),
                 str(payload.get("source") or "V9.1_EVIDENCE_INDEX")[:240]),
            )
            row = connection.execute(
                "SELECT * FROM evidence_records WHERE evidence_record_id=?", (record_id,)
            ).fetchone()
        item = self._decode_v9_json(
            row, "input_fields", "output_fields", "related_models",
            "related_questions", "related_tests",
        )
        item["duplicate"] = False
        return item

    def list_evidence_records(
        self, *, evidence_type: str = "", statuses: Sequence[str] = (),
        evidence_key: str = "", latest_only: bool = True, limit: int = 1000,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        values: list[Any] = []
        if evidence_type:
            clauses.append("evidence_type=?")
            values.append(str(evidence_type).upper())
        if statuses:
            normalized = [str(value).upper() for value in statuses]
            clauses.append("status IN (" + ",".join("?" for _ in normalized) + ")")
            values.extend(normalized)
        if evidence_key:
            clauses.append("evidence_key=?")
            values.append(str(evidence_key))
        values.append(max(1, min(int(limit) * (3 if latest_only else 1), 10000)))
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_records WHERE " + " AND ".join(clauses)
                + " ORDER BY evidence_key,version_no DESC,evidence_record_id DESC LIMIT ?",
                tuple(values),
            ).fetchall()
        decoded = [
            self._decode_v9_json(
                row, "input_fields", "output_fields", "related_models",
                "related_questions", "related_tests",
            ) for row in rows
        ]
        if not latest_only:
            return decoded[: max(1, int(limit))]
        latest: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in decoded:
            key = str(item["evidence_key"])
            if key not in seen:
                seen.add(key)
                latest.append(item)
            if len(latest) >= max(1, int(limit)):
                break
        return latest

    def list_evidence_record_events(
        self, evidence_record_id: int, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_record_events WHERE evidence_record_id=? "
                "ORDER BY created_at,evidence_event_id LIMIT ?",
                (int(evidence_record_id), max(1, min(int(limit), 5000))),
            ).fetchall()
        return [self._decode_v9_json(row, "event_payload") for row in rows]

    def save_project_health_snapshot(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        score = _score_0_100(payload.get("health_score"), "项目健康分")
        values = (
            _required(payload.get("environment"), "运行环境")[:80],
            _required(payload.get("source_signature"), "项目健康来源签名"),
            score, _required(payload.get("health_grade"), "项目健康等级")[:80],
            _json(dict(payload.get("checks") or {})),
            _json(list(payload.get("recommendations") or [])),
        )
        with connect_analysis_database(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO project_health_snapshots(
                    environment,source_signature,health_score,health_grade,
                    checks_json,recommendations_json
                ) VALUES (?,?,?,?,?,?)
                ON CONFLICT(environment,source_signature) DO NOTHING
                """,
                values,
            )
            row = connection.execute(
                "SELECT * FROM project_health_snapshots WHERE environment=? "
                "AND source_signature=?", values[:2]
            ).fetchone()
        return self._decode_v9_json(row, "checks", "recommendations")

    def list_project_health_snapshots(
        self, *, environment: str = "", limit: int = 100
    ) -> list[dict[str, Any]]:
        clause = " WHERE environment=?" if environment else ""
        values: tuple[Any, ...] = (
            (environment, max(1, min(int(limit), 1000)))
            if environment else (max(1, min(int(limit), 1000)),)
        )
        with connect_analysis_database(self.database_path) as connection:
            rows = connection.execute(
                "SELECT * FROM project_health_snapshots" + clause
                + " ORDER BY created_at DESC,project_health_snapshot_id DESC LIMIT ?",
                values,
            ).fetchall()
        return [self._decode_v9_json(row, "checks", "recommendations") for row in rows]

    def database_counts(self) -> dict[str, int]:
        tables = (
            "currency_exchange_rates", "price_records", "price_reference_snapshots", "activity_rules",
            "market_observations", "market_purchase_analyses",
            "activity_recommendation_runs", "model_profiles", "model_profile_versions",
            "analysis_runs", "analysis_plans", "analysis_steps", "analysis_evidence",
            "growth_tasks", "growth_task_events", "growth_task_reviews", "user_decisions",
            "improvement_schemes", "improvement_procurement_items",
            "improvement_scheme_events",
            "query_route_logs", "investment_analysis_runs", "investment_analysis_options",
            "cash_flow_snapshots", "purchase_decision_records",
            "ai_upgrade_analyses",
            "daily_boss_briefings", "growth_period_reports",
            "ai_answer_feedback", "personal_experience_entries",
            "model_failover_events", "ai_error_cases",
            "long_term_memory_registry", "long_term_memory_events",
            "operating_predictions", "five_open_operating_metrics",
            "operating_metric_events", "evidence_records", "evidence_record_events",
            "advisor_review_records", "advisor_collaboration_runs",
            "advisor_decision_outcomes", "operations_risk_alerts",
            "strategic_goal_plans", "strategy_comparison_runs",
            "decision_simulation_runs", "decision_validation_events",
            "proactive_issue_findings", "project_health_snapshots",
        )
        with connect_analysis_database(self.database_path) as connection:
            return {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in tables
            }
