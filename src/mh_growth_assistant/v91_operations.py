from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .repository import ValidationError


FIELD_ALIASES = {
    "日期": "metric_date",
    "五开组合ID": "group_id",
    "五开组合": "group_id",
    "活动名称": "activity_name",
    "游戏币收入（万）": "daily_income_game_coin_wan",
    "游戏币收入": "daily_income_game_coin_wan",
    "物品折算收入（万）": "item_income_game_coin_wan",
    "物品折算收入": "item_income_game_coin_wan",
    "游戏币投入（万）": "input_cost_game_coin_wan",
    "游戏币投入": "input_cost_game_coin_wan",
    "点卡或时间成本（万）": "card_time_cost_game_coin_wan",
    "点卡或时间成本": "card_time_cost_game_coin_wan",
    "资源消耗（万）": "resource_consumption_game_coin_wan",
    "资源消耗": "resource_consumption_game_coin_wan",
    "实际用时（分钟）": "time_minutes",
    "实际用时": "time_minutes",
    "效率评分": "efficiency_score",
    "价格来源": "price_source",
    "数据来源": "data_source_detail",
    "是否确认": "confirmed",
    "备注": "note",
}

NUMERIC_FIELDS = (
    "daily_income_game_coin_wan",
    "item_income_game_coin_wan",
    "input_cost_game_coin_wan",
    "card_time_cost_game_coin_wan",
    "resource_consumption_game_coin_wan",
    "time_minutes",
    "efficiency_score",
)


def _is_true(value: Any) -> bool:
    return str(value or "").strip().casefold() in {"1", "true", "yes", "y", "是", "已确认"}


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


