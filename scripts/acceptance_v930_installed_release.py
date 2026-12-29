from __future__ import annotations

import ctypes
import json
import os
import sqlite3
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.knowledge_repository import KnowledgeRepository


INSTALLED_EXE = Path(r"D:\梦幻西游助手\梦幻账号成长投资助手.exe")
INSTALLED_DATA = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    / "梦幻账号成长投资助手"
    / "data"
    / "production"
)
COLD_ROOT = ROOT / "artifacts" / "v930_installed_cold_start"
OUTPUT = ROOT / "artifacts" / "v930_installed_cold_start.json"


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


def knowledge_state(data_root: Path) -> dict[str, object]:
    knowledge_path = data_root / DATABASE_FILENAMES["knowledge"]
    content_path = data_root / DATABASE_FILENAMES["content_analysis"]
    repository = KnowledgeRepository(
        knowledge_path,
        content_analysis_database_path=content_path,
    )
    with sqlite3.connect(f"file:{knowledge_path.as_posix()}?mode=ro", uri=True) as connection:
        current = int(
            connection.execute(
                "SELECT COUNT(*) FROM personal_documents WHERE is_latest=1"
            ).fetchone()[0]
        )
        sources = int(
            connection.execute("SELECT COUNT(*) FROM personal_document_sources").fetchone()[0]
        )
    return {
        "personal_current": current,
        "source_records": sources,
        "module_counts": repository.personal_module_counts(include_historical=True),
    }


def run_visible_window(environment: dict[str, str]) -> dict[str, object]:
    process = subprocess.Popen(
        [str(INSTALLED_EXE), "--environment", "production"],
        env=environment,
    )
    window_handle = 0
    window_title = ""
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and process.poll() is None:
        window_handle, window_title = find_visible_window(process.pid)
        if window_handle:
            break
        time.sleep(0.2)
    responding = bool(window_handle)
    if window_handle:
        ctypes.windll.user32.PostMessageW(window_handle, 0x0010, 0, 0)
    try:
        process.wait(timeout=12)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    return {
        "launched": bool(window_handle),
        "responding": responding,
        "title": window_title,
        "process_closed_after_check": process.poll() is not None,
    }


def main() -> int:
    if not INSTALLED_EXE.is_file():
        raise FileNotFoundError(INSTALLED_EXE)
    if COLD_ROOT.exists():
        raise RuntimeError(f"隔离冷启动目录已经存在，拒绝覆盖：{COLD_ROOT}")
    COLD_ROOT.mkdir(parents=True)
    cold_environment = os.environ.copy()
    cold_environment["MH_ASSISTANT_DATA_ROOT"] = str(COLD_ROOT)
    cold_runs: list[dict[str, object]] = []
    for number in (1, 2):
        started = time.perf_counter()
        completed = subprocess.run(
            [str(INSTALLED_EXE), "--ui-smoke-test", "--environment", "production"],
            env=cold_environment,
            timeout=120,
            check=False,
        )
        cold_runs.append(
            {
                "run": number,
                "exit_code": completed.returncode,
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )

    actual_started = time.perf_counter()
    actual_completed = subprocess.run(
        [str(INSTALLED_EXE), "--ui-smoke-test", "--environment", "production"],
        timeout=120,
        check=False,
    )
    actual_smoke = {
        "exit_code": actual_completed.returncode,
        "elapsed_seconds": round(time.perf_counter() - actual_started, 3),
    }
    visible_window = run_visible_window(os.environ.copy())
    actual_knowledge = knowledge_state(INSTALLED_DATA)
    cold_knowledge = knowledge_state(COLD_ROOT / "production")
    required_modules = ("EQUIPMENT", "PET", "ACTIVITY", "GUIDE", "MARKET", "STRATEGY")
    checks = {
        "two_cold_starts_succeeded": (
            len(cold_runs) == 2
            and all(int(row["exit_code"]) == 0 for row in cold_runs)
        ),
        "actual_data_smoke_succeeded": int(actual_smoke["exit_code"]) == 0,
        "real_window_opened": visible_window["responding"] is True,
        "version_visible": "V9.3.0" in str(visible_window["title"]),
        "actual_knowledge_synced": (
            int(actual_knowledge["personal_current"]) == 151
            and int(actual_knowledge["source_records"]) == 117
        ),
        "actual_modules_available": all(
            int(actual_knowledge["module_counts"].get(key, 0)) > 0
            for key in required_modules
        ),
        "cold_seed_contains_synced_knowledge": (
            int(cold_knowledge["personal_current"]) == 151
            and all(
                int(cold_knowledge["module_counts"].get(key, 0)) > 0
                for key in required_modules
            )
        ),
    }
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V9.3.0",
        "installed_exe": str(INSTALLED_EXE),
        "isolated_data_root": str(COLD_ROOT),
        "installed_data_root": str(INSTALLED_DATA),
        "cold_runs": cold_runs,
        "actual_data_smoke": actual_smoke,
        "visible_window": visible_window,
        "actual_knowledge": actual_knowledge,
        "cold_seed_knowledge": cold_knowledge,
        "checks": checks,
        "passed": all(checks.values()),
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
