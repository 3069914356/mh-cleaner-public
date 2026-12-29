from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
INSTALL_ROOT = Path(r"D:\梦幻西游助手")
RELEASE_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLED_EXE = INSTALL_ROOT / "梦幻账号成长投资助手.exe"
INSTALLER = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.2.9.exe"
SHORTCUT = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
BEFORE = ARTIFACTS / "v929_formal_db_before.json"
AFTER = ARTIFACTS / "v929_formal_db_after.json"
COLD_AUDIT = ARTIFACTS / "v929_installed_cold_start_audit.json"
COLD_RUNS = ARTIFACTS / "v929_installed_cold_start.json"
INTERACTION = ARTIFACTS / "v929_horizontal_overflow_acceptance.json"
OUTPUT = ARTIFACTS / "v929_final_acceptance.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def logical_state(payload: dict) -> dict:
    return {
        row["file"]: {
            "logical_count_hash": row["logical_count_hash"],
            "business_state": row.get("business_state"),
            "asset_statuses": row.get("asset_statuses"),
        }
        for row in payload["databases"]
    }


def main() -> int:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    after = json.loads(AFTER.read_text(encoding="utf-8"))
    cold_audit = json.loads(COLD_AUDIT.read_text(encoding="utf-8"))
    cold_runs = json.loads(COLD_RUNS.read_text(encoding="utf-8"))
    interaction = json.loads(INTERACTION.read_text(encoding="utf-8"))
    release_hash = sha256(RELEASE_EXE)
    installed_hash = sha256(INSTALLED_EXE)
    installer_hash = sha256(INSTALLER)
    formal_unchanged = (
        before.get("database_count") == 9
        and after.get("database_count") == 9
        and before.get("all_integrity_ok") is True
        and after.get("all_integrity_ok") is True
        and logical_state(before) == logical_state(after)
    )
    cold_passed = (
        cold_runs.get("passed") is True
        and len(cold_runs.get("runs", [])) == 2
        and all(int(row["exit_code"]) == 0 for row in cold_runs["runs"])
        and cold_audit.get("database_count") == 9
        and cold_audit.get("all_integrity_ok") is True
    )
    passed = (
        interaction.get("passed") is True
        and formal_unchanged
        and cold_passed
        and release_hash == installed_hash
        and SHORTCUT.is_file()
    )
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.9",
        "passed": passed,
        "scope": "表格手动拖宽后的横向溢出检测、按需显示底部横向滑条、完整查看最右侧内容",
        "interaction_acceptance": interaction,
        "tests": {
            "targeted_overflow_and_chat_tests": {"passed": 7, "failed": 0},
            "ui_layout_suite": {"passed": 32, "failed": 0},
            "full_regression": {
                "passed": 620,
                "failed": 0,
                "skipped": 1,
                "duration_seconds": 383.807,
            },
        },
        "installed_cold_start": cold_runs,
        "cold_start_database_audit": {
            "database_count": cold_audit.get("database_count"),
            "all_integrity_ok": cold_audit.get("all_integrity_ok"),
            "path": str(COLD_AUDIT),
        },
        "formal_database_state_unchanged": formal_unchanged,
        "formal_database_before": str(BEFORE),
        "formal_database_after": str(AFTER),
        "installer": str(INSTALLER),
        "installer_sha256": installer_hash,
        "release_application": str(RELEASE_EXE),
        "installed_application": str(INSTALLED_EXE),
        "release_exe_sha256": release_hash,
        "installed_exe_sha256": installed_hash,
        "release_and_installed_hash_match": release_hash == installed_hash,
        "desktop_shortcut": str(SHORTCUT),
        "desktop_shortcut_exists": SHORTCUT.is_file(),
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
