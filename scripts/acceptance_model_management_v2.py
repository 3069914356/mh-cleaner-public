from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from typing import Any

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.ai_provider import AIProviderManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, PRODUCTION
from mh_growth_assistant.model_router import AIModelRouter, infer_model_metadata
from mh_growth_assistant.third_stage_ui import ThirdStageUI

from acceptance_v51_final_user_v7 import (
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    _database_audit,
)


def clone_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(target) as target_connection:
            source_connection.backup(target_connection)


def pump(app: AccountGrowthApp, seconds: float = 0.3) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def capture(app: AccountGrowthApp, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    app.update_idletasks()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.2)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()),
        all_screens=True,
    ).save(output)


def provider_row(source: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    model_id = str(source.get("model_id") or "")
    return {
        **infer_model_metadata(model_id),
        **dict(source),
        "provider_key": profile["provider_key"],
        "provider_name": profile["provider_name"],
        "provider_kind": profile["provider_kind"],
        "auth_scheme": profile["auth_scheme"],
        "api_base_url": profile["api_base_url"],
        "pending_discovery": True,
    }


def test_real_model_flow(artifact_root: Path) -> dict[str, Any]:
    formal_repo = AnalysisRepository(
        DEVELOPMENT_PRODUCTION / DATABASE_FILENAMES["analysis"]
    )
    profile = next(
        row for row in formal_repo.list_model_profiles()
        if str(row.get("provider_key") or "").casefold() == "deepseek"
    )
    api_key = formal_repo.get_model_api_key(int(profile["current_version_id"]))
    manager = AIProviderManager()
    discovered = manager.list_models(profile, api_key)
    model_ids = [str(row.get("model_id") or "") for row in discovered]
    flash_id = next((item for item in model_ids if "flash" in item.casefold()), "")
    pro_id = next((item for item in model_ids if "pro" in item.casefold()), "")
    if not flash_id or not pro_id:
        raise RuntimeError(f"DeepSeek API未同时返回Flash/PRO：{model_ids}")

    isolated_repo = AnalysisRepository(artifact_root / "isolated_model_center.sqlite3")
    rows = [provider_row(row, profile) for row in discovered]
    selected = next(row for row in rows if row["model_id"] == pro_id)
    values = ThirdStageUI._catalog_model_form_values(selected)
    payload = {
        **values,
        "provider_key": profile["provider_key"],
        "provider_name": profile["provider_name"],
        "provider_kind": profile["provider_kind"],
        "auth_scheme": profile["auth_scheme"],
        "api_base_url": profile["api_base_url"],
        "is_default": True,
    }
    saved = isolated_repo.save_model_profile(payload, api_key=api_key)
    isolated_repo.save_available_models(saved["model_profile_id"], rows)
    saved_profile = isolated_repo.get_model_profile(saved["model_profile_id"])
    available = isolated_repo.list_available_models()
    router = AIModelRouter()
    simple = router.select(
        question="查询高级必杀技能效果",
        route={"primary_type": "KNOWLEDGE_QUERY"},
        available_models=available,
        default_profile=saved_profile,
    )
    complex_result = router.select(
        question="分析我的五开投资路线",
        route={"primary_type": "TEAM_ANALYSIS", "planner_required": True},
        available_models=available,
        default_profile=saved_profile,
    )

    real_calls = []
    for label, selection in (("简单问题", simple), ("复杂问题", complex_result)):
        call_profile = dict(saved_profile)
        call_profile["model_name"] = selection.model_id
        started = time.perf_counter()
        result = manager.test_connection(call_profile, api_key)
        real_calls.append(
            {
                "task": label,
                "requested_model": selection.model_id,
                "actual_model": str(result.get("response_model") or ""),
                "ok": bool(result.get("ok", True)),
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            }
        )
    raw = isolated_repo.database_path.read_bytes()
    return {
        "discovered_model_ids": model_ids,
        "flash_id": flash_id,
        "pro_id": pro_id,
        "selected_and_saved": saved_profile["model_name"],
        "catalog_count": len(available),
        "api_key_encrypted_at_rest": api_key.encode("utf-8") not in raw,
        "route_simple": simple.model_id,
        "route_complex": complex_result.model_id,
        "real_calls": real_calls,
        "provider_credential_count": len(isolated_repo.list_provider_credentials()),
    }


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"model_management_v2_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    screenshot = artifact_root / "screenshots" / "model_management_v2.png"
    artifact_root.mkdir(parents=True, exist_ok=True)

    formal_before = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    if not all(item["all_integrity_ok"] for item in formal_before.values()):
        raise RuntimeError("正式9库完整性检查失败，停止验收")
    for file_name in DATABASE_FILENAMES.values():
        clone_database(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    real_flow = test_real_model_flow(artifact_root)
    app = AccountGrowthApp(
        clone_root / DATABASE_FILENAMES["accounts"],
        knowledge_database_path=clone_root / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=clone_root / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=clone_root / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=clone_root / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=clone_root / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=clone_root / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=PRODUCTION,
        environment_manager=None,
    )
    ui = app.third_stage_ui
    try:
        app._start_trusted_folder_sync = lambda *, auto=False: None
        app.title("梦幻账号成长投资助手 · 模型管理中心V2验收")
        app.geometry("1440x900+20+20")
        app.notebook.select(ui.model_tab)
        pump(app, 0.8)
        profile = next(
            row for row in ui.analysis_repository.list_model_profiles()
            if str(row.get("provider_key") or "").casefold() == "deepseek"
        )
        ui.provider_choice_var.set("DeepSeek")
        ui._on_provider_choice()
        rows = [
            provider_row({"model_id": model_id, "model_name": model_id}, profile)
            for model_id in (real_flow["flash_id"], real_flow["pro_id"])
        ]
        ui.pending_model_catalog_rows = rows
        ui._refresh_model_catalog()
        pro_iid = next(
            iid for iid, row in ui.model_catalog_rows.items()
            if row["model_id"] == real_flow["pro_id"]
        )
        ui.model_catalog_tree.selection_set(pro_iid)
        ui.model_catalog_tree.focus(pro_iid)
        ui._on_model_catalog_select()
        pump(app, 0.4)
        capture(app, screenshot)
        ui_result = {
            "provider_readonly": str(ui.provider_choice_combo.cget("state")) == "readonly",
            "model_name_readonly": str(ui.model_name_entry.cget("state")) == "readonly",
            "read_button": ui.model_catalog_button.cget("text"),
            "save_button": ui.model_save_button.cget("text"),
            "default_button": ui.model_default_button.cget("text"),
            "catalog_columns": list(ui.model_catalog_tree.cget("columns")),
            "selected_model": ui.model_vars["model_name"].get(),
            "selected_reasoning": ui.model_vars["reasoning_effort"].get(),
            "selected_summary": ui.model_selected_summary_var.get(),
            "window_size": f"{app.winfo_width()}x{app.winfo_height()}",
            "screenshot": str(screenshot),
        }
    finally:
        app.destroy()

    formal_after = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    formal_unchanged = formal_before == formal_after
    checks = {
        "deepseek_flash_and_pro_discovered": bool(
            real_flow["flash_id"] and real_flow["pro_id"]
        ),
        "pro_selected_and_saved": real_flow["selected_and_saved"] == real_flow["pro_id"],
        "simple_routes_flash": real_flow["route_simple"] == real_flow["flash_id"],
        "complex_routes_pro": real_flow["route_complex"] == real_flow["pro_id"],
        "real_calls_succeeded": all(item["ok"] for item in real_flow["real_calls"]),
        "api_key_encrypted": real_flow["api_key_encrypted_at_rest"],
        "single_click_auto_fill": (
            ui_result["selected_model"] == real_flow["pro_id"]
            and ui_result["selected_reasoning"] == "high"
        ),
        "button_text_complete": (
            ui_result["read_button"] == "3. 读取可用模型"
            and ui_result["save_button"] == "保存选中模型"
            and ui_result["default_button"] == "设为默认模型"
        ),
        "formal_databases_unchanged": formal_unchanged,
    }
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "MODEL_MANAGEMENT_CENTER_V2",
        "scope": "模型管理交互、API模型选择、自动参数与路由；正式数据库只读",
        "checks": checks,
        "real_flow": real_flow,
        "ui": ui_result,
        "formal_before": formal_before,
        "formal_after": formal_after,
        "pass": all(checks.values()),
    }
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "artifacts" / "model_management_v2_latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"pass": payload["pass"], "checks": checks}, ensure_ascii=False))
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
