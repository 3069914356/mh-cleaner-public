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
ACCEPTANCE_VERSION = os.environ.get("MH_ACCEPTANCE_VERSION", "v921")
PRODUCT_VERSION = os.environ.get("MH_PRODUCT_VERSION", "V9.2.1")
INSTALLER_VERSION = os.environ.get("MH_INSTALLER_VERSION", "9.2.1")
OUT = ROOT / "artifacts" / ACCEPTANCE_VERSION / "release_acceptance"
DIRECTORY_EXE = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
DIRECTORY_BROWSER = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻助手WebView2.exe"
INSTALLED_EXE = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
INSTALLED_BROWSER = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻助手WebView2.exe")
USER_SHORTCUT = Path.home() / "Desktop" / "梦幻账号成长投资助手.lnk"
PUBLIC_SHORTCUT = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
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


def run_app(exe: Path, data_root: Path, label: str, number: int) -> dict:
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
        "stderr_tail": result.stderr.decode("utf-8", errors="replace")[-800:],
    }


def runtime_check(exe: Path, label: str) -> dict:
    result_path = OUT / f"{label}_runtime.json"
    started = time.perf_counter()
    result = subprocess.run(
        [str(exe), "--runtime-check", "--result-file", str(result_path)],
        capture_output=True,
        timeout=60,
    )
    payload = {}
    if result_path.is_file():
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    return {
        "label": label,
        "exit_code": result.returncode,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "payload": payload,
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
            uri = f"file:{path.resolve().as_posix()}?mode=ro"
            with sqlite3.connect(uri, uri=True) as connection:
                integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        rows.append({"name": name, "exists": path.is_file(), "integrity": integrity})
    return {
        "database_count": len(rows),
        "rows": rows,
        "passed": all(row["exists"] and row["integrity"] == "ok" for row in rows),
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
    runs: list[dict] = []
    seed_audits: dict[str, dict] = {}
    for exe, data_root, label in targets:
        if not exe.is_file():
            runs.append({"label": label, "run": 0, "exit_code": -1, "elapsed_seconds": 0})
            continue
        for number in (1, 2):
            runs.append(run_app(exe, data_root, label, number))
        seed_audits[label] = audit_seed(data_root)

    browser_checks = []
    for exe, label in ((DIRECTORY_BROWSER, "directory_browser"), (INSTALLED_BROWSER, "installed_browser")):
        if exe.is_file():
            browser_checks.append(runtime_check(exe, label))
        else:
            browser_checks.append({"label": label, "exit_code": -1, "payload": {}})

    installer = ROOT / "release" / "installer" / f"梦幻账号成长投资助手_Setup_V{INSTALLER_VERSION}.exe"
    passed = (
        installer.is_file()
        and DIRECTORY_EXE.is_file()
        and INSTALLED_EXE.is_file()
        and shortcut_exe.resolve() == INSTALLED_EXE.resolve()
        and len(runs) == 6
        and all(row["exit_code"] == 0 for row in runs)
        and all(item["passed"] for item in seed_audits.values())
        and len(browser_checks) == 2
        and all(row["exit_code"] == 0 for row in browser_checks)
    )
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": PRODUCT_VERSION,
        "passed": passed,
        "installer": str(installer),
        "installer_sha256": sha256(installer) if installer.is_file() else "",
        "directory_exe": str(DIRECTORY_EXE),
        "installed_exe": str(INSTALLED_EXE),
        "shortcut_candidates": shortcut_candidates,
        "shortcut": shortcut,
        "runs": runs,
        "browser_checks": browser_checks,
        "seed_audits": seed_audits,
    }
    (OUT / "acceptance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"passed": passed, "runs": runs, "browser_checks": browser_checks}, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
