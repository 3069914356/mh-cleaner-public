from __future__ import annotations

import argparse
import csv
import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES


APP_NAME = "梦幻账号成长投资助手"
FORMAL_BACKUP = ROOT / "data" / "backups" / "production" / "20260817-233035-733331"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_backup(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    for name in DATABASE_FILENAMES.values():
        source_path = source / name
        if not source_path.is_file():
            raise FileNotFoundError(f"正式备份缺少数据库：{source_path}")
        shutil.copy2(source_path, destination / name)


def database_integrity(data_root: Path) -> dict[str, str]:
    production = data_root / "production"
    result: dict[str, str] = {}
    for key, name in DATABASE_FILENAMES.items():
        path = production / name
        if not path.is_file():
            result[key] = "missing"
            continue
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            result[key] = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
    return result


def core_counts(production: Path) -> dict[str, int]:
    path = production / DATABASE_FILENAMES["accounts"]
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }


def running_pids() -> set[int]:
    rows = subprocess.check_output(
        ["tasklist", "/FI", f"IMAGENAME eq {APP_NAME}.exe", "/FO", "CSV", "/NH"],
        text=True,
        encoding="utf-8",
        errors="ignore",
    ).splitlines()
    result: set[int] = set()
    for values in csv.reader(rows):
        if len(values) > 1 and values[1].isdigit():
            result.add(int(values[1]))
    return result


def find_window(timeout: float = 45.0) -> tuple[int, tuple[int, int, int, int]]:
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    found: list[tuple[int, tuple[int, int, int, int]]] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if APP_NAME not in title.value:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        found.append((int(hwnd), (rect.left, rect.top, rect.right, rect.bottom)))
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found.clear()
        user32.EnumWindows(callback_type(callback), 0)
        if found:
            return found[0]
        time.sleep(0.25)
    raise TimeoutError("未找到正式安装版窗口")


def run_smoke(exe: Path, data_root: Path) -> dict[str, object]:
    environment = dict(os.environ)
    environment["MH_ASSISTANT_DATA_ROOT"] = str(data_root)
    environment["MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC"] = "1"
    started = time.perf_counter()
    completed = subprocess.run(
        [str(exe), "--ui-smoke-test", "--environment", "production"],
        env=environment,
        capture_output=True,
        timeout=120,
    )
    return {
        "exit_code": completed.returncode,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "database_integrity": database_integrity(data_root),
    }


def shortcut_target(shortcut: Path) -> str:
    escaped = str(shortcut).replace("'", "''")
    command = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('"
        + escaped
        + "'); [Console]::OutputEncoding=[Text.Encoding]::UTF8; $s.TargetPath"
    )
    return subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", command],
        text=True,
        encoding="utf-8",
        errors="replace",
    ).strip()


def shortcut_window_acceptance(
    shortcut: Path, data_root: Path, screenshot: Path
) -> dict[str, object]:
    production = data_root / "production"
    copy_backup(FORMAL_BACKUP, production)
    before_counts = core_counts(production)
    previous_root = os.environ.get("MH_ASSISTANT_DATA_ROOT")
    previous_sync = os.environ.get("MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC")
    before = running_pids()
    new_pids: list[int] = []
    started = time.perf_counter()
    try:
        os.environ["MH_ASSISTANT_DATA_ROOT"] = str(data_root)
        os.environ["MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC"] = "1"
        os.startfile(str(shortcut))
        hwnd, _rect = find_window()
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)
        # Windows may deny SetForegroundWindow to a background test process.
        # Briefly raise the real app window to top-most so the evidence image
        # cannot accidentally capture another application covering it.
        user32.SetWindowPos(hwnd, -1, 80, 40, 1280, 900, 0x0040)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        time.sleep(10.0)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        image = ImageGrab.grab(
            bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True
        )
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        image.save(screenshot)
        user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        elapsed = round(time.perf_counter() - started, 3)
        new_pids = sorted(running_pids() - before)
    finally:
        if previous_root is None:
            os.environ.pop("MH_ASSISTANT_DATA_ROOT", None)
        else:
            os.environ["MH_ASSISTANT_DATA_ROOT"] = previous_root
        if previous_sync is None:
            os.environ.pop("MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC", None)
        else:
            os.environ["MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC"] = previous_sync
    for pid in new_pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    time.sleep(0.5)
    return {
        "elapsed_seconds": elapsed,
        "new_pids": new_pids,
        "screenshot": str(screenshot),
        "screenshot_size": [image.width, image.height],
        "database_integrity": database_integrity(data_root),
        "core_counts_before": before_counts,
        "core_counts_after": core_counts(production),
    }


def all_ok(rows: list[dict[str, object]]) -> bool:
    return all(
        int(row["exit_code"]) == 0
        and all(value == "ok" for value in dict(row["database_integrity"]).values())
        for row in rows
    )


def main() -> int:
    global FORMAL_BACKUP
    parser = argparse.ArgumentParser(description="正式安装版、冷启动与桌面入口验收")
    parser.add_argument("--version", default="V7.0")
    parser.add_argument("--artifact-version", default="v7")
    parser.add_argument("--formal-backup", type=Path, default=FORMAL_BACKUP)
    args = parser.parse_args()
    FORMAL_BACKUP = args.formal_backup.resolve()
    artifact = ROOT / "artifacts" / args.artifact_version / "release_acceptance"
    artifact.mkdir(parents=True, exist_ok=True)
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    setup = ROOT / "release" / "installer" / f"{APP_NAME}_Setup_{args.version}.exe"
    release_exe = ROOT / "release" / APP_NAME / f"{APP_NAME}.exe"
    installed = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
    shortcut = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")

    release_runs = [
        run_smoke(release_exe, artifact / run_id / f"release_cold_{index}")
        for index in (1, 2)
    ]
    installed_runs = [
        run_smoke(installed, artifact / run_id / f"installed_cold_{index}")
        for index in (1, 2)
    ]
    shortcut_result = shortcut_window_acceptance(
        shortcut,
        artifact / run_id / "shortcut_data",
        artifact / "formal_shortcut_home.png",
    )
    target = shortcut_target(shortcut)
    result = {
        "task": f"{args.version}正式安装版与桌面入口验收",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "setup": {
            "path": str(setup),
            "size": setup.stat().st_size,
            "sha256": sha256(setup),
        },
        "release_exe": str(release_exe),
        "installed_exe": str(installed),
        "desktop_shortcut": str(shortcut),
        "desktop_shortcut_target": target,
        "release_cold_starts": release_runs,
        "installed_cold_starts": installed_runs,
        "shortcut_start": shortcut_result,
    }
    result["pass"] = bool(
        setup.is_file()
        and release_exe.is_file()
        and installed.is_file()
        and shortcut.is_file()
        and Path(target).resolve() == installed.resolve()
        and all_ok(release_runs)
        and all_ok(installed_runs)
        and shortcut_result["new_pids"]
        and all(value == "ok" for value in shortcut_result["database_integrity"].values())
        and shortcut_result["core_counts_before"] == shortcut_result["core_counts_after"]
    )
    output = artifact / "acceptance.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
