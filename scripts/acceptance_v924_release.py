from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "v924" / "release_acceptance"
DIRECTORY_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
INSTALLED_EXE = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
USER_SHORTCUT = Path.home() / "Desktop" / "梦幻账号成长投资助手.lnk"
PUBLIC_SHORTCUT = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
INSTALLER = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V9.2.4.exe"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(exe: Path, data_root: Path, label: str, number: int) -> dict:
    env = dict(os.environ)
    env["MH_ASSISTANT_DATA_ROOT"] = str(data_root)
    started = time.perf_counter()
    result = subprocess.run(
        [str(exe), "--ui-smoke-test", "--environment", "production"],
        env=env,
        capture_output=True,
        timeout=120,
    )
    return {
        "label": label,
        "run": number,
        "exit_code": result.returncode,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "stderr_tail": result.stderr.decode("utf-8", errors="replace")[-600:],
    }


def read_shortcut(path: Path) -> dict:
    if not path.is_file():
        return {"exists": False, "path": str(path), "TargetPath": ""}
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('"
        + str(path).replace("'", "''")
        + "');[ordered]@{TargetPath=$s.TargetPath;Arguments=$s.Arguments;"
        "WorkingDirectory=$s.WorkingDirectory}|ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    payload = json.loads(result.stdout.strip()) if result.returncode == 0 else {}
    return {"exists": True, "path": str(path), **payload}


def audit_seed(root: Path) -> dict:
    production = root / "production"
    rows = []
    for name in DATABASE_NAMES:
        path = production / name
        integrity = "missing"
        if path.is_file():
            with sqlite3.connect(
                f"file:{path.resolve().as_posix()}?mode=ro", uri=True
            ) as connection:
                integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        rows.append({"name": name, "exists": path.is_file(), "integrity": integrity})
    return {
        "database_count": len(rows),
        "rows": rows,
        "passed": all(row["exists"] and row["integrity"] == "ok" for row in rows),
    }


def compare_installed_audits() -> dict:
    before_path = ROOT / "artifacts" / "v924" / "installed_formal_pre_release_audit.json"
    after_path = ROOT / "artifacts" / "v924" / "installed_formal_post_release_audit.json"
    if not before_path.exists() or not after_path.exists():
        return {"passed": False, "reason": "审计文件缺失"}
    before = json.loads(before_path.read_text(encoding="utf-8"))
    after = json.loads(after_path.read_text(encoding="utf-8"))

    def logical_rows(payload):
        return {
            row["file"]: {
                "logical_count_hash": row["logical_count_hash"],
                "business_state": row.get("business_state"),
                "asset_statuses": row.get("asset_statuses"),
            }
            for row in payload["databases"]
        }

    passed = (
        before.get("database_count") == 9
        and after.get("database_count") == 9
        and before.get("all_integrity_ok") is True
        and after.get("all_integrity_ok") is True
        and logical_rows(before) == logical_rows(after)
    )
    return {
        "passed": passed,
        "database_count_before": before.get("database_count"),
        "database_count_after": after.get("database_count"),
        "integrity_before": before.get("all_integrity_ok"),
        "integrity_after": after.get("all_integrity_ok"),
        "logical_state_unchanged": logical_rows(before) == logical_rows(after),
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    shortcut_candidates = [read_shortcut(USER_SHORTCUT), read_shortcut(PUBLIC_SHORTCUT)]
    shortcut = next(
        (
            row
            for row in shortcut_candidates
            if row.get("exists") and Path(str(row.get("TargetPath") or "")).is_file()
        ),
        shortcut_candidates[0],
    )
    shortcut_exe = Path(str(shortcut.get("TargetPath") or ""))
    targets = (
        (DIRECTORY_EXE, OUT / "directory_data", "目录版"),
        (INSTALLED_EXE, OUT / "installed_data", "安装版"),
        (shortcut_exe, OUT / "shortcut_data", "桌面快捷方式目标"),
    )
    runs = []
    seed_audits = {}
    for exe, data_root, label in targets:
        if not exe.is_file():
            runs.append({"label": label, "run": 0, "exit_code": -1, "elapsed_seconds": 0})
            continue
        for number in (1, 2):
            runs.append(run(exe, data_root, label, number))
        seed_audits[label] = audit_seed(data_root)
    browser_acceptance_path = (
        ROOT / "artifacts" / "v924" / "region_long_capture" / "acceptance.json"
    )
    browser_acceptance = (
        json.loads(browser_acceptance_path.read_text(encoding="utf-8"))
        if browser_acceptance_path.exists()
        else {}
    )
    database_preservation = compare_installed_audits()
    passed = (
        INSTALLER.is_file()
        and DIRECTORY_EXE.is_file()
        and INSTALLED_EXE.is_file()
        and shortcut_exe.resolve() == INSTALLED_EXE.resolve()
        and len(runs) == 6
        and all(row["exit_code"] == 0 for row in runs)
        and all(item["passed"] for item in seed_audits.values())
        and browser_acceptance.get("passed") is True
        and browser_acceptance.get("initial_window_state") == "MAXIMIZED"
        and browser_acceptance.get("capture_window_state") == "MAXIMIZED"
        and database_preservation.get("passed") is True
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "V9.2.4",
        "passed": passed,
        "installer": str(INSTALLER),
        "installer_sha256": sha256(INSTALLER) if INSTALLER.is_file() else "",
        "directory_exe": str(DIRECTORY_EXE),
        "installed_exe": str(INSTALLED_EXE),
        "shortcut_candidates": shortcut_candidates,
        "shortcut": shortcut,
        "runs": runs,
        "seed_audits": seed_audits,
        "browser_acceptance": browser_acceptance,
        "database_preservation": database_preservation,
    }
    (OUT / "acceptance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "passed": passed,
                "runs": runs,
                "shortcut": shortcut,
                "browser": {
                    "initial": browser_acceptance.get("initial_window_state"),
                    "capture": browser_acceptance.get("capture_window_state"),
                },
                "database_preservation": database_preservation,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
