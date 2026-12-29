from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.knowledge_modules import modules_for_advisor_query
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.trusted_folder_knowledge import TrustedFolderKnowledgeService


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def clone_sqlite(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True) as src:
        with sqlite3.connect(destination) as dst:
            src.backup(dst)


def scalar(path: Path, sql: str) -> int:
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        return int(connection.execute(sql).fetchone()[0])


def account_business_state(path: Path) -> dict[str, object]:
    tables = (
        "five_open_groups", "accounts", "account_snapshots", "account_current_states",
        "asset_registry", "asset_current_states", "asset_history_events",
        "investment_records", "data_lineage_records", "account_history_events",
    )
    state: dict[str, object] = {}
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        for table in tables:
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not exists:
                state[table] = {"count": 0, "hash": ""}
                continue
            rows = [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
            digest = hashlib.sha256(
                json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest().upper()
            state[table] = {"count": len(rows), "hash": digest}
    return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--production", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    production = args.production.resolve()
    source_hashes_before = {
        file_name: sha256(production / file_name)
        for file_name in DATABASE_FILENAMES.values()
    }
    with tempfile.TemporaryDirectory(prefix="mh-v930-knowledge-") as temporary:
        sandbox = Path(temporary)
        for file_name in DATABASE_FILENAMES.values():
            clone_sqlite(production / file_name, sandbox / file_name)
        account_db = sandbox / DATABASE_FILENAMES["accounts"]
        knowledge_db = sandbox / DATABASE_FILENAMES["knowledge"]
        content_db = sandbox / DATABASE_FILENAMES["content_analysis"]
        account_state_before = account_business_state(account_db)
        accounts = GrowthRepository(account_db)
        knowledge = KnowledgeRepository(
            knowledge_db, content_analysis_database_path=content_db
        )
        before_personal = scalar(
            knowledge_db, "SELECT COUNT(*) FROM personal_documents WHERE is_latest=1"
        )
        service = TrustedFolderKnowledgeService(
            source, accounts, knowledge, report_dir=sandbox / "reports"
        )
        first = service.sync()
        current_personal = scalar(
            knowledge_db, "SELECT COUNT(*) FROM personal_documents WHERE is_latest=1"
        )
        second = service.sync()
        account_state_after = account_business_state(account_db)
        counts = knowledge.personal_module_counts(include_historical=True)

        equipment = knowledge.list_personal_by_module("EQUIPMENT", "符石", limit=20)
        pets = knowledge.list_personal_by_module("PET", "召唤兽", limit=20)
        activities = knowledge.list_personal_by_module("ACTIVITY", "活动", limit=20)
        market = knowledge.list_personal_by_module("MARKET", "物价", limit=20)
        accounts_docs = knowledge.list_personal_by_module(
            "ACCOUNT_REFERENCE", include_historical=False, limit=30
        )
        strategies = knowledge.list_personal_by_module(
            "STRATEGY", include_historical=False, limit=100
        )
        archives = knowledge.list_personal_by_module(
            "HISTORICAL_ARCHIVE", include_historical=True, limit=100
        )
        v8_current = any("V8" in str(row.get("file_name") or "") for row in strategies)
        v7_current = any("V7" in str(row.get("file_name") or "") for row in strategies)
        v7_archived = any("V7" in str(row.get("file_name") or "") for row in archives)
        route_cases = {
            "装备分析": modules_for_advisor_query(
                "分析这件装备的符石和宝石", route_type="EQUIPMENT_DECISION"
            ),
            "活动推荐": modules_for_advisor_query(
                "今天适合做什么活动和副本", route_type="ACTIVITY_RECOMMENDATION"
            ),
            "仓库利用": modules_for_advisor_query(
                "仓库资源怎么利用", route_type="INVESTMENT_ANALYSIS",
                route_modes=("ASSET_REFERENCE",),
            ),
        }
        source_hashes_after = {
            file_name: sha256(production / file_name)
            for file_name in DATABASE_FILENAMES.values()
        }
        checks = {
            "source_document_count_64": first.scanned == 64,
            "first_sync_no_failure": first.failed == 0,
            "second_sync_no_new_versions": second.imported == 0 and second.failed == 0,
            "account_business_state_untouched": account_state_before == account_state_after,
            "production_databases_untouched": source_hashes_before == source_hashes_after,
            "equipment_module_search": bool(equipment),
            "pet_module_search": bool(pets),
            "activity_module_search": bool(activities),
            "market_module_search": bool(market),
            "account_reference_module_search": bool(accounts_docs),
            "v8_is_current_reference": v8_current,
            "v7_not_in_current_strategy": not v7_current,
            "v7_is_historical_archive": v7_archived,
            "advisor_equipment_route": "EQUIPMENT" in route_cases["装备分析"],
            "advisor_activity_route": "ACTIVITY" in route_cases["活动推荐"],
            "advisor_asset_route": "ASSET_REFERENCE" in route_cases["仓库利用"],
        }
        payload = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": str(source),
            "source_files": first.scanned,
            "before_personal_current": before_personal,
            "after_personal_current": current_personal,
            "first_sync": first.as_dict(),
            "second_sync": second.as_dict(),
            "module_counts": counts,
            "module_search_samples": {
                "equipment": [row["file_name"] for row in equipment[:5]],
                "pet": [row["file_name"] for row in pets[:5]],
                "activity": [row["file_name"] for row in activities[:5]],
                "market": [row["file_name"] for row in market[:5]],
                "account_reference": [row["file_name"] for row in accounts_docs[:8]],
            },
            "advisor_route_modules": route_cases,
            "checks": checks,
            "passed": all(checks.values()),
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "passed": payload["passed"],
        "source_files": payload["source_files"],
        "before_personal_current": payload["before_personal_current"],
        "after_personal_current": payload["after_personal_current"],
        "module_counts": payload["module_counts"],
        "checks": payload["checks"],
    }, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
