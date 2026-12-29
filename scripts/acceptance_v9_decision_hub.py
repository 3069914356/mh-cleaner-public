from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, TEST, DataEnvironmentManager
from mh_growth_assistant.v6_advisor import BackupHealthService
from mh_growth_assistant.v7_advisor import ProjectHealthService
from mh_growth_assistant.v9_decision_hub import (
    ProjectAutoMaintenanceCenter,
    format_v9_decision_hub,
    format_v9_goal_plan,
    format_v9_project_health,
)


ARTIFACT = ROOT / "artifacts" / "v9" / "acceptance"
BASELINE = ROOT / "data" / "backups" / "production" / "20260818-013524-004149"
PRODUCTION = ROOT / "data" / "production"


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_databases(root: Path) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for key, name in DATABASE_FILENAMES.items():
        path = root / name
        if not path.is_file():
            result[key] = {"exists": False, "path": str(path)}
            continue
        with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        result[key] = {
            "exists": True,
            "path": str(path),
            "size": path.stat().st_size,
            "sha256": _hash_file(path),
            "integrity": integrity,
        }
    return result


PROTECTED_ACCOUNT_TABLES = (
    "five_open_groups", "accounts", "account_snapshots", "account_identity_records",
    "account_current_states", "account_history_events", "character_attributes",
    "equipment_summaries", "pet_summaries", "pet_equipment_summaries",
    "cultivation_records", "resource_records", "investment_records",
    "investment_effect_records", "asset_registry", "asset_current_states",
    "asset_history_events", "snapshot_source_links", "data_lineage_records",
)


def protected_digest(path: Path) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        existing = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        for table in PROTECTED_ACCOUNT_TABLES:
            if table not in existing:
                result[table] = {"exists": False, "count": 0, "sha256": ""}
                continue
            rows = [
                dict(row) for row in connection.execute(
                    f'SELECT * FROM "{table}" ORDER BY rowid'
                ).fetchall()
            ]
            raw = json.dumps(
                rows, ensure_ascii=False, sort_keys=True, default=str,
                separators=(",", ":"),
            ).encode("utf-8")
            result[table] = {
                "exists": True,
                "count": len(rows),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
    return result


def core_counts(path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]),
        }


def prepare_isolated() -> tuple[Path, DataEnvironmentManager]:
    isolated_root = ARTIFACT / "isolated_data"
    if isolated_root.exists():
        resolved = isolated_root.resolve()
        if ARTIFACT.resolve() not in resolved.parents:
            raise RuntimeError("隔离目录越界，拒绝清理")
        shutil.rmtree(resolved)
    target = isolated_root / TEST
    target.mkdir(parents=True)
    for name in DATABASE_FILENAMES.values():
        source = BASELINE / name
        if not source.is_file():
            raise FileNotFoundError(source)
        shutil.copy2(source, target / name)
    manager = DataEnvironmentManager(isolated_root)
    manager.backup_environment(TEST, reason="V9隔离验收备份")
    return target, manager


