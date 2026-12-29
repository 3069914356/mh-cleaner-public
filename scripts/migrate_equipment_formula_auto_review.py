from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from mh_growth_assistant.formula_database import FormulaRepository


DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_databases(root: Path) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in DATABASE_NAMES:
        path = root / name
        if not path.exists():
            result[name] = {"exists": False}
            continue
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            result[name] = {
                "exists": True,
                "sha256": sha256(path),
                "size": path.stat().st_size,
                "integrity": connection.execute("PRAGMA integrity_check").fetchone()[0],
                "table_count": connection.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table'"
                ).fetchone()[0],
            }
        finally:
            connection.close()
    return result


def formula_counts(path: Path) -> dict[str, int]:
    connection = sqlite3.connect(path)
    try:
        return {
            str(status): int(count)
            for status, count in connection.execute(
                "SELECT review_status, count(*) FROM formulas GROUP BY review_status"
            ).fetchall()
        }
    finally:
        connection.close()


def business_counts(path: Path) -> dict[str, int]:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        result: dict[str, int] = {}
        for table in ("account_snapshots", "asset_registry", "investment_records"):
            if table in tables:
                result[table] = int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
        return result
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=Path("data/production"))
    parser.add_argument("--artifact", type=Path, default=Path("artifacts/equipment_formula_auto_review.json"))
    parser.add_argument("--backup-root", type=Path, default=Path("data/backups/production"))
    args = parser.parse_args()

    data_root = args.data_root.resolve()
    formula_path = data_root / "梦幻账号成长投资助手_公式库.sqlite3"
    knowledge_path = data_root / "梦幻账号成长投资助手_资料库.sqlite3"
    main_path = data_root / "梦幻账号成长投资助手.sqlite3"
    if not formula_path.exists() or not knowledge_path.exists():
        raise SystemExit("公式库或资料库不存在，已停止迁移")

    before = inspect_databases(data_root)
    counts_before = formula_counts(formula_path)
    business_before = business_counts(main_path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = (args.backup_root / f"equipment-formula-auto-review-{stamp}").resolve()
    backup_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(formula_path, backup_dir / formula_path.name)

    repository = FormulaRepository(formula_path, knowledge_path)
    auto_review = repository.auto_review_existing()
    seeded = repository.seed_verified_equipment_formulas()

    after = inspect_databases(data_root)
    counts_after = formula_counts(formula_path)
    business_after = business_counts(main_path)
    unchanged_other_databases = all(
        before[name].get("sha256") == after[name].get("sha256")
        for name in DATABASE_NAMES if name != formula_path.name
    )
    report = {
        "operation": "EQUIPMENT_FORMULA_AUTO_REVIEW",
        "executed_at": datetime.now().isoformat(timespec="seconds"),
        "backup": str(backup_dir / formula_path.name),
        "auto_review": auto_review,
        "seeded_formula_ids": seeded,
        "formula_counts_before": counts_before,
        "formula_counts_after": counts_after,
        "pending_after": int(counts_after.get("PENDING_REVIEW", 0)),
        "business_counts_before": business_before,
        "business_counts_after": business_after,
        "business_counts_unchanged": business_before == business_after,
        "other_database_hashes_unchanged": unchanged_other_databases,
        "database_audit_before": before,
        "database_audit_after": after,
        "pass": (
            int(counts_after.get("PENDING_REVIEW", 0)) == 0
            and business_before == business_after
            and unchanged_other_databases
            and all(row.get("integrity") == "ok" for row in after.values() if row.get("exists"))
        ),
    }
    args.artifact.parent.mkdir(parents=True, exist_ok=True)
    args.artifact.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "pass": report["pass"],
        "backup": report["backup"],
        "auto_review": auto_review,
        "formula_counts_before": counts_before,
        "formula_counts_after": counts_after,
        "business_counts_unchanged": report["business_counts_unchanged"],
        "other_database_hashes_unchanged": unchanged_other_databases,
        "artifact": str(args.artifact.resolve()),
    }, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
