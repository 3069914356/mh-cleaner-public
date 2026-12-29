from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.trusted_folder_knowledge import TrustedFolderKnowledgeService


def account_state(path: Path) -> dict[str, object]:
    tables = (
        "five_open_groups", "accounts", "account_snapshots", "account_current_states",
        "asset_registry", "asset_current_states", "asset_history_events",
        "investment_records", "data_lineage_records", "account_history_events",
    )
    result: dict[str, object] = {}
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        for table in tables:
            rows = [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
            result[table] = {
                "count": len(rows),
                "hash": hashlib.sha256(
                    json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
                ).hexdigest().upper(),
            }
    return result


def count_personal(path: Path) -> tuple[int, int]:
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        current = int(connection.execute(
            "SELECT COUNT(*) FROM personal_documents WHERE is_latest=1"
        ).fetchone()[0])
        sources = int(connection.execute(
            "SELECT COUNT(*) FROM personal_document_sources"
        ).fetchone()[0])
    return current, sources


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != "SYNC-KNOWLEDGE-ONLY":
        raise SystemExit("正式同步确认口令不正确")
    source = args.source.resolve()
    data = args.data_dir.resolve()
    accounts_path = data / DATABASE_FILENAMES["accounts"]
    knowledge_path = data / DATABASE_FILENAMES["knowledge"]
    content_path = data / DATABASE_FILENAMES["content_analysis"]
    account_before = account_state(accounts_path)
    before_current, before_sources = count_personal(knowledge_path)
    accounts = GrowthRepository(accounts_path)
    knowledge = KnowledgeRepository(
        knowledge_path, content_analysis_database_path=content_path
    )
    service = TrustedFolderKnowledgeService(
        source,
        accounts,
        knowledge,
        report_dir=data / "import_reports",
    )
    first = service.sync()
    second = service.sync()
    after_current, after_sources = count_personal(knowledge_path)
    account_after = account_state(accounts_path)
    module_counts = knowledge.personal_module_counts(include_historical=True)
    checks = {
        "scanned_64": first.scanned == 64,
        "first_sync_no_failure": first.failed == 0,
        "idempotent_second_sync": second.imported == 0 and second.failed == 0,
        "account_facts_unchanged": account_before == account_after,
        "knowledge_records_available": after_current >= before_current,
        "equipment_module_available": module_counts.get("EQUIPMENT", 0) > 0,
        "pet_module_available": module_counts.get("PET", 0) > 0,
        "activity_module_available": module_counts.get("ACTIVITY", 0) > 0,
        "strategy_module_available": module_counts.get("STRATEGY", 0) > 0,
    }
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": str(source),
        "data_dir": str(data),
        "before": {"personal_current": before_current, "source_records": before_sources},
        "after": {"personal_current": after_current, "source_records": after_sources},
        "first_sync": first.as_dict(),
        "second_sync": second.as_dict(),
        "module_counts": module_counts,
        "checks": checks,
        "passed": all(checks.values()),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "passed": payload["passed"],
        "before": payload["before"],
        "after": payload["after"],
        "first_sync_summary": {
            "scanned": first.scanned, "imported": first.imported,
            "unchanged": first.unchanged, "merged_sources": first.merged_sources,
            "failed": first.failed,
        },
        "module_counts": module_counts,
        "checks": checks,
    }, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