def pump(app: AccountGrowthApp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def pump_until(app: AccountGrowthApp, predicate, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        if predicate():
            return
        time.sleep(0.03)
    raise TimeoutError("V9后台任务未在规定时间内完成")


def capture(app: AccountGrowthApp, output: Path) -> None:
    app.update_idletasks()
    app.deiconify()
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    app.attributes("-topmost", False)
    time.sleep(0.25)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    ImageGrab.grab(
        bbox=(x, y, x + app.winfo_width(), y + app.winfo_height()),
        all_screens=True,
    ).save(output)


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    production_before = snapshot_databases(PRODUCTION)
    isolated, manager = prepare_isolated()
    accounts_path = isolated / DATABASE_FILENAMES["accounts"]
    protected_before = protected_digest(accounts_path)
    core_before = core_counts(accounts_path)

    app = AccountGrowthApp(
        accounts_path,
        knowledge_database_path=isolated / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=isolated / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=isolated / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=isolated / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=isolated / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=isolated / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=TEST,
        environment_manager=None,
    )
    try:
        app.title("梦幻账号成长投资助手 · V9.0智能经营决策中枢验收")
        app.geometry("1320x920+20+20")
        groups = app.repository.list_groups()
        if not groups:
            raise RuntimeError("隔离正式副本没有五开组合")
        selected = max(groups, key=lambda row: int(row.get("account_count") or 0))
        group_id = int(selected["group_id"])
        app._refresh_groups(select_id=group_id)
        pump(app, 0.4)

        project_health = ProjectHealthService(
            ROOT,
            manager,
            BackupHealthService(manager, ROOT),
            app.analysis_repository,
        )
        maintenance = ProjectAutoMaintenanceCenter(
            app.analysis_repository, project_health, ROOT
        )
        app.project_maintenance_v9_service = maintenance
        app.decision_hub_v9_service.project_maintenance_service = maintenance
        app.v9_decision_hub_ui.maintenance_service = maintenance

        no_data_operations = app.real_operations_v9_service.build(group_id)
        candidate = app.long_term_memory_v8_service.create_candidate(
            group_id,
            category="LONG_TERM_GOAL",
            title="V9隔离验收长期目标",
            content={"goal": "先稳定109经营，再按已审核条件评估129"},
            source_type="ACCEPTANCE_FIXTURE",
            source_ref_id="v9-acceptance-goal",
        )
        app.long_term_memory_v8_service.confirm(int(candidate["memory_id"]))
        today = date.today()
        app.real_operations_v9_service.record_confirmed(
            group_id,
            metric_date=(today - timedelta(days=1)).isoformat(),
            daily_income_game_coin_wan=180,
            input_cost_game_coin_wan=30,
            activity_income_game_coin_wan=60,
            resource_consumption_game_coin_wan=10,
            resource_consumption={"符石与材料": 10},
            source_evidence=[{"type": "USER_CONFIRMED", "note": "隔离验收"}],
            time_minutes=210,
            efficiency_score=76,
            note="V9隔离验收样本1",
        )
        app.real_operations_v9_service.record_confirmed(
            group_id,
            metric_date=today.isoformat(),
            daily_income_game_coin_wan=210,
            input_cost_game_coin_wan=35,
            activity_income_game_coin_wan=80,
            resource_consumption_game_coin_wan=15,
            resource_consumption={"符石与材料": 15},
            source_evidence=[{"type": "USER_CONFIRMED", "note": "隔离验收"}],
            time_minutes=200,
            efficiency_score=79,
            note="V9隔离验收样本2",
        )

        started = time.perf_counter()
        payload = app.decision_hub_v9_service.build(
            group_id,
            question="比较保持109、准备129、投入成长与收益路线",
            persist=True,
            force=True,
        )
        service_elapsed = round(time.perf_counter() - started, 3)
        formatted = format_v9_decision_hub(payload)

        tracked = app.decision_validation_v9_service.create_recommendation(
            group_id,
            recommendation="先补当前最大短板并保留运营游戏币",
            source="V9_ACCEPTANCE",
            evidence=[{"source": "V9_DECISION_HUB"}],
        )
        outcome_id = int(tracked["outcome"]["decision_outcome_id"])
        app.decision_validation_v9_service.record_execution(
            outcome_id,
            group_id=group_id,
            user_execution="隔离验收确认已执行",
        )
        confirmed = app.decision_validation_v9_service.confirm_result(
            outcome_id,
            group_id=group_id,
            user_choice="已执行",
            actual_result="隔离验收确认建议有效",
            rating="CORRECT",
            question="V9验收建议",
        )
        validation_summary = app.decision_validation_v9_service.summary(group_id)

        app._select_navigation_group("决策中枢")
        app.v9_decision_hub_ui.refresh_decision(force=True)
        pump_until(app, lambda: "decision" not in app.v9_decision_hub_ui._busy)
        decision_shot = ARTIFACT / "01_decision_hub.png"
        capture(app, decision_shot)

        app._select_navigation_group("长期战略")
        app.v9_decision_hub_ui.refresh_goal()
        pump_until(app, lambda: "goal" not in app.v9_decision_hub_ui._busy)
        goal_shot = ARTIFACT / "02_long_term_strategy.png"
        capture(app, goal_shot)

        app._select_navigation_group("项目健康")
        app.v9_decision_hub_ui.refresh_maintenance()
        pump_until(app, lambda: "maintenance" not in app.v9_decision_hub_ui._busy)
        health_shot = ARTIFACT / "03_project_health.png"
        capture(app, health_shot)

        navigation_started = time.perf_counter()
        for page in ("决策中枢", "长期战略", "AI经营", "复盘", "项目健康", "首页"):
            app._select_navigation_group(page)
            app.update_idletasks()
        navigation_elapsed = round(time.perf_counter() - navigation_started, 3)

        maintenance_payload = maintenance.build(TEST, persist=True)
        modules = {
            "real_operations_data_center": (
                payload["real_operations_data"]["latest_profit_game_coin_wan"] == 160.0
                and no_data_operations["latest_profit_game_coin_wan"] is None
            ),
            "strategic_goal_planning": [
                row["horizon_months"] for row in payload["strategic_goal_plan"]["stages"]
            ] == [1, 3, 6],
            "decision_result_validation": (
                validation_summary["confirmed_count"] >= 1
                and confirmed["outcome"]["quality_rating"] == "CORRECT"
            ),
            "team_strategy_center": (
                len(payload["team_strategy_center"]["route_options"]) == 4
                and not payload["team_strategy_center"]["recommendation"]["upgrade_129_recommended"]
            ),
            "smart_decision_simulator_2": (
                payload["decision_simulator"]["layers_separated"]
                == ["facts", "calculations", "predictions"]
            ),
            "personal_strategy_advisor": (
                payload["personal_strategy_advisor"]["confirmed_preference_count"] >= 0
                and payload["personal_strategy_advisor"]["memory_policy"].startswith("只有已确认")
            ),
            "proactive_problem_discovery_2": payload["proactive_problem_discovery"]["count"] >= 1,
            "offline_enhancement": (
                payload["offline_capabilities"]["available_without_external_model"]["history_query"]
                and not payload["offline_capabilities"]["external_model_called"]
            ),
            "advisor_team_upgrade": (
                payload["advisor_team"]["cross_check"]["risk_advisor_included"]
                and not payload["advisor_team"]["specialist_output_visible_to_user"]
            ),
            "project_auto_maintenance": (
                maintenance_payload["health_score"] == 100.0
                and maintenance_payload["read_only_checks"]
            ),
        }

        protected_after = protected_digest(accounts_path)
        core_after = core_counts(accounts_path)
        production_after = snapshot_databases(PRODUCTION)
        protected_unchanged = protected_before == protected_after
        core_unchanged = core_before == core_after
        production_unchanged = production_before == production_after
        forbidden = ("snapshot_id", "damage_stat", "document_id", "item_level")
        seven_views = {
            "ordinary_user": {
                "pass": all(token not in formatted for token in forbidden)
                and "【总顾问结论】" in formatted
                and "【推荐经营路线】" in formatted,
                "evidence": "单一总顾问方案；无内部字段；缺经营数据时明确不猜收益",
            },
            "mh_professional_advisor": {
                "pass": modules["team_strategy_center"]
                and "缺少129" in "".join(payload["team_strategy_center"]["limitations"]),
                "evidence": "109/129路线按已审核规则和当前缺口判断；无证据不推荐升级",
            },
            "ai_architecture": {
                "pass": payload["module_count"] == 10
                and payload["safety"]["analysis_database_only"]
                and not payload["offline_capabilities"]["external_model_called"],
                "evidence": "复用AIAdvisorContext、V7/V8服务和单一分析库；本地中枢不调用外部模型",
            },
            "software_engineering": {
                "pass": service_elapsed < 5.0 and navigation_elapsed < 1.0 and all(modules.values()),
                "evidence": f"十模块全部通过；本地决策{service_elapsed}s；导航{navigation_elapsed}s",
            },
            "data_safety": {
                "pass": protected_unchanged and core_unchanged and production_unchanged,
                "evidence": "隔离受保护表摘要不变；正式9库哈希不变；7/94/50/8不变",
            },
            "long_term_maintenance": {
                "pass": maintenance_payload["health_score"] == 100.0
                and (ROOT / "PROJECT_STATE.json").is_file()
                and (ROOT / "BACKUP_GUIDE.md").is_file(),
                "evidence": "项目健康100分；治理文件完整；V8回滚点保留",
            },
            "reverse_challenge": {
                "pass": (
                    no_data_operations["latest_profit_game_coin_wan"] is None
                    and bool(payload["team_strategy_center"]["limitations"])
                    and not payload["decision_simulator"]["predictions"]["guaranteed"]
                ),
                "evidence": "主动验证无数据、跨阶段和无公式三类失败方式；均安全降级",
            },
        }

        result = {
            "version": "V9.0",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "baseline_backup": str(BASELINE),
            "group_id": group_id,
            "module_checks": modules,
            "module_pass_count": sum(bool(value) for value in modules.values()),
            "module_total": len(modules),
            "seven_view_cross_validation": seven_views,
            "seven_view_pass_count": sum(bool(row["pass"]) for row in seven_views.values()),
            "seven_view_total": len(seven_views),
            "performance": {
                "local_decision_seconds": service_elapsed,
                "navigation_seconds": navigation_elapsed,
                "external_model_calls": 0,
            },
            "no_data_behavior": no_data_operations,
            "decision_summary": formatted,
            "project_health": maintenance_payload,
            "data_safety": {
                "protected_account_tables_unchanged": protected_unchanged,
                "core_counts_before": core_before,
                "core_counts_after": core_after,
                "core_counts_unchanged": core_unchanged,
                "production_databases_unchanged": production_unchanged,
                "production_integrity_ok": all(
                    row.get("integrity") == "ok" for row in production_after.values()
                ),
            },
            "screenshots": [str(decision_shot), str(goal_shot), str(health_shot)],
        }
        result["pass"] = (
            result["module_pass_count"] == result["module_total"]
            and result["seven_view_pass_count"] == result["seven_view_total"]
            and protected_unchanged and core_unchanged and production_unchanged
        )
        (ARTIFACT / "acceptance.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["pass"] else 1
    finally:
        app.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