class OperatingDataManagementService:
    """V9.1 confirmed operating-data intake and append-only revision service.

    It writes only to the analysis repository.  Account facts, assets and
    investments are intentionally not dependencies of this service.
    """

    def __init__(self, analysis_repository) -> None:
        self.repository = analysis_repository

    @staticmethod
    def normalize(payload: Mapping[str, Any], *, default_group_id: int | None = None) -> dict[str, Any]:
        mapped: dict[str, Any] = {}
        for key, value in payload.items():
            normalized_key = FIELD_ALIASES.get(str(key).strip(), str(key).strip())
            mapped[normalized_key] = value
        if _blank(mapped.get("group_id")) and default_group_id is not None:
            mapped["group_id"] = default_group_id
        try:
            group_id = int(mapped.get("group_id") or 0)
        except (TypeError, ValueError) as exc:
            raise ValidationError("五开组合ID必须是整数") from exc
        if group_id <= 0:
            raise ValidationError("必须选择五开组合")
        metric_date = str(mapped.get("metric_date") or "").strip()
        try:
            date.fromisoformat(metric_date)
        except ValueError as exc:
            raise ValidationError("日期必须是YYYY-MM-DD格式") from exc
        cleaned: dict[str, Any] = {
            "group_id": group_id,
            "metric_date": metric_date,
            "activity_name": str(mapped.get("activity_name") or "").strip(),
            "data_source_detail": str(mapped.get("data_source_detail") or "").strip(),
            "price_source": str(mapped.get("price_source") or "").strip(),
            "note": str(mapped.get("note") or "").strip(),
            "confirmed": _is_true(mapped.get("confirmed")),
        }
        for field in NUMERIC_FIELDS:
            value = mapped.get(field)
            if _blank(value):
                cleaned[field] = None
                continue
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"{field}必须是数字") from exc
            if number < 0:
                raise ValidationError(f"{field}不能小于0")
            cleaned[field] = int(number) if field == "time_minutes" else number
        if all(cleaned[field] is None for field in NUMERIC_FIELDS):
            raise ValidationError("至少填写一项经营数据")
        # Item valuation is evidence-sensitive.  No price source means the
        # estimated item income stays unknown instead of silently becoming 0.
        if cleaned["item_income_game_coin_wan"] is not None and not cleaned["price_source"]:
            cleaned["item_income_game_coin_wan"] = None
            cleaned["item_income_ignored_reason"] = "缺少价格来源，物品折算收入保持为空"
        cleaned["derived"] = OperatingDataManagementService.derive(cleaned)
        cleaned["dedupe_key"] = OperatingDataManagementService.dedupe_key(cleaned)
        return cleaned

    @staticmethod
    def derive(payload: Mapping[str, Any]) -> dict[str, float | None]:
        income = payload.get("daily_income_game_coin_wan")
        item_income = payload.get("item_income_game_coin_wan")
        costs = [
            payload.get("input_cost_game_coin_wan"),
            payload.get("card_time_cost_game_coin_wan"),
            payload.get("resource_consumption_game_coin_wan"),
        ]
        all_profit_fields = [income, item_income, *costs]
        net = None
        if all(value is not None for value in all_profit_fields):
            net = round(float(income) + float(item_income) - sum(float(v) for v in costs), 2)
        minutes = payload.get("time_minutes")
        hourly = round(net * 60 / float(minutes), 2) if net is not None and minutes else None
        return {"net_income_game_coin_wan": net, "hourly_income_game_coin_wan": hourly}

    @staticmethod
    def dedupe_key(payload: Mapping[str, Any]) -> str:
        identity = {
            "group_id": payload.get("group_id"),
            "metric_date": payload.get("metric_date"),
            "activity_name": payload.get("activity_name"),
            **{field: payload.get(field) for field in NUMERIC_FIELDS},
            "price_source": payload.get("price_source"),
            "data_source_detail": payload.get("data_source_detail"),
        }
        raw = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def preview_rows(
        self, rows: Sequence[Mapping[str, Any]], *, default_group_id: int | None = None
    ) -> dict[str, Any]:
        valid: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        seen: set[str] = set()
        duplicate_rows: list[int] = []
        for index, row in enumerate(rows, start=2):
            try:
                item = self.normalize(row, default_group_id=default_group_id)
                if item["dedupe_key"] in seen:
                    duplicate_rows.append(index)
                else:
                    seen.add(item["dedupe_key"])
                    valid.append(item)
            except (ValidationError, ValueError) as exc:
                errors.append({"row": index, "message": str(exc)})
        return {
            "rows": valid,
            "errors": errors,
            "duplicate_rows": duplicate_rows,
            "requires_confirmation": True,
            "saved": False,
        }

    def confirm_rows(self, preview: Mapping[str, Any], *, source: str) -> dict[str, Any]:
        if preview.get("errors"):
            raise ValidationError("存在校验失败的数据，不能确认导入")
        saved: list[dict[str, Any]] = []
        duplicates = 0
        for row in list(preview.get("rows") or []):
            if not row.get("confirmed"):
                continue
            record = self.repository.record_five_open_operating_metric(
                {
                    **row,
                    "source": source,
                    "data_status": "CONFIRMED",
                    "source_evidence": [
                        {"type": "PRICE_SOURCE", "value": row.get("price_source")}
                    ] if row.get("price_source") else [],
                    "note": row.get("note") or row.get("item_income_ignored_reason") or "",
                }
            )
            duplicates += int(bool(record.get("duplicate")))
            saved.append(record)
        return {
            "saved": True,
            "saved_count": len(saved) - duplicates,
            "duplicate_count": duplicates,
            "skipped_unconfirmed_count": len(list(preview.get("rows") or [])) - len(saved),
            "records": saved,
        }

    def record_manual(self, payload: Mapping[str, Any], *, confirmed: bool = False) -> dict[str, Any]:
        preview = self.preview_rows([{**payload, "confirmed": confirmed}])
        if not confirmed:
            return preview
        return self.confirm_rows(preview, source="USER_CONFIRMED")

    @staticmethod
    def read_file(path: Path) -> list[dict[str, Any]]:
        path = Path(path).resolve()
        suffix = path.suffix.casefold()
        if suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            rows = payload.get("rows", []) if isinstance(payload, dict) else payload
            if not isinstance(rows, list):
                raise ValidationError("JSON必须是记录数组或包含rows数组")
            return [dict(row) for row in rows]
        if suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                return [dict(row) for row in csv.DictReader(handle)]
        if suffix == ".xlsx":
            workbook = load_workbook(path, read_only=True, data_only=True)
            try:
                sheet = workbook[workbook.sheetnames[0]]
                iterator = sheet.iter_rows(values_only=True)
                headers = [str(value or "").strip() for value in next(iterator)]
                return [
                    {headers[index]: value for index, value in enumerate(values) if index < len(headers)}
                    for values in iterator if any(not _blank(value) for value in values)
                ]
            finally:
                workbook.close()
        raise ValidationError("只支持CSV、XLSX或JSON")

    @staticmethod
    def read_clipboard_text(text: str) -> list[dict[str, Any]]:
        content = str(text or "").strip()
        if not content:
            return []
        delimiter = "\t" if "\t" in content.splitlines()[0] else ","
        return [dict(row) for row in csv.DictReader(io.StringIO(content), delimiter=delimiter)]

    def preview_file(self, path: Path, *, default_group_id: int | None = None) -> dict[str, Any]:
        return self.preview_rows(self.read_file(path), default_group_id=default_group_id)

    def revise(self, operating_metric_id: int, patch: Mapping[str, Any]) -> dict[str, Any]:
        rows = self.repository.list_managed_operating_metrics(
            int(patch.get("group_id") or 0), include_void=True, limit=5000
        )
        current = next(
            (row for row in rows if int(row["operating_metric_id"]) == int(operating_metric_id)), None
        )
        if current is None:
            raise ValidationError("经营数据记录不存在")
        merged = {**current, **dict(patch), "confirmed": True}
        cleaned = self.normalize(merged)
        return self.repository.record_five_open_operating_metric(
            {
                **cleaned, "source": "USER_REVISION", "data_status": "CONFIRMED",
                "supersedes_metric_id": int(operating_metric_id), "event_type": "REVISED",
            }
        )

    def void(self, operating_metric_id: int, *, group_id: int, reason: str) -> dict[str, Any]:
        reason = str(reason or "").strip()
        if not reason:
            raise ValidationError("作废原因不能为空")
        rows = self.repository.list_managed_operating_metrics(group_id, include_void=True, limit=5000)
        current = next(
            (row for row in rows if int(row["operating_metric_id"]) == int(operating_metric_id)), None
        )
        if current is None:
            raise ValidationError("经营数据记录不存在")
        return self.repository.record_five_open_operating_metric(
            {
                **current, "dedupe_key": "", "data_status": "VOID", "source": "USER_VOID",
                "supersedes_metric_id": int(operating_metric_id), "void_reason": reason,
                "event_type": "VOIDED",
            }
        )

    def export_json(self, group_id: int, path: Path) -> Path:
        rows = self.repository.list_managed_operating_metrics(group_id, include_void=True)
        path = Path(path).resolve()
        path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def export_csv(self, group_id: int, path: Path) -> Path:
        rows = self.repository.list_managed_operating_metrics(group_id, include_void=True)
        path = Path(path).resolve()
        headers = sorted({key for row in rows for key in row}) if rows else ["metric_date", "group_id"]
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        return path

