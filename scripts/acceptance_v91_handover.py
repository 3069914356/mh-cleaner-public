from __future__ import annotations

import ast
import hashlib
import json
import shutil
import sqlite3
import sys
import time
import zipfile
from contextlib import closing
from datetime import date, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.analysis_database import initialize_analysis_database
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.v91_evidence import EvidenceManagementService
from mh_growth_assistant.v91_maintenance import (
    DiagnosticPackageService,
    EnvironmentCheckService,
    ModelConfigurationTemplateService,
)
from mh_growth_assistant.v91_operations import OperatingDataManagementService


PRODUCTION = ROOT / "data" / "production"
ARTIFACT = ROOT / "artifacts" / "v91" / "acceptance"
ISOLATED = ARTIFACT / "isolated_restore"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f"file:{source.resolve().as_posix()}?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst)


def read_only_audit(root: Path) -> dict:
    items: dict[str, dict] = {}
    for key, filename in DATABASE_FILENAMES.items():
        path = root / filename
        item = {"path": str(path), "exists": path.is_file()}
        if path.is_file():
            with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
                item["integrity"] = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
                item["tables"] = int(connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()[0])
                if key == "analysis":
                    item["schema_version"] = int(connection.execute(
                        "SELECT value FROM analysis_meta WHERE key='schema_version'"
                    ).fetchone()[0])
                if key == "accounts":
                    item["business"] = {
                        "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
                        "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
                        "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
                        "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
                    }
            item["sha256"] = sha256(path)
        items[key] = item
    return {
        "root": str(root),
        "database_count": sum(1 for item in items.values() if item["exists"]),
        "all_integrity_ok": all(item.get("integrity") == "ok" for item in items.values()),
        "databases": items,
    }


def source_audit() -> dict:
    src = ROOT / "src" / "mh_growth_assistant"
    service_suffixes = ("Service", "Manager", "Repository", "Router", "Orchestrator", "Engine")
    classes: set[str] = set()
    functions = 0
    syntax_errors: list[str] = []
    for path in sorted(src.glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeError) as exc:
            syntax_errors.append(f"{path.name}: {exc}")
            continue
        functions += sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in ast.walk(tree))
        classes.update(
            node.name for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and node.name.endswith(service_suffixes)
        )
    handover = ROOT / "docs" / "ai_handover"
    required = {
        "AI_HANDOVER_START_HERE.md", "ARCHITECTURE_OVERVIEW.md", "SOURCE_CODE_MAP.md",
        "SERVICE_CATALOG.md", "DATABASE_DICTIONARY.md", "ROUTING_MAP.md",
        "MODEL_PROVIDER_GUIDE.md", "UI_PAGE_MAP.md", "BUILD_GUIDE.md", "TEST_GUIDE.md",
        "RELEASE_GUIDE.md", "MIGRATION_GUIDE.md", "TROUBLESHOOTING.md",
        "SECURITY_BOUNDARIES.md", "DATA_LINEAGE_GUIDE.md", "FEATURE_CATALOG.md",
    }
    actual = {path.name for path in handover.glob("*.md")}
    return {
        "python_modules": len(list(src.glob("*.py"))),
        "service_like_classes": len(classes),
        "functions_and_methods": functions,
        "syntax_errors": syntax_errors,
        "handover_required": len(required),
        "handover_present": len(required & actual),
        "handover_missing": sorted(required - actual),
        "passed": not syntax_errors and required <= actual,
    }


