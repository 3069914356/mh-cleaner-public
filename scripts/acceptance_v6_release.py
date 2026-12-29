from __future__ import annotations

import csv
import ctypes
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def running_pids() -> set[int]:
    rows = subprocess.check_output(
        ["tasklist", "/FI", "IMAGENAME eq 梦幻账号成长投资助手.exe", "/FO", "CSV", "/NH"],
        text=True,
        encoding="utf-8",
        errors="ignore",
    ).splitlines()
    result: set[int] = set()
    for values in csv.reader(rows):
        if len(values) > 1 and values[1].isdigit():
            result.add(int(values[1]))
    return result


def find_window(timeout: float = 30.0) -> tuple[int, tuple[int, int, int, int]]:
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
        if "梦幻账号成长投资助手" not in title.value:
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
    raise TimeoutError("未找到正式助手窗口")


def database_integrity(data_root: Path) -> dict[str, str]:
    production = data_root / "production"
    result: dict[str, str] = {}
    for name in DATABASE_FILENAMES.values():
        path = production / name
        if not path.is_file():
            result[name] = "missing"
            continue
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as connection:
            result[name] = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
    return result


def run_smoke(exe: Path, data_root: Path) -> dict[str, object]:
    environment = dict(os.environ)
    environment["MH_ASSISTANT_DATA_ROOT"] = str(data_root)
    started = time.perf_counter()
    completed = subprocess.run(
        [str(exe), "--ui-smoke-test", "--environment", "production"],
        env=environment,
        capture_output=True,
        timeout=90,
    )
    return {
        "exit_code": completed.returncode,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "database_integrity": database_integrity(data_root),
    }


def shortcut_window_acceptance(shortcut: Path, data_root: Path, screenshot: Path) -> dict[str, object]:
    previous = os.environ.get("MH_ASSISTANT_DATA_ROOT")
    before = running_pids()
    try:
        os.environ["MH_ASSISTANT_DATA_ROOT"] = str(data_root)
        started = time.perf_counter()
        os.startfile(str(shortcut))
        hwnd, rect = find_window()
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
        time.sleep(10.0)
        left, top, right, bottom = rect
        image = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        image.save(screenshot)
        elapsed = round(time.perf_counter() - started, 3)
        pids = sorted(running_pids() - before)
    finally:
        if previous is None:
            os.environ.pop("MH_ASSISTANT_DATA_ROOT", None)
        else:
            os.environ["MH_ASSISTANT_DATA_ROOT"] = previous
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    return {
        "elapsed_seconds": elapsed,
        "new_pids": pids,
        "screenshot": str(screenshot),
        "screenshot_size": [image.width, image.height],
        "database_integrity": database_integrity(data_root),
    }


def main() -> int:
    artifact = ROOT / "artifacts" / "v6" / "release_acceptance"
    artifact.mkdir(parents=True, exist_ok=True)
    setup = ROOT / "release" / "installer" / "梦幻账号成长投资助手_Setup_V6.0.exe"
    installed = Path(r"C:\Program Files\梦幻账号成长投资助手\梦幻账号成长投资助手.exe")
    shortcut = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
    smoke_runs = [
        run_smoke(installed, artifact / f"installed_cold_{index}")
        for index in (1, 2)
    ]
    shortcut_result = shortcut_window_acceptance(
        shortcut,
        artifact / "shortcut_data",
        artifact / "formal_shortcut_home.png",
    )
    result = {
        "setup": {
            "path": str(setup),
            "size": setup.stat().st_size,
            "sha256": sha256(setup),
        },
        "installed_exe": str(installed),
        "desktop_shortcut": str(shortcut),
        "installed_cold_starts": smoke_runs,
        "shortcut_start": shortcut_result,
    }
    all_integrity = [
        *[value for row in smoke_runs for value in row["database_integrity"].values()],
        *shortcut_result["database_integrity"].values(),
    ]
    passed = bool(
        setup.is_file()
        and installed.is_file()
        and shortcut.is_file()
        and all(row["exit_code"] == 0 for row in smoke_runs)
        and shortcut_result["new_pids"]
        and all(value == "ok" for value in all_integrity)
    )
    result["pass"] = passed
    output = artifact / "acceptance.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
