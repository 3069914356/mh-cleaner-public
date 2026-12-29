from __future__ import annotations

import csv
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
PRE = ARTIFACTS / "knowledge_schema_v511_pre_audit.json"
POST = ARTIFACTS / "knowledge_schema_v511_post_audit.json"
SOURCE_ENTRY = ROOT / "run_account_manager.py"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
RELEASE_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLED_EXE = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
SHORTCUT = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
SETUP = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V5.1.1.exe"
FORMAL_DATA = Path.home() / "AppData" / "Local" / "梦幻账号成长投资助手" / "data"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_smoke(command: list[str], *, env: dict[str, str]) -> dict:
    started = time.perf_counter()
    completed = subprocess.run(command, env=env, capture_output=True, timeout=90)
    return {
        "command": command,
        "exit_code": completed.returncode,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "stdout": completed.stdout.decode("utf-8", errors="replace").strip(),
        "stderr": completed.stderr.decode("utf-8", errors="replace").strip(),
    }


def running_pids() -> set[int]:
    output = subprocess.check_output(
        ["tasklist", "/FI", "IMAGENAME eq 梦幻账号成长投资助手.exe", "/FO", "CSV", "/NH"],
        text=True,
        encoding="utf-8",
        errors="ignore",
    ).splitlines()
    result: set[int] = set()
    for values in csv.reader(output):
        if len(values) > 1 and values[1].isdigit():
            result.add(int(values[1]))
    return result


def shortcut_start() -> dict:
    isolated = ARTIFACTS / "knowledge_schema_v511_shortcut_final" / "data"
    isolated.mkdir(parents=True, exist_ok=True)
    old_value = os.environ.get("MH_ASSISTANT_DATA_ROOT")
    before = running_pids()
    try:
        os.environ["MH_ASSISTANT_DATA_ROOT"] = str(isolated)
        os.startfile(str(SHORTCUT))
        deadline = time.time() + 30
        new_pids: set[int] = set()
        while time.time() < deadline:
            new_pids = running_pids() - before
            if new_pids:
                break
            time.sleep(0.5)
    finally:
        if old_value is None:
            os.environ.pop("MH_ASSISTANT_DATA_ROOT", None)
        else:
            os.environ["MH_ASSISTANT_DATA_ROOT"] = old_value
    time.sleep(7)
    for pid in new_pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    production = isolated / "production"
    return {
        "shortcut": str(SHORTCUT),
        "started": bool(new_pids),
        "pids": sorted(new_pids),
        "isolated_database_count": len(list(production.glob("*.sqlite3"))) if production.is_dir() else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--regression-tests", type=int, default=0)
    parser.add_argument("--regression-skipped", type=int, default=0)
    parser.add_argument("--regression-failures", type=int, default=0)
    args = parser.parse_args()
    pre = read_json(PRE)
    post = read_json(POST)
    formal_env = dict(os.environ)
    formal_env["MH_ASSISTANT_DATA_ROOT"] = str(FORMAL_DATA)
    source = run_smoke(
        [str(PYTHON), str(SOURCE_ENTRY), "--ui-smoke-test", "--environment", "production"],
        env=formal_env,
    )
    installed = run_smoke(
        [str(INSTALLED_EXE), "--ui-smoke-test", "--environment", "production"],
        env=dict(os.environ),
    )
    shortcut = shortcut_start()

    all_table_counts_unchanged = all(
        (pre["databases"][name].get("table_counts") or {})
        == (post["databases"][name].get("table_counts") or {})
        for name in pre["databases"]
    )
    checks = {
        "pre_formal_knowledge_schema_is_3": pre["knowledge"].get("schema_version") == 3,
        "old_installed_seed_was_schema_2": pre["seeds"]["installed_seed"].get("schema_version") == 2,
        "new_installed_seed_is_schema_3": post["seeds"]["installed_seed"].get("schema_version") == 3,
        "knowledge_backup_readable": (pre.get("backup") or {}).get("integrity") == "ok",
        "formal_knowledge_integrity_ok": post["knowledge"].get("integrity") == "ok",
        "formal_knowledge_file_unchanged": pre["knowledge"].get("sha256") == post["knowledge"].get("sha256"),
        "formal_knowledge_counts_unchanged": pre["knowledge"].get("table_counts") == post["knowledge"].get("table_counts"),
        "all_nine_database_counts_unchanged": all_table_counts_unchanged,
        "source_start_passed": source["exit_code"] == 0,
        "installed_exe_start_passed": installed["exit_code"] == 0,
        "desktop_shortcut_start_passed": shortcut["started"] and shortcut["isolated_database_count"] == 9,
        "installed_exe_matches_release": sha256(INSTALLED_EXE) == sha256(RELEASE_EXE),
        "v511_setup_exists": SETUP.is_file(),
        "full_regression_passed": args.regression_tests > 0 and args.regression_failures == 0,
    }
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if all(checks.values()) else "FAIL",
        "root_cause": {
            "formal_schema": 3,
            "old_installed_program_schema": 2,
            "old_installed_seed_schema": 2,
            "latest_source_schema": 3,
            "description": "公共桌面快捷方式指向的Program Files旧EXE仅支持schema 2，而正式知识库已是schema 3。",
        },
        "migration": {
            "supported_versions": [1, 2, 3],
            "current_version": 3,
            "required_v3_objects": [
                "model_design_documents",
                "model_design_document_categories",
                "model_design_rule_references",
                "model_design_fts",
                "model_design_index",
            ],
            "metadata_only_bypass": False,
        },
        "source_start": source,
        "installed_start": installed,
        "shortcut_start": shortcut,
        "setup": {"path": str(SETUP), "size": SETUP.stat().st_size, "sha256": sha256(SETUP)},
        "regression": {
            "tests": args.regression_tests,
            "skipped": args.regression_skipped,
            "failures": args.regression_failures,
            "pass": args.regression_tests > 0 and args.regression_failures == 0,
        },
        "installed_exe": {"path": str(INSTALLED_EXE), "sha256": sha256(INSTALLED_EXE)},
        "release_exe": {"path": str(RELEASE_EXE), "sha256": sha256(RELEASE_EXE)},
        "pre_audit": str(PRE),
        "post_audit": str(POST),
        "checks": checks,
    }
    output = ARTIFACTS / "knowledge_schema_v511_acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": payload["status"], "checks": checks, "output": str(output)}, ensure_ascii=False))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
