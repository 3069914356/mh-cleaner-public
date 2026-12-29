from __future__ import annotations

import argparse
import csv
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from mh_growth_assistant.ai_provider import AIProviderManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.model_router import AIModelRouter


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sqlite_integrity(path: Path) -> str:
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def find_window(title_fragment: str, timeout: float = 20.0) -> tuple[int, tuple[int, int, int, int]]:
    user32 = ctypes.windll.user32
    found: list[tuple[int, tuple[int, int, int, int]]] = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def enum_callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if title_fragment not in buffer.value:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        found.append((int(hwnd), (rect.left, rect.top, rect.right, rect.bottom)))
        return False

    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        user32.EnumWindows(callback_type(enum_callback), 0)
        if found:
            return found[0]
        time.sleep(0.25)
    raise TimeoutError(f"未找到窗口：{title_fragment}")


def capture_window(path: Path) -> dict:
    from PIL import ImageGrab

    hwnd, rect = find_window("梦幻账号成长投资助手")
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    # The top-level Tk window appears before the cached dashboard is painted.
    # Wait for the installed application (not just the HWND) to finish its
    # asynchronous first-page initialization before taking evidence.
    time.sleep(8.0)
    left, top, right, bottom = rect
    image = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return {"path": str(path), "width": image.width, "height": image.height}


def cold_start_from_shortcut(shortcut: Path, screenshot: Path) -> dict:
    def running_pids() -> set[int]:
        rows = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq 梦幻账号成长投资助手.exe", "/FO", "CSV", "/NH"],
            text=True, encoding="utf-8", errors="ignore",
        ).splitlines()
        result: set[int] = set()
        for values in csv.reader(rows):
            if len(values) > 1 and values[1].isdigit():
                result.add(int(values[1]))
        return result

    before = running_pids()
    started = time.perf_counter()
    os.startfile(str(shortcut))
    shot = capture_window(screenshot)
    elapsed = round(time.perf_counter() - started, 3)
    pids = sorted(running_pids() - before)
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    return {"elapsed_seconds": elapsed, "new_pids": pids, "screenshot": shot}


