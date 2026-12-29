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


V8_TABLES = {
    "long_term_memory_registry",
    "long_term_memory_events",
    "operating_predictions",
    "five_open_operating_metrics",
    "advisor_review_records",
    "advisor_collaboration_runs",
    "advisor_decision_outcomes",
    "operations_risk_alerts",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def table_names(path: Path) -> list[str]:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        return [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]


def table_digest(path: Path, table: str) -> dict[str, object]:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        columns = [str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')]
        raw_rows = [
            [row[column] for column in columns]
            for row in connection.execute(f'SELECT * FROM "{table}"')
        ]
        # Some analysis tables are WITHOUT ROWID.  Sort their canonical JSON
        # representation instead of relying on an implementation-specific key.
        rows = sorted(
            raw_rows,
            key=lambda row: json.dumps(
                row,
                ensure_ascii=False,
                default=str,
                separators=(",", ":"),
            ),
        )
    payload = json.dumps(
        {"columns": columns, "rows": rows},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "count": len(rows),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def schema_version(path: Path) -> int:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        row = connection.execute(
            "SELECT value FROM analysis_meta WHERE key='schema_version'"
        ).fetchone()
        return int(row[0]) if row else 0


def database_content_digest(path: Path) -> str:
    payload = {
        table: table_digest(path, table)
        for table in table_names(path)
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def integrity(path: Path) -> str:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def core_counts(accounts_path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(f"file:{accounts_path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="将正式分析库安全迁移到V8 schema 27")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "v8" / "formal_migration.json")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    backup_dir = args.backup_dir.resolve()
    missing = [name for name in DATABASE_FILENAMES.values() if not (backup_dir / name).is_file()]
    if missing:
        raise FileNotFoundError("迁移前正式备份不完整：" + "、".join(missing))

    analysis_name = DATABASE_FILENAMES["analysis"]
    accounts_name = DATABASE_FILENAMES["accounts"]
    analysis_path = data_dir / analysis_name
    backup_analysis = backup_dir / analysis_name
    accounts_path = data_dir / accounts_name

    before_version = schema_version(analysis_path)
    before_tables = table_names(analysis_path)
    before_rows = {
        table: table_digest(analysis_path, table)
        for table in before_tables
        if table != "analysis_meta"
    }
    before_files = {name: sha256(data_dir / name) for name in DATABASE_FILENAMES.values()}
    live_logical_hashes = {
        name: database_content_digest(data_dir / name)
        for name in DATABASE_FILENAMES.values()
    }
    backup_logical_hashes = {
        name: database_content_digest(backup_dir / name)
        for name in DATABASE_FILENAMES.values()
    }
    if live_logical_hashes != backup_logical_hashes:
        raise RuntimeError("正式目录与刚生成的迁移前备份不一致，停止迁移")
    before_core = core_counts(accounts_path)

    AnalysisRepository(analysis_path)

    after_version = schema_version(analysis_path)
    after_tables = set(table_names(analysis_path))
    after_rows = {table: table_digest(analysis_path, table) for table in before_rows}
    after_files = {name: sha256(data_dir / name) for name in DATABASE_FILENAMES.values()}
    after_core = core_counts(accounts_path)
    database_integrity = {
        key: integrity(data_dir / name) for key, name in DATABASE_FILENAMES.items()
    }
    unchanged_non_analysis = all(
        before_files[name] == after_files[name]
        for name in DATABASE_FILENAMES.values()
        if name != analysis_name
    )
    result = {
        "task": "V8.0正式分析库迁移",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "backup_dir": str(backup_dir),
        "backup_analysis_sha256": sha256(backup_analysis),
        "backup_matches_formal_logical_content": live_logical_hashes == backup_logical_hashes,
        "schema_before": before_version,
        "schema_after": after_version,
        "v8_tables": sorted(V8_TABLES),
        "v8_tables_present": V8_TABLES.issubset(after_tables),
        "preexisting_analysis_rows_unchanged": before_rows == after_rows,
        "non_analysis_database_files_unchanged": unchanged_non_analysis,
        "core_counts_before": before_core,
        "core_counts_after": after_core,
        "all_database_integrity": database_integrity,
    }
    result["pass"] = bool(
        24 <= before_version <= 27
        and after_version == 27
        and result["v8_tables_present"]
        and result["preexisting_analysis_rows_unchanged"]
        and unchanged_non_analysis
        and before_core == after_core
        and all(value == "ok" for value in database_integrity.values())
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