def assert_zip_safe(path: Path) -> dict:
    forbidden = ("sk-", "bearer ", "authorization", ".sqlite3")
    findings: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.casefold().endswith((".sqlite3", ".db")):
                findings.append(f"数据库文件:{name}")
            data = archive.read(name)
            text = data.decode("utf-8", errors="ignore").casefold()
            for token in forbidden[:-1]:
                if token in text and "已脱敏" not in text:
                    findings.append(f"敏感标记:{name}:{token}")
    return {"path": str(path), "findings": findings, "passed": not findings}


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    production_before = read_only_audit(PRODUCTION)
    production_hashes = {
        key: item.get("sha256") for key, item in production_before["databases"].items()
    }
    if production_before["database_count"] != 9 or not production_before["all_integrity_ok"]:
        raise RuntimeError("正式9库未通过开发前只读审计")
    if production_before["databases"]["accounts"]["business"] != {
        "accounts": 7, "snapshots": 94, "assets": 50, "investments": 8,
    }:
        raise RuntimeError("正式账号基线与V9发布门不一致")

    if ISOLATED.exists():
        resolved = ISOLATED.resolve()
        if ARTIFACT.resolve() not in resolved.parents:
            raise RuntimeError("隔离恢复目录越界")
        shutil.rmtree(resolved)
    ISOLATED.mkdir(parents=True)
    for filename in DATABASE_FILENAMES.values():
        copy_sqlite(PRODUCTION / filename, ISOLATED / filename)
    isolated_pre = read_only_audit(ISOLATED)
    initialize_analysis_database(ISOLATED / DATABASE_FILENAMES["analysis"])
    isolated_post_migration = read_only_audit(ISOLATED)

    repository = AnalysisRepository(ISOLATED / DATABASE_FILENAMES["analysis"])
    operations = OperatingDataManagementService(repository)
    preview = operations.preview_rows([{
        "五开组合ID": 1,
        "日期": date.today().isoformat(),
        "活动名称": "V9.1隔离恢复演练",
        "游戏币收入（万）": 120,
        "物品折算收入（万）": 30,
        "游戏币投入（万）": 20,
        "点卡或时间成本（万）": 10,
        "资源消耗（万）": 5,
        "实际用时（分钟）": 180,
        "价格来源": "隔离验收样本",
        "数据来源": "V9.1恢复演练",
        "是否确认": "是",
    }])
    operating_result = operations.confirm_rows(preview, source="V9.1_ISOLATED_RECOVERY")
    duplicate_result = operations.confirm_rows(preview, source="V9.1_DUPLICATE_CHECK")

    evidence = EvidenceManagementService(repository)
    evidence_row = evidence.register({
        "evidence_key": "v91.acceptance.official_rule",
        "evidence_type": "GAME_RULE",
        "name": "V9.1隔离证据样本",
        "source_file": "官方资料入口",
        "source_path": "https://xyq.163.com/",
        "source_date": date.today().isoformat(),
        "status": "OFFICIAL",
        "confirmed": True,
        "completeness": 1.0,
        "has_original": True,
        "content": "V9.1 isolated only",
    })
    evidence_gap = evidence.gap_report([
        {"evidence_key": "v91.acceptance.official_rule"},
        {"evidence_key": "v91.acceptance.missing_price"},
    ])

    environment = EnvironmentCheckService(
        ROOT, [PRODUCTION / name for name in DATABASE_FILENAMES.values()]
    )
    environment_result = environment.run()
    template_path = ARTIFACT / "model_configuration_template.json"
    ModelConfigurationTemplateService(repository).export(template_path)
    template_payload = json.loads(template_path.read_text(encoding="utf-8"))

    diagnostic_service = DiagnosticPackageService(
        ROOT, environment, repository, [ROOT / "data" / "backups" / "production"]
    )
    diagnostic_results = []
    for level in ("BASIC", "STANDARD", "PRIVATE_LOCAL"):
        path = ARTIFACT / f"diagnostic_{level.lower()}.zip"
        diagnostic_service.generate(
            path, level=level,
            private_summary={"account_count": 7, "note": "仅本机隔离摘要"},
        )
        diagnostic_results.append(assert_zip_safe(path))

    production_after = read_only_audit(PRODUCTION)
    hashes_unchanged = production_hashes == {
        key: item.get("sha256") for key, item in production_after["databases"].items()
    }
    source_result = source_audit()
    recovery_passed = (
        isolated_pre["database_count"] == 9
        and isolated_pre["all_integrity_ok"]
        and isolated_post_migration["all_integrity_ok"]
        and isolated_post_migration["databases"]["analysis"].get("schema_version") == 29
        and isolated_post_migration["databases"]["accounts"]["business"]
        == production_before["databases"]["accounts"]["business"]
    )
    checks = {
        "ordinary_user": source_result["passed"] and recovery_passed,
        "dream_advisor": evidence_row.get("status") == "OFFICIAL" and len(evidence_gap["missing"]) == 1,
        "ai_architect": source_result["service_like_classes"] > 0 and source_result["handover_present"] == 16,
        "software_engineer": not source_result["syntax_errors"],
        "data_security": hashes_unchanged and all(item["passed"] for item in diagnostic_results),
        "long_term_maintainer": template_payload.get("contains_api_key") is False,
        "reverse_challenge": duplicate_result.get("duplicate_count", 0) >= 1,
        "privacy_reviewer": all(item["passed"] for item in diagnostic_results),
        "recovery_operator": recovery_passed,
        "release_manager": production_after["all_integrity_ok"] and hashes_unchanged,
    }

    result = {
        "version": "V9.1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "production_before": production_before,
        "isolated_pre": isolated_pre,
        "isolated_post_migration": isolated_post_migration,
        "operations": {
            "preview": preview,
            "confirmed": operating_result,
            "duplicate": duplicate_result,
        },
        "evidence": {"registered": evidence_row, "gap_report": evidence_gap},
        "environment": environment_result,
        "model_template": {
            "path": str(template_path),
            "contains_api_key": template_payload.get("contains_api_key"),
            "profile_count": len(template_payload.get("profiles") or []),
        },
        "diagnostics": diagnostic_results,
        "source_audit": source_result,
        "recovery_passed": recovery_passed,
        "production_after": production_after,
        "production_hashes_unchanged": hashes_unchanged,
        "ten_role_checks": checks,
        "ten_role_passed": all(checks.values()),
    }
    result["passed"] = (
        recovery_passed and hashes_unchanged and source_result["passed"]
        and all(item["passed"] for item in diagnostic_results)
        and result["ten_role_passed"]
    )
    (ARTIFACT / "acceptance.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    summary = {
        "passed": result["passed"],
        "recovery_passed": recovery_passed,
        "production_hashes_unchanged": hashes_unchanged,
        "ten_role_passed": result["ten_role_passed"],
        "diagnostic_packages": len(diagnostic_results),
        "analysis_schema": isolated_post_migration["databases"]["analysis"].get("schema_version"),
        "business": production_after["databases"]["accounts"]["business"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
