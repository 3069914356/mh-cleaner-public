from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOOLS_ROOT = PROJECT_ROOT / "tools"
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(TOOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLS_ROOT))

from prepare_workbuddy_formal_import import logical_database_hash
from mh_growth_assistant.data_environment import PRODUCTION, DataEnvironmentManager


ALLOWED_ANALYSIS_TABLES = {
    "schema_info",
    "activity_rules",
    "activity_recommendation_runs",
    "activity_recommendation_results",
    "activity_facts",
    "activity_guide_links",
    "activity_daily_cache",
    "activity_fact_audit",
    "activity_schedule_rules",
    "activity_search_sources",
    "activity_update_runs",
    "activity_reminder_cache",
    "sqlite_sequence",
}

ALLOWED_NON_BUSINESS_CHANGES = {
    "analysis": {"ai_core_context_cache", "ai_long_term_memory", "analysis_meta"},
    "knowledge": {"knowledge_meta", "sqlite_sequence"},
    "runtime": {"runtime_meta", "sync_runs", "sync_events", "sync_file_states", "sqlite_sequence"},
    "rules": {"rule_meta", "sqlite_sequence"},
    "level_strategy": {"level_strategy_meta"},
    "formulas": {"formula_meta"},
    "batch_import": set(),
    "content_analysis": set(),
    "accounts": set(),
}

VOLATILE_METADATA_COLUMNS = {
    ("rules", "character_equipment_rule"): {"updated_at"},
    ("rules", "weapon_type_rules"): {"updated_at"},
    ("runtime", "website_resources"): {"updated_at"},
}


def _connect_readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def _integrity(path: Path) -> str:
    with _connect_readonly(path) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _table_names(path: Path) -> list[str]:
    with _connect_readonly(path) as connection:
        return [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]


def _table_digest(
    path: Path, table: str, *, ignore_columns: set[str] | None = None
) -> dict[str, Any]:
    with _connect_readonly(path) as connection:
        all_columns = [
            str(row[1])
            for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        ]
        ignored = set(ignore_columns or set())
        columns = [column for column in all_columns if column not in ignored]
        rows = connection.execute(f'SELECT * FROM "{table}"').fetchall()
        normalized_rows = sorted(
            [[row[column] for column in columns] for row in rows],
            key=lambda row: json.dumps(row, ensure_ascii=False, default=str, separators=(",", ":")),
        )
        payload = json.dumps(
            {"columns": columns, "rows": normalized_rows},
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        ).encode("utf-8")
        return {"count": len(rows), "sha256": hashlib.sha256(payload).hexdigest()}


def run(backup_root: Path, output: Path) -> dict[str, Any]:
    environment_paths = DataEnvironmentManager(PROJECT_ROOT / "data").paths_for(PRODUCTION)
    production = {
        "accounts": environment_paths.accounts,
        "knowledge": environment_paths.knowledge,
        "analysis": environment_paths.analysis,
        "batch_import": environment_paths.batch_import,
        "content_analysis": environment_paths.content_analysis,
        "runtime": environment_paths.runtime,
        "rules": environment_paths.rules,
        "level_strategy": environment_paths.level_strategy,
        "formulas": environment_paths.formulas,
    }
    backup = {key: backup_root / path.name for key, path in production.items()}
    keys = sorted(key for key in production if backup[key].is_file())
    report: dict[str, Any] = {
        "backup_root": str(backup_root.resolve()),
        "database_count": len(keys),
        "databases": {},
    }
    for key in keys:
        current = production[key]
        previous = backup[key]
        item = {
            "production_path": str(current),
            "backup_path": str(previous),
            "production_integrity": _integrity(current),
            "backup_integrity": _integrity(previous),
        }
        if key != "analysis":
            item["logical_hash_before"] = logical_database_hash(previous)
            item["logical_hash_after"] = logical_database_hash(current)
            item["logical_unchanged"] = (
                item["logical_hash_before"] == item["logical_hash_after"]
            )
            common_tables = sorted(set(_table_names(previous)) & set(_table_names(current)))
            changed = []
            metadata_only = []
            table_checks = {}
            for table in common_tables:
                before = _table_digest(previous, table)
                after = _table_digest(current, table)
                ignored = VOLATILE_METADATA_COLUMNS.get((key, table), set())
                semantic_before = _table_digest(previous, table, ignore_columns=ignored)
                semantic_after = _table_digest(current, table, ignore_columns=ignored)
                table_checks[table] = {
                    "before": before,
                    "after": after,
                    "unchanged": before == after,
                    "ignored_metadata_columns": sorted(ignored),
                    "semantic_unchanged": semantic_before == semantic_after,
                }
                if before != after:
                    changed.append(table)
                    if ignored and semantic_before == semantic_after:
                        metadata_only.append(table)
            allowed = ALLOWED_NON_BUSINESS_CHANGES.get(key, set())
            item["table_checks"] = table_checks
            item["changed_tables"] = changed
            item["metadata_only_changed_tables"] = metadata_only
            item["unexpected_changed_tables"] = [
                table for table in changed if table not in allowed and table not in metadata_only
            ]
            item["business_tables_unchanged"] = not item["unexpected_changed_tables"]
        else:
            common_tables = sorted(set(_table_names(previous)) & set(_table_names(current)))
            allowed_analysis = ALLOWED_ANALYSIS_TABLES | ALLOWED_NON_BUSINESS_CHANGES["analysis"]
            protected = [name for name in common_tables if name not in allowed_analysis]
            changed = []
            table_checks = {}
            for table in protected:
                before = _table_digest(previous, table)
                after = _table_digest(current, table)
                table_checks[table] = {"before": before, "after": after, "unchanged": before == after}
                if before != after:
                    changed.append(table)
            with _connect_readonly(current) as connection:
                activity_counts = {
                    table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                    for table in (
                        "activity_rules",
                        "activity_facts",
                        "activity_guide_links",
                        "activity_daily_cache",
                        "activity_fact_audit",
                    )
                }
            item["protected_table_checks"] = table_checks
            item["protected_tables_unchanged"] = not changed
            item["unexpected_changed_tables"] = changed
            item["activity_counts"] = activity_counts
        report["databases"][key] = item
    report["all_integrity_ok"] = all(
        item["production_integrity"] == "ok" and item["backup_integrity"] == "ok"
        for item in report["databases"].values()
    )
    report["non_analysis_business_tables_unchanged"] = all(
        item.get("business_tables_unchanged", True)
        for key, item in report["databases"].items()
        if key != "analysis"
    )
    report["analysis_protected_tables_unchanged"] = bool(
        report["databases"].get("analysis", {}).get("protected_tables_unchanged")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.backup_root, args.output)
    print(json.dumps({
        "database_count": result["database_count"],
        "all_integrity_ok": result["all_integrity_ok"],
        "non_analysis_business_tables_unchanged": result["non_analysis_business_tables_unchanged"],
        "analysis_protected_tables_unchanged": result["analysis_protected_tables_unchanged"],
        "activity_counts": result["databases"]["analysis"]["activity_counts"],
        "unexpected_changed_tables": result["databases"]["analysis"]["unexpected_changed_tables"],
    }, ensure_ascii=False, indent=2))
    return 0 if all(
        (
            result["all_integrity_ok"],
            result["non_analysis_business_tables_unchanged"],
            result["analysis_protected_tables_unchanged"],
        )
    ) else 2


if __name__ == "__main__":
    raise SystemExit(main())
