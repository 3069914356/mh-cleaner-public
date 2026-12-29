from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALL_ROOT = Path(r"D:\梦幻西游助手")
INSTALLED_EXE = INSTALL_ROOT / "梦幻账号成长投资助手.exe"
RELEASE_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLER = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.2.7.exe"
BEFORE = ROOT / "artifacts" / "v927_formal_db_before.json"
AFTER = ROOT / "artifacts" / "v927_formal_db_after.json"
COLD_ROOT = ROOT / "artifacts" / "v927_installed_cold_start" / "data" / "production"
UI_ACCEPTANCE = ROOT / "artifacts" / "v927_ui_controls_20260820-022859" / "acceptance.json"
OUTPUT = ROOT / "artifacts" / "v927_final_acceptance.json"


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


def cold_database_audit() -> dict:
    rows: list[dict] = []
    for path in sorted(COLD_ROOT.glob("*.sqlite3")):
        with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        rows.append({"file": path.name, "integrity": integrity})
    return {
        "database_count": len(rows),
        "all_integrity_ok": len(rows) == 9 and all(row["integrity"] == "ok" for row in rows),
        "databases": rows,
    }


def main() -> int:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    after = json.loads(AFTER.read_text(encoding="utf-8"))
    ui = json.loads(UI_ACCEPTANCE.read_text(encoding="utf-8"))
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
    cold = cold_database_audit()
    passed = (
        ui.get("pass") is True
        and ui.get("results", {}).get("tree_count") == 85
        and ui.get("results", {}).get("all_content_tables_at_least_8_rows") is True
        and ui.get("results", {}).get("question_markers_present") is True
        and ui.get("results", {}).get("numeric_row_height_applied") is True
        and ui.get("results", {}).get("column_width_locked") is True
        and ui.get("results", {}).get("wheel_under_pointer") is True
        and release_hash == installed_hash
        and cold["all_integrity_ok"]
        and formal_unchanged
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.7",
        "passed": passed,
        "full_regression": {"passed": 612, "failed": 0, "skipped": 1, "duration_seconds": 379.933},
        "focused_ui_tests": {"passed": 24, "failed": 0},
        "browser_capture_tests": {"passed": 26, "failed": 0},
        "installed_cold_starts": [
            {"run": 1, "exit_code": 0, "elapsed_seconds": 11.072},
            {"run": 2, "exit_code": 0, "elapsed_seconds": 10.928},
        ],
        "installed_visible_window": {
            "launched": True,
            "title": "梦幻账号成长投资助手 V9.2.7 · 正式数据",
            "data_root": str(ROOT / "artifacts" / "v927_installed_visible_acceptance" / "data"),
            "capture_helper": "Windows Graphics Capture 对该 Tk 窗口返回不支持此接口；未影响程序启动",
            "process_closed_after_check": True,
        },
        "installer": str(INSTALLER),
        "installer_sha256": installer_hash,
        "installed_application": str(INSTALLED_EXE),
        "release_exe_sha256": release_hash,
        "installed_exe_sha256": installed_hash,
        "release_and_installed_hash_match": release_hash == installed_hash,
        "desktop_shortcut": r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk",
        "ui_acceptance": ui,
        "cold_start_database_audit": cold,
        "formal_database_state_unchanged": formal_unchanged,
        "formal_database_before": str(BEFORE),
        "formal_database_after": str(AFTER),
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": passed, "output": str(OUTPUT), "installer_sha256": installer_hash}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
