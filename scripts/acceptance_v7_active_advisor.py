from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, DataEnvironmentManager, TEST
from mh_growth_assistant.v7_advisor import ProjectHealthService, format_v7_briefing


FORBIDDEN_BOSS_FIELDS = (
    "snapshot_id", "document_id", "damage_stat", "item_level",
    "rune_socket_count", "spell_cultivation", " hp", " mp", " damage",
    " spell_damage", " defense", " spell_defense", " speed", " strength",
    " magic", " constitution", " endurance", " agility",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def database_hashes(root: Path) -> dict[str, str]:
    return {
        key: sha256(root / name)
        for key, name in DATABASE_FILENAMES.items()
        if (root / name).is_file()
    }


def database_integrity(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, name in DATABASE_FILENAMES.items():
        path = root / name
        if not path.is_file():
            result[key] = "missing"
            continue
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            result[key] = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
    return result


def core_counts(root: Path) -> dict[str, int]:
    accounts_path = root / DATABASE_FILENAMES["accounts"]
    with closing(sqlite3.connect(accounts_path)) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }


def copy_backup(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    for name in DATABASE_FILENAMES.values():
        source_path = source / name
        if not source_path.is_file():
            raise FileNotFoundError(f"备份缺少：{source_path}")
        shutil.copy2(source_path, destination / name)


def button_texts(widget) -> set[str]:
    result: set[str] = set()
    for child in widget.winfo_children():
        try:
            if child.winfo_class() in {"TButton", "Button"}:
                result.add(str(child.cget("text")))
        except Exception:
            pass
        result.update(button_texts(child))
    return result


def capture_window(app: AccountGrowthApp, output: Path) -> dict[str, Any]:
    app.update_idletasks()
    app.update()
    left, top = app.winfo_rootx(), app.winfo_rooty()
    width, height = app.winfo_width(), app.winfo_height()
    image = ImageGrab.grab(
        bbox=(left, top, left + width, top + height), all_screens=True
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return {"path": str(output), "size": [image.width, image.height]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument(
        "--artifact", type=Path,
        default=ROOT / "artifacts" / "v7" / "cross_validation.json",
    )
    args = parser.parse_args()
    artifact = args.artifact.resolve()
    artifact.parent.mkdir(parents=True, exist_ok=True)
    formal_root = ROOT / "data" / "production"
    formal_before = database_hashes(formal_root)
    formal_counts_before = core_counts(formal_root)

    sandbox_root = artifact.parent / "real_data_sandbox"
    sandbox_data = sandbox_root / TEST
    copy_backup(args.backup.resolve(), sandbox_data)
    sandbox_counts_before = core_counts(sandbox_data)
    manager = DataEnvironmentManager(sandbox_root)
    manager.ensure_layout(migrate_legacy=False)
    paths = manager.paths_for(TEST)

    os.environ["MH_DISABLE_TRUSTED_FOLDER_AUTO_SYNC"] = "1"
    app = AccountGrowthApp(
        paths.accounts,
        knowledge_database_path=paths.knowledge,
        knowledge_text_dir=sandbox_root / "knowledge_text",
        analysis_database_path=paths.analysis,
        batch_import_database_path=paths.batch_import,
        content_analysis_database_path=paths.content_analysis,
        runtime_database_path=paths.runtime,
        game_rule_database_path=paths.rules,
        watch_root=sandbox_root / "watch",
        data_environment=TEST,
        environment_manager=None,
    )
    project_health = ProjectHealthService(
        ROOT, manager,
        type("BackupHealth", (), {"check": lambda _self, env: {
            "database_integrity_ok": manager.status_check(env)["ok"],
            "database_count": len(manager.status_check(env)["files"]),
            "backup_reminder": "验收沙盒已来自正式备份",
        }})(),
        app.analysis_repository,
    )
    app.project_health_v7_service = project_health
    app.active_operations_v7_service.project_health_service = project_health
    app.geometry("1280x900+30+30")
    app.deiconify()
    started = time.monotonic()
    group_id = int(app.current_group_id or 0)
    if group_id <= 0:
        raise RuntimeError("真实资料副本没有五开组合")
    app._schedule_home_payload(group_id, force=True)
    deadline = time.monotonic() + 30
    while group_id not in app._home_payload_cache and time.monotonic() < deadline:
        app.update()
        time.sleep(0.04)
    if group_id not in app._home_payload_cache:
        raise TimeoutError("V7真实资料首页分析超时")
    elapsed = round(time.monotonic() - started, 3)
    app._refresh_home()
    app.update_idletasks()
    app.update()
    payload = app._home_payload_cache[group_id][1]["v7_advisor"]
    screenshot = capture_window(app, artifact.parent / "v7_real_data_home.png")
    app.home_canvas.yview_moveto(0.31)
    app.update_idletasks()
    app.update()
    # Let Desktop Window Manager paint the scrolled viewport before taking the
    # acceptance image.  Without this short settle time Windows can combine a
    # stale title strip with the new canvas position even though Tk state is
    # already correct.
    time.sleep(0.35)
    app.update_idletasks()
    app.update()
    center_screenshot = capture_window(
        app, artifact.parent / "v7_real_data_operations_center.png"
    )
    buttons = button_texts(app.home_tab)

    briefing_text = format_v7_briefing(payload["daily_briefing"])
    ordinary_checks = {
        "plain_boss_output": not any(key in briefing_text for key in FORBIDDEN_BOSS_FIELDS),
        "three_to_five_actions": 3 <= len(payload["daily_briefing"]["today_actions"]) <= 5,
        "visible_entries": {
            "今日经营汇报", "打开执行计划", "投资模拟", "阶段路线"
        }.issubset(buttons),
        "screenshot_exists": Path(screenshot["path"]).is_file(),
    }
    advisor_checks = {
        "real_accounts_loaded": int(payload["daily_briefing"]["current_status"].get("account_count") or 0) >= 6,
        "stage_present": bool(payload["team_operations"].get("current_stage")),
        "ranked_problems": bool(payload["daily_briefing"].get("top_problems")),
        "investment_abc": [row["code"] for row in payload["investment_simulator"]["options"]] == ["A", "B", "C"],
        "asset_advice_only": "不自动" in payload["asset_decisions"]["action_policy"],
    }
    engineering_checks = {
        "v6_stores_reused": bool(payload["proactive_plans"].get("task_store_reused")),
        "background_completion_seconds": elapsed,
        "background_under_30s": elapsed < 30,
        "model_usage_is_recorded": "usage_statistics" in payload["model_scheduling"],
        "code_insight_read_only": app.code_maintenance_v2_service.inspect("模型路由")["writes_allowed"] is False,
    }
    data_checks = {
        "formal_hashes_unchanged": database_hashes(formal_root) == formal_before,
        "formal_core_counts_unchanged": core_counts(formal_root) == formal_counts_before,
        "sandbox_integrity": database_integrity(sandbox_data),
        "sandbox_core_counts_preserved": core_counts(sandbox_data) == sandbox_counts_before,
        "automatic_trade_disabled": payload["safety"]["automatic_trade"] is False,
        "automatic_knowledge_approval_disabled": payload["safety"]["automatic_knowledge_approval"] is False,
    }
    maintainer_checks = {
        "governance_files_complete": all(payload["project_health"]["governance_files"].values()),
        "schema_26": app.analysis_repository.database_counts().get("ai_error_cases") == 0,
        "v6_rollback_exists": (ROOT / "backup" / "project_versions" / "20260817-184712-V6.0-formal-release").is_dir(),
        "read_only_maintenance": app.code_maintenance_v2_service.inspect("账号事实")["writes_allowed"] is False,
    }
    app.destroy()

    def section_pass(section: dict[str, Any]) -> bool:
        values: list[bool] = []
        for key, value in section.items():
            if key.endswith("seconds"):
                continue
            if key == "sandbox_integrity":
                values.append(bool(value) and all(item == "ok" for item in value.values()))
            else:
                values.append(bool(value))
        return bool(values) and all(values)

    identities = {
        "ordinary_user": {"checks": ordinary_checks},
        "game_advisor": {"checks": advisor_checks},
        "software_engineer": {"checks": engineering_checks},
        "data_safety": {"checks": data_checks},
        "future_maintainer": {"checks": maintainer_checks},
    }
    for row in identities.values():
        row["pass"] = section_pass(row["checks"])
    result = {
        "task": "V7.0主动经营AI顾问多角度交叉验证",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_backup": str(args.backup.resolve()),
        "sandbox_root": str(sandbox_root),
        "real_data_counts": sandbox_counts_before,
        "dashboard_elapsed_seconds": elapsed,
        "screenshot": screenshot,
        "operations_center_screenshot": center_screenshot,
        "identities": identities,
        "pass": all(row["pass"] for row in identities.values()),
    }
    artifact.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
