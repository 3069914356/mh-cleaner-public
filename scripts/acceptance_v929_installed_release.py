from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALLED_EXE = Path(r"D:\梦幻西游助手\梦幻账号成长投资助手.exe")
COLD_ROOT = ROOT / "artifacts" / "v929_installed_cold_start"
OUTPUT = ROOT / "artifacts" / "v929_installed_cold_start.json"


def find_visible_window(process_id: int) -> tuple[int, str]:
    user32 = ctypes.windll.user32
    matches: list[tuple[int, str]] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def callback(hwnd, _lparam):
        found_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(found_pid))
        if found_pid.value == process_id and user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                matches.append((int(hwnd), buffer.value))
        return True

    user32.EnumWindows(callback, 0)
    return matches[0] if matches else (0, "")


def main() -> int:
    if not INSTALLED_EXE.is_file():
        raise FileNotFoundError(INSTALLED_EXE)
    if COLD_ROOT.exists():
        raise RuntimeError(f"隔离冷启动目录已经存在，拒绝覆盖：{COLD_ROOT}")
    COLD_ROOT.mkdir(parents=True)
    environment = os.environ.copy()
    environment["MH_ASSISTANT_DATA_ROOT"] = str(COLD_ROOT)
    runs: list[dict[str, object]] = []
    for number in (1, 2):
        started = time.perf_counter()
        completed = subprocess.run(
            [str(INSTALLED_EXE), "--ui-smoke-test", "--environment", "production"],
            env=environment,
            timeout=90,
            check=False,
        )
        runs.append(
            {
                "run": number,
                "exit_code": completed.returncode,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )

    process = subprocess.Popen(
        [str(INSTALLED_EXE), "--environment", "production"],
        env=environment,
    )
    window_handle = 0
    window_title = ""
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        window_handle, window_title = find_visible_window(process.pid)
        if window_handle:
            break
        time.sleep(0.2)
    responding = bool(window_handle)
    if window_handle:
        ctypes.windll.user32.PostMessageW(window_handle, 0x0010, 0, 0)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    passed = (
        len(runs) == 2
        and all(int(row["exit_code"]) == 0 for row in runs)
        and responding
        and "V9.2.9" in window_title
    )
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.2.9",
        "installed_exe": str(INSTALLED_EXE),
        "isolated_data_root": str(COLD_ROOT),
        "runs": runs,
        "visible_window": {
            "launched": bool(window_handle),
            "responding": responding,
            "title": window_title,
            "process_closed_after_check": process.poll() is not None,
        },
        "passed": passed,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
