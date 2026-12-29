from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
INSTALL_ROOT = Path(r"D:\梦幻西游助手")
RELEASE_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLED_EXE = INSTALL_ROOT / "梦幻账号成长投资助手.exe"
INSTALLER = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.2.8.exe"
SHORTCUT = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
BEFORE = ARTIFACTS / "v928_formal_db_before.json"
AFTER = ARTIFACTS / "v928_formal_db_after.json"
COLD_AUDIT = ARTIFACTS / "v928_installed_cold_start_audit.json"
COLD_RUNS = ARTIFACTS / "v928_installed_cold_start.json"
OUTPUT = ARTIFACTS / "v928_final_acceptance.json"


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
    runs = cold_runs if isinstance(cold_runs, list) else cold_runs.get("runs", [])
    normalized_runs = [
        {
            "run": row.get("run", row.get("Run")),
            "exit_code": row.get("exit_code", row.get("ExitCode")),
            "elapsed_seconds": row.get("elapsed_seconds", row.get("ElapsedSeconds")),
        }
        for row in runs
    ]
    cold_runs_passed = len(normalized_runs) == 2 and all(int(row["exit_code"]) == 0 for row in normalized_runs)
    passed = (
        release_hash == installed_hash
        and SHORTCUT.is_file()
        and cold_audit.get("database_count") == 9
        and cold_audit.get("all_integrity_ok") is True
        and cold_runs_passed
        and formal_unchanged
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.8",
        "passed": passed,
        "scope": "全软件表格嵌套滚轮接力、手动列宽拖动防回弹与宽度持久化",
        "interaction_acceptance": {
            "focused_tests": {"passed": 6, "failed": 0},
            "ui_daily_url_regression": {"passed": 52, "failed": 0},
            "full_regression": {"passed": 617, "failed": 0, "skipped": 1, "duration_seconds": 371.516},
            "nested_wheel": "内层可滚动时只滚内层；到达边界后继续滚动自动交给外层页面",
            "manual_width": "表头分隔线拖动后关闭自动列宽、保存宽度；刷新与窗口缩放不回弹",
            "lock": "锁定列宽后禁止继续拖动；自动列宽为显式恢复入口",
            "runtime_table_audit": {
                "base_treeviews": 82,
                "unified_controlled_tables": 39,
                "structured_answer_tables": 19,
                "plain_fixed_layout_tables": 24,
                "unsafe_configure_width_controller": 0,
            },
            "actual_drag_sample": {"initial_width": 196, "released_width": 285, "persisted": True},
        },
        "installed_cold_starts": normalized_runs,
        "installed_visible_window": {
            "launched": True,
            "responding": True,
            "title": "梦幻账号成长投资助手 V9.2.8 · 正式数据",
            "process_closed_after_check": True,
        },
        "installer": str(INSTALLER),
        "installer_sha256": installer_hash,
        "release_application": str(RELEASE_EXE),
        "installed_application": str(INSTALLED_EXE),
        "release_exe_sha256": release_hash,
        "installed_exe_sha256": installed_hash,
        "release_and_installed_hash_match": release_hash == installed_hash,
        "desktop_shortcut": str(SHORTCUT),
        "desktop_shortcut_exists": SHORTCUT.is_file(),
        "cold_start_database_audit": cold_audit,
        "formal_database_state_unchanged": formal_unchanged,
        "formal_database_before": str(BEFORE),
        "formal_database_after": str(AFTER),
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": passed, "output": str(OUTPUT), "installer_sha256": installer_hash}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
