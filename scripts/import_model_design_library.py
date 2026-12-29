from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.model_design_library import (
    MODEL_DESIGN_CATEGORIES,
    AIModelDesignLibraryService,
)


SOURCE_ROOT = Path(r"C:\Users\Administrator\Desktop\新建文件夹 (4)")
PRODUCTION_ROOT = ROOT / "data" / "production"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def backup_sqlite(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with readonly(source) as source_connection:
        with sqlite3.connect(destination) as destination_connection:
            source_connection.backup(destination_connection)


def database_state(path: Path) -> dict[str, Any]:
    with readonly(path) as connection:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {
            table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        }
    return {
        "path": str(path),
        "sha256": sha256(path),
        "integrity": integrity,
        "table_counts": counts,
    }


def table_digest(path: Path, table: str) -> str | None:
    with readonly(path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if exists is None:
            return None
        columns = [
            str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')
        ]
        rows = connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
        payload = [
            {column: row[column] for column in columns}
            for row in rows
        ]
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def restore_knowledge(backup_path: Path, production_path: Path) -> None:
    # The copy is a complete SQLite backup.  Replacing only the authorized
    # knowledge database prevents a partial model-design import while leaving
    # account/asset/investment databases untouched.
    with readonly(backup_path) as source_connection:
        with sqlite3.connect(production_path) as destination_connection:
            source_connection.backup(destination_connection)


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"model_design_library_{stamp}"
    backup_root = (
        ROOT / "data" / "backups" / "production" / f"model-design-library-{stamp}"
    )
    artifact_root.mkdir(parents=True, exist_ok=True)

    source_files = sorted(
        path for path in SOURCE_ROOT.rglob("*")
        if path.is_file() and path.suffix.casefold() in {".docx", ".doc", ".pdf", ".md", ".txt"}
    )
    if not source_files:
        raise RuntimeError(f"未发现模型设计文档：{SOURCE_ROOT}")
    source_before = {
        str(path): {
            "name": path.name,
            "sha256": sha256(path),
            "bytes": path.stat().st_size,
            "modified_time": datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(),
        }
        for path in source_files
    }

    databases = {
        key: PRODUCTION_ROOT / file_name
        for key, file_name in DATABASE_FILENAMES.items()
    }
    missing = [str(path) for path in databases.values() if not path.is_file()]
    if missing:
        raise RuntimeError("正式数据库不完整：" + "、".join(missing))
    before = {key: database_state(path) for key, path in databases.items()}
    if not all(row["integrity"] == "ok" for row in before.values()):
        raise RuntimeError("正式9库导入前完整性检查失败")

    knowledge_path = databases["knowledge"]
    protected_knowledge_tables = (
        "knowledge_documents", "personal_documents", "personal_document_sources"
    )
    protected_knowledge_before = {
        table: table_digest(knowledge_path, table) for table in protected_knowledge_tables
    }

    for key, source in databases.items():
        backup_sqlite(source, backup_root / source.name)
    backup = {
        key: database_state(backup_root / source.name)
        for key, source in databases.items()
    }
    if not all(row["integrity"] == "ok" for row in backup.values()):
        raise RuntimeError("正式9库备份不可读，已停止导入")

    rollback = {"performed": False, "reason": ""}
    try:
        service = AIModelDesignLibraryService(
            knowledge_path, PRODUCTION_ROOT / "model_design_archive"
        )
        imported = service.import_directory(SOURCE_ROOT)
        if imported.failed:
            raise RuntimeError(f"有{imported.failed}份文档导入失败")
        if imported.scanned != len(source_files):
            raise RuntimeError("扫描数量与源文件数量不一致")

        # Idempotency is a mandatory part of formal acceptance.
        repeated = service.import_directory(SOURCE_ROOT)
        index = service.list_index()
        coverage = service.coverage()
        query_cases = []
        for query in (
            "五开效率模型",
            "须弥价值判断",
            "为什么宝宝优先级高",
            "装备为什么这样评分",
        ):
            results = service.search(query, limit=8)
            query_cases.append(
                {
                    "query": query,
                    "result_count": len(results),
                    "document_ids": [row.get("document_id") for row in results],
                    "titles": [row.get("document_title") for row in results],
                    "categories": [row.get("category") for row in results],
                }
            )

        v5_modules = (
            "AccountValueModel", "PetInvestmentModel", "EquipmentInvestmentModel",
            "PetSkillValueModel", "FiveAccountEfficiencyModel",
            "DailyDecisionService", "DynamicGrowthRoutePlanner",
            "ChinaUserDecisionProfile", "UserBehaviorProfileService",
        )
        v5_rules = service.rules_for_modules(v5_modules, limit=80)
        if not v5_rules:
            raise RuntimeError("V5模块没有读取到结构化模型规则引用")
        if int(coverage["covered_categories"]) != len(MODEL_DESIGN_CATEGORIES):
            raise RuntimeError("七类模型设计覆盖不完整")
        if any(not row["result_count"] for row in query_cases):
            raise RuntimeError("自然语言查询验收存在空结果")
        if repeated.imported or repeated.failed or repeated.unchanged != len(source_files):
            raise RuntimeError("重复导入幂等检查失败")
    except Exception as exc:
        rollback = {"performed": True, "reason": f"{type(exc).__name__}: {exc}"}
        restore_knowledge(backup_root / knowledge_path.name, knowledge_path)
        raise

    source_after = {str(path): sha256(path) for path in source_files}
    after = {key: database_state(path) for key, path in databases.items()}
    protected_knowledge_after = {
        table: table_digest(knowledge_path, table) for table in protected_knowledge_tables
    }
    # The model-design import is authorized to change only the knowledge
    # database.  Account, analysis and runtime hold the protected account,
    # asset and investment records named by the acceptance requirement.
    protected_business_database_keys = ("accounts", "analysis", "runtime")
    unchanged_protected_business_databases = all(
        before[key]["sha256"] == after[key]["sha256"]
        and before[key]["table_counts"] == after[key]["table_counts"]
        for key in protected_business_database_keys
    )
    source_unchanged = all(
        source_before[path]["sha256"] == source_after[path] for path in source_before
    )
    protected_knowledge_unchanged = protected_knowledge_before == protected_knowledge_after

    checks = {
        "source_document_count_matches": len(source_files) == imported.scanned,
        "all_source_documents_unchanged": source_unchanged,
        "backup_nine_databases_readable": len(backup) == 9 and all(
            row["integrity"] == "ok" for row in backup.values()
        ),
        "six_design_documents_indexed": int(coverage["document_count"]) == len(source_files) == 6,
        "seven_categories_covered": int(coverage["covered_categories"]) == 7,
        "structured_rule_references_created": int(coverage["rule_reference_count"]) > 0,
        "all_query_cases_return_results": all(row["result_count"] > 0 for row in query_cases),
        "duplicate_import_is_idempotent": (
            repeated.imported == 0 and repeated.unchanged == len(source_files)
            and repeated.failed == 0
        ),
        "v5_rule_reference_ready": len(v5_rules) > 0,
        "existing_knowledge_documents_unchanged": protected_knowledge_unchanged,
        "account_asset_investment_databases_unchanged": unchanged_protected_business_databases,
        "formal_nine_database_integrity": all(row["integrity"] == "ok" for row in after.values()),
        "rollback_not_required": not rollback["performed"],
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "source_root": str(SOURCE_ROOT),
        "source_files": list(source_before.values()),
        "backup_directory": str(backup_root),
        "import": {
            "scanned": imported.scanned,
            "imported": imported.imported,
            "unchanged": imported.unchanged,
            "failed": imported.failed,
            "document_ids": list(imported.document_ids),
            "category_counts": imported.categories,
            "rule_reference_count": imported.rule_reference_count,
            "files": list(imported.files),
        },
        "repeat_import": {
            "imported": repeated.imported,
            "unchanged": repeated.unchanged,
            "failed": repeated.failed,
        },
        "coverage": coverage,
        "model_design_index": index,
        "query_cases": query_cases,
        "v5_reference_preview": v5_rules[:20],
        "v5_reference_count_sampled": len(v5_rules),
        "before": before,
        "after": after,
        "backup": backup,
        "protected_knowledge_before": protected_knowledge_before,
        "protected_knowledge_after": protected_knowledge_after,
        "rollback": rollback,
        "checks": checks,
    }
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(output, ROOT / "artifacts" / "model_design_library_latest.json")
    print(json.dumps({"status": status, "output": str(output), "checks": checks}, ensure_ascii=False))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