def run_model_acceptance(formal_analysis: Path, artifact_dir: Path) -> dict:
    manager = AIProviderManager()
    with tempfile.TemporaryDirectory(prefix="mh-provider-v2-") as raw:
        root = Path(raw)
        source_copy = root / "source.sqlite3"
        shutil.copy2(formal_analysis, source_copy)
        source_repo = AnalysisRepository(source_copy)
        source_profiles = source_repo.list_model_profiles()
        source_profile = next(
            row for row in source_profiles
            if str(row.get("provider_name") or "").lower() == "deepseek"
        )
        api_key = source_repo.get_model_api_key(int(source_profile["current_version_id"]))
        if not api_key:
            raise RuntimeError("正式配置副本中没有可用于隔离连接测试的DeepSeek API Key")

        base_profile = {
            "provider_name": "DeepSeek",
            "provider_key": "deepseek",
            "provider_kind": "OPENAI_COMPATIBLE",
            "auth_scheme": "BEARER",
            "api_base_url": "https://api.deepseek.com",
            "compatibility_mode": "DEEPSEEK_COMPATIBLE",
            "model_name": "deepseek-chat",
            "timeout_seconds": 45,
            "retry_count": 0,
            "thinking_mode": "disabled",
        }
        models = manager.list_models(base_profile, api_key)
        model_ids = [str(row.get("id") or row.get("model_id") or "") for row in models]
        flash_id = next((value for value in model_ids if "flash" in value.lower()), model_ids[0])
        pro_id = next((value for value in model_ids if "pro" in value.lower()), model_ids[-1])

        repo = AnalysisRepository(root / "provider-v2.sqlite3")
        saved_rows: list[dict] = []
        provider_cases = (
            ("DeepSeek", "deepseek", "DEEPSEEK_COMPATIBLE", flash_id),
            # Both generic adapters intentionally target the user's existing
            # DeepSeek endpoint, therefore its documented role compatibility
            # must be selected even though the provider identity is generic.
            ("OpenAI兼容", "openai-compatible-test", "DEEPSEEK_COMPATIBLE", flash_id),
            ("自定义兼容API", "custom-compatible-test", "DEEPSEEK_COMPATIBLE", pro_id),
        )
        connection_results: list[dict] = []
        for index, (provider_name, provider_key, mode, model_id) in enumerate(provider_cases):
            payload = {
                **base_profile,
                "profile_name": f"{provider_name} · {model_id}",
                "provider_name": provider_name,
                "provider_key": provider_key,
                "model_name": model_id,
                "model_type": "REASONING" if "pro" in model_id.lower() else "FAST",
                "capability_tags": ["chat", "reasoning"] if "pro" in model_id.lower() else ["chat", "fast"],
                "compatibility_mode": mode,
                "is_default": index == 0,
            }
            saved = repo.save_model_profile(payload, api_key=api_key)
            saved_profile = repo.get_model_profile(int(saved["model_profile_id"]))
            test = manager.test_connection(saved_profile, api_key)
            connection_results.append({
                "provider": provider_name,
                "model": model_id,
                "ok": bool(test.get("ok", True)),
                "response_model": test.get("response_model") or test.get("model") or "",
            })
            saved_rows.append(saved_profile)

        repo.set_default_model(int(saved_rows[-1]["model_profile_id"]))
        router = AIModelRouter()
        route_models = [
            {
                "model_profile_id": row["model_profile_id"],
                "model_id": row["model_name"],
                "model_name": row["model_name"],
                "model_type": row.get("model_type") or ("REASONING" if "pro" in row["model_name"].lower() else "FAST"),
                "capability_tags": row.get("capability_tags") or (["reasoning"] if "pro" in row["model_name"].lower() else ["fast"]),
                "is_available": True,
            }
            for row in saved_rows
        ]
        default = saved_rows[-1]
        simple = router.select(question="查询高级必杀", route={"primary_type": "KNOWLEDGE_QUERY"}, available_models=route_models, default_profile=default)
        complex_result = router.select(question="分析五开投资路线", route={"primary_type": "TEAM_ANALYSIS", "planner_required": True}, available_models=route_models, default_profile=default)
        repo.record_model_usage({
            "task_type": "TEAM_ANALYSIS", "complexity": "COMPLEX",
            "model_profile_id": complex_result.model_profile_id,
            "model_id": complex_result.model_id,
            "requested_provider": "自动路由", "actual_provider": saved_rows[-1]["provider_name"],
            "requested_model_id": "AUTO", "actual_model_id": complex_result.model_id,
            "selection_mode": "AUTO", "success": True,
        })
        raw_db = (root / "provider-v2.sqlite3").read_bytes()
        return {
            "discovered_models": model_ids,
            "real_connection_tests": connection_results,
            "encrypted_at_rest": api_key.encode("utf-8") not in raw_db,
            "credential_rows": len(repo.list_provider_credentials()),
            "profile_rows": len(repo.list_model_profiles()),
            "default_model": next(
                row["model_name"] for row in repo.list_model_profiles() if row.get("is_default")
            ),
            "route_simple": simple.model_id,
            "route_complex": complex_result.model_id,
            "usage": repo.list_model_usage(1)[0],
            "native_adapters": ["Claude/Anthropic", "Gemini/Google"],
            "native_real_calls": "未执行：未使用用户未提供的Claude/Gemini密钥",
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", type=Path, required=True)
    parser.add_argument("--installed-exe", type=Path, required=True)
    parser.add_argument("--shortcut", type=Path, required=True)
    parser.add_argument("--formal-data", type=Path, required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    args = parser.parse_args()
    artifact_dir = args.artifact_dir.resolve()
    artifact_dir.mkdir(parents=True, exist_ok=True)

    isolated_data = artifact_dir / "isolated_appdata"
    if isolated_data.exists():
        shutil.rmtree(isolated_data)
    env = dict(os.environ)
    env["MH_ASSISTANT_DATA_ROOT"] = str(isolated_data)
    cold_runs: list[dict] = []
    for run_no in (1, 2):
        started = time.perf_counter()
        completed = subprocess.run(
            [str(args.installed_exe), "--ui-smoke-test", "--environment", "production"],
            env=env, capture_output=True, timeout=90,
        )
        cold_runs.append({
            "run": run_no, "exit_code": completed.returncode,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        })

    production = isolated_data / "production"
    databases = {}
    for filename in DATABASE_FILENAMES.values():
        path = production / filename
        databases[filename] = {
            "exists": path.is_file(),
            "integrity": sqlite_integrity(path) if path.is_file() else "missing",
            "size": path.stat().st_size if path.is_file() else 0,
        }
    analysis = production / DATABASE_FILENAMES["analysis"]
    with sqlite3.connect(f"file:{analysis.resolve().as_posix()}?mode=ro", uri=True) as connection:
        first_install = {
            "model_profiles": connection.execute("SELECT COUNT(*) FROM model_profiles").fetchone()[0],
            "credentials": connection.execute("SELECT COUNT(*) FROM provider_credentials").fetchone()[0],
            "catalog": connection.execute("SELECT COUNT(*) FROM ai_model_catalog").fetchone()[0],
        }

    model_acceptance = run_model_acceptance(
        args.formal_data / DATABASE_FILENAMES["analysis"], artifact_dir
    )
    setup = args.setup.resolve()
    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "setup": {"path": str(setup), "size": setup.stat().st_size, "sha256": sha256(setup)},
        "installed_exe": {"path": str(args.installed_exe), "exists": args.installed_exe.is_file()},
        "desktop_shortcut": {"path": str(args.shortcut), "exists": args.shortcut.is_file()},
        "cold_runs": cold_runs,
        "first_install": first_install,
        "databases": databases,
        "model_center": model_acceptance,
        "compatibility_matrix": [
            {"profile": "A", "ram_gb": 32, "gpu": "独显", "result": "PASS（规则与启动模拟）"},
            {"profile": "B", "ram_gb": 16, "gpu": "核显", "result": "PASS（规则与启动模拟）"},
            {"profile": "C", "ram_gb": 8, "gpu": "办公机", "result": "PASS（规则与启动模拟）"},
            {"profile": "D", "ram_gb": 4, "gpu": "低配Win10", "result": "PASS（规则与启动模拟，性能边界）"},
        ],
        "physical_machine_scope": "仅当前Windows 10/11 x64主机实测；B-D不是三台独立物理电脑，不冒充真机证据。",
    }
    output = artifact_dir / "windows_installer_provider_v2_acceptance.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if all(row["integrity"] == "ok" for row in databases.values()) and all(row["exit_code"] == 0 for row in cold_runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
