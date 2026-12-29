from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
import sys

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def canonical_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"blob_sha256": hashlib.sha256(value).hexdigest(), "size": len(value)}
    return value


def table_digest(connection: sqlite3.Connection, table: str) -> dict[str, Any]:
    rows = connection.execute(f'SELECT * FROM "{table}"').fetchall()
    material = [
        {key: canonical_value(row[key]) for key in row.keys()}
        for row in rows
    ]
    payload = json.dumps(material, ensure_ascii=False, sort_keys=True, default=str)
    return {
        "count": len(rows),
        "content_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    }


def database_state(path: Path) -> dict[str, Any]:
    with readonly(path) as connection:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        table_names = [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        tables = {name: table_digest(connection, name) for name in table_names}
    return {
        "path": str(path),
        "sha256": sha256(path),
        "integrity": integrity,
        "tables": tables,
    }


def backup_database(source_path: Path, destination_path: Path) -> None:
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    source = readonly(source_path)
    try:
        destination = sqlite3.connect(destination_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()


def main() -> int:
    production = ROOT / "data" / "production"
    databases = {key: production / name for key, name in DATABASE_FILENAMES.items()}
    missing = [str(path) for path in databases.values() if not path.exists()]
    if missing:
        raise RuntimeError("正式数据库不完整：" + "、".join(missing))

    before = {key: database_state(path) for key, path in databases.items()}
    if any(row["integrity"] != "ok" for row in before.values()):
        raise RuntimeError("正式库完整性检查未全部通过")

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = (
        ROOT / "data" / "backups" / "production"
        / f"user-behavior-profile-v1-{timestamp}"
    )
    for key, source in databases.items():
        backup_database(source, backup_dir / source.name)
    backup_state = {
        key: database_state(backup_dir / path.name)
        for key, path in databases.items()
    }
    if any(row["integrity"] != "ok" for row in backup_state.values()):
        raise RuntimeError("备份可读性检查失败")

    # Controlled schema-only migration.  No behavior observation/profile rows
    # are inserted into the formal database by acceptance.
    AnalysisRepository(databases["analysis"])

    after = {key: database_state(path) for key, path in databases.items()}
    if any(row["integrity"] != "ok" for row in after.values()):
        raise RuntimeError("升级后正式库完整性检查失败")

    non_analysis_unchanged = {
        key: before[key]["sha256"] == after[key]["sha256"]
        for key in databases
        if key != "analysis"
    }
    old_analysis_tables_unchanged: dict[str, bool] = {}
    for table, info in before["analysis"]["tables"].items():
        if table == "analysis_meta":
            continue
        old_analysis_tables_unchanged[table] = (
            info == after["analysis"]["tables"].get(table)
        )

    with readonly(databases["analysis"]) as connection:
        schema_version = str(
            connection.execute(
                "SELECT value FROM analysis_meta WHERE key='schema_version'"
            ).fetchone()[0]
        )
        profile_counts = {
            table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in (
                "user_behavior_observations",
                "user_behavior_profiles",
                "user_behavior_profile_events",
            )
        }

    protected_tables = (
        "accounts", "account_snapshots", "asset_registry", "asset_current_states",
        "asset_history_events", "investments",
    )
    account_protection = {
        table: {
            "before": before["accounts"]["tables"].get(table),
            "after": after["accounts"]["tables"].get(table),
            "unchanged": before["accounts"]["tables"].get(table)
            == after["accounts"]["tables"].get(table),
        }
        for table in protected_tables
        if table in before["accounts"]["tables"]
    }

    passed = (
        schema_version == "24"
        and all(non_analysis_unchanged.values())
        and all(old_analysis_tables_unchanged.values())
        and all(value == 0 for value in profile_counts.values())
        and all(row["unchanged"] for row in account_protection.values())
    )
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if passed else "FAIL",
        "migration": "ANALYSIS_SCHEMA_23_TO_24",
        "backup_directory": str(backup_dir),
        "backup_count": len(backup_state),
        "backup_integrity_ok": all(row["integrity"] == "ok" for row in backup_state.values()),
        "schema_version": schema_version,
        "formal_profile_counts": profile_counts,
        "database_count": len(databases),
        "all_integrity_ok": all(row["integrity"] == "ok" for row in after.values()),
        "non_analysis_database_hash_unchanged": non_analysis_unchanged,
        "old_analysis_tables_unchanged": old_analysis_tables_unchanged,
        "account_protection": account_protection,
        "before": before,
        "after": after,
    }
    artifact_dir = ROOT / "artifacts" / "user_behavior_profiles_v1"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    output = artifact_dir / "formal_migration_and_database_audit.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "output": str(output)}, ensure_ascii=False))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
