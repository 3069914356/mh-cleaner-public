from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_database import connect_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import DataQualityService, LineageRepository
from mh_growth_assistant.data_environment import DataEnvironmentManager
from mh_growth_assistant.database import connect_database
from mh_growth_assistant.formula_database import FormulaRepository
from mh_growth_assistant.repository import GrowthRepository


def _table_counts(database_path: Path) -> dict[str, int]:
    connection = sqlite3.connect(f"file:{database_path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        tables = [
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]) for table in tables}
    finally:
        connection.close()


def _backfill_lineage(
    repository: GrowthRepository,
    analysis_repository: AnalysisRepository,
) -> dict[str, int]:
    lineage = LineageRepository(repository.database_path)
    investment_count = 0
    for group in repository.list_groups():
        for item in repository.list_investments(int(group["group_id"])):
            source = str(item.get("resource_source") or item.get("description") or "历史投资记录")
            lineage.add(
                entity_type="INVESTMENT", entity_id=int(item["investment_id"]),
                source_file_name=source[:200], modification_record="V1.0数据血缘回填",
                confirmation_status="CONFIRMED", confirmed_by="V1.0_MIGRATION",
            )
            investment_count += 1
    price_count = 0
    with connect_analysis_database(analysis_repository.database_path) as connection:
        rows = connection.execute(
            "SELECT price_record_id, source, raw_text, status FROM price_records ORDER BY price_record_id"
        ).fetchall()
    for item in rows:
        source = str(item["source"] or "历史价格记录")
        lineage.add(
            entity_type="PRICE_RECORD", entity_id=int(item["price_record_id"]),
            source_file_name=source[:200], modification_record="V1.0数据血缘回填；原价格记录未修改",
            confirmation_status="CONFIRMED" if str(item["status"]) == "ACTIVE" else "REJECTED",
            confirmed_by="V1.0_MIGRATION",
        )
        price_count += 1
    return {"investment_lineages": investment_count, "price_lineages": price_count}


def migrate(data_root: Path, *, backup: bool) -> dict[str, Any]:
    manager = DataEnvironmentManager(data_root)
    manager.ensure_layout()
    precheck = manager.status_check("production")
    if not precheck["ok"]:
        raise RuntimeError("正式数据库完整性检查未通过，已停止迁移")
    backup_result = manager.backup_environment(
        "production", reason="V1.0核心架构正式初始化前备份"
    ) if backup else None
    paths = manager.paths_for("production")
    before_counts = {
        "accounts": _table_counts(paths.accounts),
        "analysis": _table_counts(paths.analysis),
        "formulas": _table_counts(paths.formulas),
    }

    repository = GrowthRepository(paths.accounts)
    analysis = AnalysisRepository(paths.analysis)
    formulas = FormulaRepository(paths.formulas, paths.knowledge)
    current_backfill = repository.rebuild_v1_current_architecture()
    system_formula_ids = formulas.seed_v1_system_formulas()
    lineage_backfill = _backfill_lineage(repository, analysis)

    quality = DataQualityService(paths.accounts)
    quality_findings = []
    for group in repository.list_groups():
        for account in repository.list_accounts(int(group["group_id"])):
            snapshot = repository.get_latest_snapshot(int(account["account_id"]))
            if snapshot:
                quality_findings.extend(quality.validate_snapshot(int(account["account_id"]), snapshot))
    quality_issue_ids = quality.persist(quality_findings)

    after_counts = {
        "accounts": _table_counts(paths.accounts),
        "analysis": _table_counts(paths.analysis),
        "formulas": _table_counts(paths.formulas),
    }
    postcheck = manager.status_check("production")
    if not postcheck["ok"]:
        raise RuntimeError("迁移后数据库完整性检查失败")
    with connect_database(paths.accounts) as connection:
        current_rows = [
            dict(row) for row in connection.execute(
                """
                SELECT a.group_id, a.account_id, a.slot_no, a.character_name,
                       c.snapshot_id, c.confirmed_at
                FROM account_current_states c
                JOIN accounts a ON a.account_id=c.account_id
                ORDER BY a.group_id, a.slot_no
                """
            ).fetchall()
        ]
        asset_counts = {
            row["asset_type"]: int(row["amount"])
            for row in connection.execute(
                "SELECT asset_type, COUNT(*) AS amount FROM asset_registry GROUP BY asset_type"
            ).fetchall()
        }
        lineage_total = int(connection.execute("SELECT COUNT(*) FROM data_lineage_records").fetchone()[0])
    return {
        "status": "COMPLETED",
        "backup": backup_result,
        "precheck": {"ok": precheck["ok"], "database_count": len(precheck["files"])},
        "current_backfill": current_backfill,
        "current_states": current_rows,
        "asset_counts": asset_counts,
        "lineage_backfill": lineage_backfill,
        "lineage_total": lineage_total,
        "system_formula_ids": system_formula_ids,
        "formula_counts": {
            "confirmed": formulas.count("CONFIRMED"),
            "pending_review": formulas.count("PENDING_REVIEW"),
        },
        "quality_issue_ids": list(quality_issue_ids),
        "before_counts": before_counts,
        "after_counts": after_counts,
        "postcheck": {
            "ok": postcheck["ok"],
            "databases": [
                {"key": item["database_key"], "integrity": item["integrity"], "tables": item["table_count"]}
                for item in postcheck["files"]
            ],
        },
        "ai_analysis_executed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=PROJECT_ROOT / "data")
    parser.add_argument("--backup", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = migrate(args.data_root, backup=args.backup)
    content = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
