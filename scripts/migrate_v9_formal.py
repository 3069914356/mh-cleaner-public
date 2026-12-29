from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES


V9_TABLES = {
    "strategic_goal_plans",
    "strategy_comparison_runs",
    "decision_simulation_runs",
    "decision_validation_events",
    "proactive_issue_findings",
    "project_health_snapshots",
}
V9_METRIC_COLUMNS = {
    "resource_consumption_game_coin_wan",
    "resource_consumption_json",
    "source_evidence_json",
}


def _ro(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tables(path: Path) -> list[str]:
    with closing(_ro(path)) as connection:
        return [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]


def _columns(path: Path, table: str) -> list[str]:
    with closing(_ro(path)) as connection:
        return [str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')]


def _table_digest(path: Path, table: str, columns: list[str] | None = None) -> dict[str, object]:
    with closing(_ro(path)) as connection:
        selected = columns or [
            str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')
        ]
        quoted = ",".join(f'"{column}"' for column in selected)
        rows = [list(row) for row in connection.execute(f'SELECT {quoted} FROM "{table}"')]
    rows.sort(key=lambda row: json.dumps(row, ensure_ascii=False, default=str, separators=(",", ":")))
    payload = json.dumps(
        {"columns": selected, "rows": rows},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    ).encode("utf-8")
    return {"count": len(rows), "sha256": hashlib.sha256(payload).hexdigest()}


def _logical_database_digest(path: Path) -> str:
    payload = {table: _table_digest(path, table) for table in _tables(path)}
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _schema(path: Path) -> int:
    with closing(_ro(path)) as connection:
        row = connection.execute(
            "SELECT value FROM analysis_meta WHERE key='schema_version'"
        ).fetchone()
        return int(row[0]) if row else 0


def _integrity(path: Path) -> str:
    with closing(_ro(path)) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _core_counts(accounts_path: Path) -> dict[str, int]:
    with closing(_ro(accounts_path)) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="将正式分析库安全迁移到V9 schema 28")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "v9" / "formal_migration.json")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    backup_dir = args.backup_dir.resolve()
    missing = [name for name in DATABASE_FILENAMES.values() if not (backup_dir / name).is_file()]
    if missing:
        raise FileNotFoundError("迁移前正式备份不完整：" + "、".join(missing))

    analysis_name = DATABASE_FILENAMES["analysis"]
    accounts_name = DATABASE_FILENAMES["accounts"]
    analysis_path = data_dir / analysis_name
    accounts_path = data_dir / accounts_name
    before_schema = _schema(analysis_path)
    before_tables = _tables(analysis_path)
    old_columns = {table: _columns(analysis_path, table) for table in before_tables}
    before_rows = {
        table: _table_digest(analysis_path, table, old_columns[table])
        for table in before_tables
        if table != "analysis_meta"
    }
    before_file_hashes = {name: _sha256(data_dir / name) for name in DATABASE_FILENAMES.values()}
    live_logical = {
        name: _logical_database_digest(data_dir / name) for name in DATABASE_FILENAMES.values()
    }
    backup_logical = {
        name: _logical_database_digest(backup_dir / name) for name in DATABASE_FILENAMES.values()
    }
    if live_logical != backup_logical:
        raise RuntimeError("正式目录与刚生成的迁移前备份不一致，停止迁移")
    before_core = _core_counts(accounts_path)

    AnalysisRepository(analysis_path)

    after_schema = _schema(analysis_path)
    after_tables = set(_tables(analysis_path))
    after_rows = {
        table: _table_digest(analysis_path, table, old_columns[table])
        for table in before_rows
    }
    metric_columns = set(_columns(analysis_path, "five_open_operating_metrics"))
    after_file_hashes = {name: _sha256(data_dir / name) for name in DATABASE_FILENAMES.values()}
    after_core = _core_counts(accounts_path)
    integrity = {
        key: _integrity(data_dir / name) for key, name in DATABASE_FILENAMES.items()
    }
    non_analysis_unchanged = all(
        before_file_hashes[name] == after_file_hashes[name]
        for name in DATABASE_FILENAMES.values()
        if name != analysis_name
    )
    result = {
        "task": "V9.0正式分析库迁移",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "backup_dir": str(backup_dir),
        "backup_matches_formal_logical_content": live_logical == backup_logical,
        "schema_before": before_schema,
        "schema_after": after_schema,
        "v9_tables": sorted(V9_TABLES),
        "v9_tables_present": V9_TABLES.issubset(after_tables),
        "v9_metric_columns": sorted(V9_METRIC_COLUMNS),
        "v9_metric_columns_present": V9_METRIC_COLUMNS.issubset(metric_columns),
        "preexisting_analysis_rows_unchanged": before_rows == after_rows,
        "non_analysis_database_files_unchanged": non_analysis_unchanged,
        "core_counts_before": before_core,
        "core_counts_after": after_core,
        "all_database_integrity": integrity,
    }
    result["pass"] = bool(
        before_schema == 27
        and after_schema == 28
        and result["v9_tables_present"]
        and result["v9_metric_columns_present"]
        and result["preexisting_analysis_rows_unchanged"]
        and non_analysis_unchanged
        and before_core == after_core
        and all(value == "ok" for value in integrity.values())
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
