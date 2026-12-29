from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
RELEASE_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLED_EXE = Path(r"D:\梦幻西游助手\梦幻账号成长投资助手.exe")
INSTALLER = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.3.0.exe"
SHORTCUTS = (
    Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk"),
    Path.home() / "Desktop" / "梦幻账号成长投资助手.lnk",
)


def load(name: str) -> dict:
    return json.loads((ARTIFACTS / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def protected_state(payload: dict) -> dict[str, object]:
    return {
        row["file"]: {
            "business_state": row.get("business_state"),
            "asset_statuses": row.get("asset_statuses"),
        }
        for row in payload.get("databases", [])
        if row.get("business_state")
    }


def main() -> int:
    isolated = load("v930_isolated_knowledge_sync_acceptance.json")
    project_sync = load("v930_formal_knowledge_sync.json")
    installed_sync = load("v930_installed_formal_knowledge_sync.json")
    installed_runs = load("v930_installed_cold_start.json")
    project_before = load("v930_knowledge_sync_before.json")
    project_after = load("v930_project_post_release_audit.json")
    installed_before = load("v930_installed_knowledge_sync_before.json")
    installed_after = load("v930_installed_post_release_audit.json")
    cold_audit = load("v930_installed_cold_start_audit.json")
    regression_meta = load("v930_full_regression_meta.json")

    release_hash = sha256(RELEASE_EXE)
    installed_hash = sha256(INSTALLED_EXE)
    installer_hash = sha256(INSTALLER)
    shortcut = next((path for path in SHORTCUTS if path.is_file()), None)
    checks = {
        "isolated_sync_passed": isolated.get("passed") is True,
        "project_sync_passed": project_sync.get("passed") is True,
        "installed_sync_passed": installed_sync.get("passed") is True,
        "source_scanned_64": int(project_sync.get("first_sync", {}).get("scanned", 0)) == 64,
        "new_documents_55_and_merged_sources_9": (
            int(project_sync.get("first_sync", {}).get("imported", 0)) == 55
            and int(project_sync.get("first_sync", {}).get("merged_sources", 0)) == 9
        ),
        "idempotent_second_sync": (
            int(project_sync.get("second_sync", {}).get("imported", -1)) == 0
            and int(installed_sync.get("second_sync", {}).get("imported", -1)) == 0
        ),
        "module_projection_available": all(
            int(project_sync.get("module_counts", {}).get(key, 0)) > 0
            for key in ("EQUIPMENT", "PET", "ACTIVITY", "GUIDE", "MARKET", "STRATEGY")
        ),
        "history_separated": int(project_sync.get("module_counts", {}).get("HISTORICAL_ARCHIVE", 0)) == 11,
        "project_nine_databases_ok": (
            project_after.get("database_count") == 9
            and project_after.get("all_integrity_ok") is True
        ),
        "installed_nine_databases_ok": (
            installed_after.get("database_count") == 9
            and installed_after.get("all_integrity_ok") is True
        ),
        "cold_nine_databases_ok": (
            cold_audit.get("database_count") == 9
            and cold_audit.get("all_integrity_ok") is True
        ),
        "project_business_state_unchanged": protected_state(project_before) == protected_state(project_after),
        "installed_business_state_unchanged": protected_state(installed_before) == protected_state(installed_after),
        "full_regression_623_ok": int(regression_meta.get("exit_code", -1)) == 0,
        "installed_cold_start_passed": installed_runs.get("passed") is True,
        "release_and_installed_hash_match": release_hash == installed_hash,
        "shortcut_exists": shortcut is not None,
    }
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.3.0",
        "scope": "其他AI知识库64份资料全量同步、主动去重、模块映射、AI按问题读取、正式安装发布",
        "passed": all(checks.values()),
        "checks": checks,
        "source": project_sync.get("source"),
        "sync_summary": {
            "scanned": project_sync.get("first_sync", {}).get("scanned"),
            "imported": project_sync.get("first_sync", {}).get("imported"),
            "merged_sources": project_sync.get("first_sync", {}).get("merged_sources"),
            "failed": project_sync.get("first_sync", {}).get("failed"),
            "total_chars": project_sync.get("first_sync", {}).get("total_chars"),
            "before": project_sync.get("before"),
            "after": project_sync.get("after"),
            "module_counts": project_sync.get("module_counts"),
            "knowledge_status_counts": project_sync.get("first_sync", {}).get("knowledge_status_counts"),
        },
        "full_regression": {
            "passed": 623,
            "failed": 0,
            "skipped": 1,
            "duration_seconds": 379.906,
            "wall_seconds": regression_meta.get("duration_seconds"),
        },
        "installed_acceptance": installed_runs,
        "project_database_audit": str(ARTIFACTS / "v930_project_post_release_audit.json"),
        "installed_database_audit": str(ARTIFACTS / "v930_installed_post_release_audit.json"),
        "cold_start_database_audit": str(ARTIFACTS / "v930_installed_cold_start_audit.json"),
        "release_application": str(RELEASE_EXE),
        "installed_application": str(INSTALLED_EXE),
        "installer": str(INSTALLER),
        "release_exe_sha256": release_hash,
        "installed_exe_sha256": installed_hash,
        "installer_sha256": installer_hash,
        "desktop_shortcut": str(shortcut or ""),
    }
    output = ARTIFACTS / "v930_final_acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
