from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path


def open_readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def scalar(connection: sqlite3.Connection, sql: str, params: tuple = ()):
    return connection.execute(sql, params).fetchone()[0]


def table_names(connection: sqlite3.Connection) -> list[str]:
    return [
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def audit_database(path: Path) -> dict:
    with open_readonly(path) as connection:
        tables = table_names(connection)
        row_counts: dict[str, int | str] = {}
        for table in tables:
            try:
                row_counts[table] = int(scalar(connection, f'SELECT COUNT(*) FROM "{table}"'))
            except sqlite3.DatabaseError as exc:
                row_counts[table] = f"ERROR: {exc}"
        logical_payload = json.dumps(row_counts, ensure_ascii=False, sort_keys=True).encode("utf-8")
        result = {
            "file": path.name,
            "size": path.stat().st_size,
            "integrity": str(scalar(connection, "PRAGMA integrity_check")),
            "table_count": len(tables),
            "total_rows": sum(value for value in row_counts.values() if isinstance(value, int)),
            "logical_count_hash": hashlib.sha256(logical_payload).hexdigest(),
            "row_counts": row_counts,
        }
        if "accounts" in tables and "account_snapshots" in tables:
            result["business_state"] = {
                "accounts": int(scalar(connection, "SELECT COUNT(*) FROM accounts")),
                "snapshots": int(scalar(connection, "SELECT COUNT(*) FROM account_snapshots")),
                "current_states": int(scalar(connection, "SELECT COUNT(*) FROM account_current_states"))
                if "account_current_states" in tables
                else 0,
                "assets": int(scalar(connection, "SELECT COUNT(*) FROM asset_registry"))
                if "asset_registry" in tables
                else 0,
                "lineage": int(scalar(connection, "SELECT COUNT(*) FROM data_lineage_records"))
                if "data_lineage_records" in tables
                else 0,
                "history_events": int(scalar(connection, "SELECT COUNT(*) FROM account_history_events"))
                if "account_history_events" in tables
                else 0,
                "latest_snapshot_id": int(scalar(connection, "SELECT COALESCE(MAX(snapshot_id), 0) FROM account_snapshots")),
            }
            if "asset_registry" in tables:
                result["asset_statuses"] = {
                    str(row[0]): int(row[1])
                    for row in connection.execute(
                        "SELECT status, COUNT(*) FROM asset_registry GROUP BY status ORDER BY status"
                    )
                }
        return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    databases = sorted(args.data_dir.glob("*.sqlite3"), key=lambda item: item.name)
    report = {
        "label": args.label,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data_dir": str(args.data_dir.resolve()),
        "database_count": len(databases),
        "all_integrity_ok": True,
        "databases": [],
    }
    for database in databases:
        item = audit_database(database)
        report["databases"].append(item)
        report["all_integrity_ok"] = report["all_integrity_ok"] and item["integrity"] == "ok"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["database_count"] == 9 and report["all_integrity_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
