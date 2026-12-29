from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import PRODUCTION, DataEnvironmentManager
from mh_growth_assistant.repository import ValidationError


PROTECTED_ACCOUNT_TABLES = (
    "five_open_groups",
    "accounts",
    "account_snapshots",
    "account_current_states",
    "asset_registry",
    "asset_current_states",
    "asset_history_events",
    "account_history_events",
    "data_lineage_records",
    "investment_records",
)


def _table_digest(database_path: Path, table: str) -> dict[str, Any]:
    connection = sqlite3.connect(database_path)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            return {"exists": False, "count": 0, "sha256": ""}
        columns = [
            str(row[1])
            for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        ]
        rows = connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
        material = json.dumps(
            {"columns": columns, "rows": rows},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
            separators=(",", ":"),
        ).encode("utf-8")
        return {
            "exists": True,
            "count": len(rows),
            "sha256": hashlib.sha256(material).hexdigest(),
        }
    finally:
        connection.close()


def _integrity(database_path: Path) -> str:
    connection = sqlite3.connect(database_path)
    try:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        connection.close()


def _database_paths(paths: Any) -> dict[str, Path]:
    return {
        "accounts": paths.accounts,
        "knowledge": paths.knowledge,
        "analysis": paths.analysis,
        "batch_import": paths.batch_import,
        "content_analysis": paths.content_analysis,
        "runtime": paths.runtime,
        "rules": paths.rules,
        "level_strategy": paths.level_strategy,
        "formulas": paths.formulas,
    }


def _compact_detail(detail: dict[str, Any]) -> dict[str, Any]:
    activity = dict(detail.get("activity") or {})
    guide = dict(detail.get("guide") or {})
    recommendation = dict(detail.get("account_recommendation") or {})
    return {
        "activity_id": activity.get("activity_id"),
        "activity_code": activity.get("activity_code"),
        "activity_name": activity.get("activity_name"),
        "source_title": activity.get("source_title"),
        "source_url": activity.get("source_url"),
        "source_trust_level": activity.get("source_trust_level"),
        "open_today": bool(detail.get("open_today")),
        "display_status": detail.get("display_status"),
        "guide_match_verified": bool(detail.get("guide_match_verified")),
        "guide_document_id": (detail.get("guide_link") or {}).get("guide_document_id"),
        "guide_title": guide.get("title") or guide.get("document_title"),
        "guide_content_length": len(str(guide.get("content") or "")),
        "guide_sections": {
            key: len(value) if isinstance(value, list) else len(str(value or ""))
            for key, value in (detail.get("guide_sections") or {}).items()
        },
        "v4_guide_called": bool(detail.get("v4_guide_called")),
        "recommendation_status": recommendation.get("status"),
        "fit_score": recommendation.get("fit_score"),
        "included_accounts": recommendation.get("included_accounts"),
        "excluded_accounts": recommendation.get("excluded_accounts"),
        "reason_count": len(recommendation.get("reasons") or []),
        "risk_count": len(recommendation.get("risks") or []),
    }


def _select_group(app: AccountGrowthApp) -> tuple[int, dict[str, Any]]:
    candidates: list[tuple[int, dict[str, Any]]] = []
    for group in app.repository.list_groups():
        group_id = int(group.get("group_id") or group.get("id"))
        account_count = len(app.repository.list_accounts(group_id))
        candidates.append((account_count, dict(group)))
    if not candidates:
        raise RuntimeError("正式账号库中没有可用五开组合")
    _count, selected = max(candidates, key=lambda item: item[0])
    return int(selected.get("group_id") or selected.get("id")), selected


def run(output_path: Path) -> dict[str, Any]:
    paths = DataEnvironmentManager(PROJECT_ROOT / "data").paths_for(PRODUCTION)
    before = {
        table: _table_digest(paths.accounts, table) for table in PROTECTED_ACCOUNT_TABLES
    }
    integrity_before = {
        name: _integrity(path)
        for name, path in _database_paths(paths).items()
        if Path(path).exists()
    }

    app = AccountGrowthApp(
        paths.accounts,
        knowledge_database_path=paths.knowledge,
        knowledge_text_dir=PROJECT_ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=paths.analysis,
        batch_import_database_path=paths.batch_import,
        content_analysis_database_path=paths.content_analysis,
        runtime_database_path=paths.runtime,
        game_rule_database_path=paths.rules,
        watch_root=PROJECT_ROOT.parent / "威海卫",
        data_environment=PRODUCTION,
        environment_manager=None,
    )
    try:
        group_id, group = _select_group(app)
        today = date.today()
        view = app.activity_fact_store.day_view(today)
        facts = {
            row["activity_code"]: row for row in app.activity_fact_store.list_facts()
        }
        details = {}
        for code in ("DAILY_GHOST", "NORMAL_WUJI", "CHALLENGE_TIANGANG_DISHA"):
            details[code] = _compact_detail(
                app.daily_activity_service.get_activity_detail(
                    str(facts[code]["activity_id"]),
                    group_id=group_id,
                    target_date=today,
                )
            )

        nonexistent_error = ""
        try:
            app.daily_activity_service.get_activity_detail(
                "测试活动XXX", group_id=group_id, target_date=today
            )
        except ValidationError as exc:
            nonexistent_error = str(exc)

        simulated_dates = {
            value.isoformat(): {
                "special_count": len(app.activity_fact_store.day_view(value)["special_events"]),
                "routine_codes": [
                    row["activity_code"]
                    for row in app.activity_fact_store.day_view(value)["daily_routines"]
                ],
            }
            for value in (date(2026, 8, 14), date(2026, 8, 15), date(2026, 8, 16))
        }
        result = {
            "acceptance_version": "DAILY-ACTIVITY-V1",
            "executed_on": today.isoformat(),
            "group": {
                "id": group_id,
                "name": group.get("group_name") or group.get("name"),
                "account_count": len(app.repository.list_accounts(group_id)),
            },
            "today": {
                "date": view["date"],
                "weekday": view["weekday"],
                "special_count": len(view["special_events"]),
                "daily_routine_codes": [row["activity_code"] for row in view["daily_routines"]],
                "historical_guide_codes": [
                    row["activity_code"] for row in view["historical_guides"]
                ],
                "cache_hit": view["cache_hit"],
            },
            "details": details,
            "nonexistent_activity_error": nonexistent_error,
            "simulated_dates": simulated_dates,
            "fact_sync_report": app.activity_fact_sync_report,
        }
    finally:
        app.destroy()

    after = {
        table: _table_digest(paths.accounts, table) for table in PROTECTED_ACCOUNT_TABLES
    }
    integrity_after = {
        name: _integrity(path)
        for name, path in _database_paths(paths).items()
        if Path(path).exists()
    }
    result["protected_account_tables_unchanged"] = before == after
    result["protected_account_tables_before"] = before
    result["protected_account_tables_after"] = after
    result["database_integrity_before"] = integrity_before
    result["database_integrity_after"] = integrity_after
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["protected_account_tables_unchanged"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
