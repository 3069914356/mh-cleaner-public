from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "production"
OUTPUT_PATH = PROJECT_ROOT / ".qa" / "v1_ai_interaction_production_audit.json"

PROTECTED_TABLES = {
    "five_open_groups",
    "accounts",
    "account_snapshots",
    "account_current_states",
    "character_attributes",
    "equipment_summaries",
    "pet_summaries",
    "pet_equipment_summaries",
    "cultivation_records",
    "resource_records",
    "asset_registry",
    "asset_current_states",
    "asset_history_events",
    "investment_records",
    "price_records",
    "knowledge_documents",
    "personal_documents",
    "realtime_update_records",
    "chat_fact_update_outbox",
}


def canonical_table_hash(connection: sqlite3.Connection, table: str) -> str:
    rows = connection.execute(f'SELECT * FROM "{table}"').fetchall()
    material = "\n".join(
        json.dumps(list(row), ensure_ascii=False, sort_keys=False, default=str)
        for row in rows
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def main() -> None:
    report: dict[str, object] = {"database_count": 0, "all_integrity_ok": True, "databases": []}
    for path in sorted(DATA_ROOT.glob("*.sqlite3")):
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = {
            str(row[0]) for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        protected: dict[str, object] = {}
        for table in sorted(PROTECTED_TABLES & tables):
            count = int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            protected[table] = {
                "count": count,
                "content_sha256": canonical_table_hash(connection, table),
            }
        report["databases"].append(
            {
                "file": path.name,
                "integrity": integrity,
                "protected_tables": protected,
            }
        )
        if integrity.lower() != "ok":
            report["all_integrity_ok"] = False
        connection.close()
    report["database_count"] = len(report["databases"])
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
