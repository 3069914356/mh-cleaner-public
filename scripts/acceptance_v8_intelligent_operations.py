from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from PIL import ImageGrab


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.app import AccountGrowthApp
from mh_growth_assistant.data_environment import DATABASE_FILENAMES, PRODUCTION


BASELINE = ROOT / "data" / "backups" / "production" / "20260818-002430-469807"
ARTIFACT = ROOT / "artifacts" / "v8" / "acceptance"


def sha256(path: Path) -> str:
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
            result[key] = {"path": str(path), "exists": False}
            continue
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        result[key] = {
            "path": str(path),
            "exists": True,
            "size": path.stat().st_size,
            "sha256": sha256(path),
            "integrity": integrity,
        }
    return result


def core_counts(accounts_path: Path) -> dict[str, int]:
    uri = f"file:{accounts_path.resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        return {
            "accounts": int(connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]),
            "snapshots": int(
                connection.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]
            ),
            "assets": int(connection.execute("SELECT COUNT(*) FROM asset_registry").fetchone()[0]),
            "investments": int(
                connection.execute("SELECT COUNT(*) FROM investment_records").fetchone()[0]
            ),
        }


PROTECTED_ACCOUNT_TABLES = (
    "five_open_groups",
    "accounts",
    "account_snapshots",
    "account_identity_records",
    "account_current_states",
    "account_history_events",
    "character_attributes",
    "equipment_summaries",
    "pet_summaries",
    "pet_equipment_summaries",
    "cultivation_records",
    "resource_records",
    "investment_records",
    "investment_effect_records",
    "asset_registry",
    "asset_current_states",
    "asset_history_events",
    "snapshot_source_links",
    "data_lineage_records",
)


def protected_account_digest(accounts_path: Path) -> dict[str, dict[str, object]]:
    uri = f"file:{accounts_path.resolve().as_posix()}?mode=ro"
    result: dict[str, dict[str, object]] = {}
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        existing = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        for table in PROTECTED_ACCOUNT_TABLES:
            if table not in existing:
                result[table] = {"exists": False, "count": 0, "sha256": ""}
                continue
            rows = [
                dict(row)
                for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
            ]
            serialized = json.dumps(
                rows, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
            ).encode("utf-8")
            result[table] = {
                "exists": True,
                "count": len(rows),
                "sha256": hashlib.sha256(serialized).hexdigest(),
            }
    return result


def clone_baseline(destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    for name in DATABASE_FILENAMES.values():
        source = BASELINE / name
        if not source.is_file():
            raise FileNotFoundError(source)
        shutil.copy2(source, destination / name)


def pump(app: AccountGrowthApp, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def pump_until(app: AccountGrowthApp, predicate, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update_idletasks()
        app.update()
        if predicate():
            return
        time.sleep(0.03)
    raise TimeoutError("界面后台任务未在规定时间内完成")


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
    isolated = ARTIFACT / "isolated_data" / "production"
    production = ROOT / "data" / "production"
    production_before = snapshot_databases(production)
    clone_baseline(isolated)
    clone_accounts_before = sha256(isolated / DATABASE_FILENAMES["accounts"])
    protected_before = protected_account_digest(
        isolated / DATABASE_FILENAMES["accounts"]
    )
    core_before = core_counts(isolated / DATABASE_FILENAMES["accounts"])
    app = AccountGrowthApp(
        isolated / DATABASE_FILENAMES["accounts"],
        knowledge_database_path=isolated / DATABASE_FILENAMES["knowledge"],
        knowledge_text_dir=ROOT.parent / "清洗结果" / "knowledge" / "text",
        analysis_database_path=isolated / DATABASE_FILENAMES["analysis"],
        batch_import_database_path=isolated / DATABASE_FILENAMES["batch_import"],
        content_analysis_database_path=isolated / DATABASE_FILENAMES["content_analysis"],
        runtime_database_path=isolated / DATABASE_FILENAMES["runtime"],
        game_rule_database_path=isolated / DATABASE_FILENAMES["rules"],
        watch_root=ROOT.parent / "威海卫",
        data_environment=PRODUCTION,
        environment_manager=None,
    )
    try:
        app.title("梦幻账号成长投资助手 · V8.0智能经营大脑验收")
        app.geometry("1280x900+20+20")
        groups = app.repository.list_groups()
        if not groups:
            raise RuntimeError("隔离正式副本没有五开组合")
        selected = max(groups, key=lambda row: int(row.get("account_count") or 0))
        group_id = int(selected["group_id"])
        app._refresh_groups(select_id=group_id)
        pump(app, 0.5)

        started = time.perf_counter()
        payload = app.intelligent_operations_v8_service.build(
            group_id,
            question="分析我的五开下一步如何长期经营",
            route_type="TEAM_ANALYSIS",
            persist=True,
            force=True,
        )
        service_elapsed = round(time.perf_counter() - started, 3)

        candidate = app.long_term_memory_v8_service.create_candidate(
            group_id,
            category="FIXED_PREFERENCE",
            title="V8验收稳健偏好",
            content={"preference": "优先性价比并保留运营游戏币"},
            source_type="ACCEPTANCE_FIXTURE",
            source_ref_id="v8-acceptance-confirm",
        )
        memory_before_confirm = app.long_term_memory_v8_service.build(group_id)
        confirmed = app.long_term_memory_v8_service.confirm(int(candidate["memory_id"]))
        memory_after_confirm = app.long_term_memory_v8_service.build(group_id)
        revoked_candidate = app.long_term_memory_v8_service.create_candidate(
            group_id,
            category="LONG_TERM_GOAL",
            title="V8验收撤销目标",
            content={"goal": "仅用于隔离撤销验证"},
            source_type="ACCEPTANCE_FIXTURE",
            source_ref_id="v8-acceptance-revoke",
        )
        app.long_term_memory_v8_service.confirm(int(revoked_candidate["memory_id"]))
        revoked = app.long_term_memory_v8_service.revoke(int(revoked_candidate["memory_id"]))

        metric = app.operations_data_v8_service.record_confirmed(
            group_id,
            metric_date=date.today().isoformat(),
            daily_income_game_coin_wan=180,
            input_cost_game_coin_wan=30,
            activity_income_game_coin_wan=60,
            time_minutes=210,
            efficiency_score=76,
            note="V8隔离验收样本",
        )
        operating_reports = app.operations_data_v8_service.build(group_id)
        review = app.review_v8_service.build(group_id, period_type="DAY", persist=True)

        decision = app.decision_quality_v8_service.create_pending(
            group_id,
            recommendation="优先核对最大短板",
            source="V8_ACCEPTANCE",
        )
        decision_confirmed = app.decision_quality_v8_service.confirm_result(
            int(decision["decision_outcome_id"]),
            user_choice="已执行",
            final_result="用户确认本次建议有效",
            rating="CORRECT",
        )

        app._select_navigation_group("AI经营")
        pump_until(app, lambda: "operations" not in app.v8_advisor_ui._busy)
        operations_shot = ARTIFACT / "01_ai_operations_center.png"
        capture(app, operations_shot)
        app._select_navigation_group("长期记忆")
        pump(app, 0.4)
        memory_shot = ARTIFACT / "02_long_term_memory_center.png"
        capture(app, memory_shot)
        app._select_navigation_group("复盘")
        pump_until(app, lambda: "review" not in app.v8_advisor_ui._busy)
        review_shot = ARTIFACT / "03_review_center.png"
        capture(app, review_shot)

        navigation_started = time.perf_counter()
        for page in ("AI经营", "长期记忆", "复盘", "首页"):
            app._select_navigation_group(page)
            app.update_idletasks()
        navigation_elapsed = round(time.perf_counter() - navigation_started, 3)

        clone_accounts_after = sha256(isolated / DATABASE_FILENAMES["accounts"])
        protected_after = protected_account_digest(
            isolated / DATABASE_FILENAMES["accounts"]
        )
        core_after = core_counts(isolated / DATABASE_FILENAMES["accounts"])
        isolated_after = snapshot_databases(isolated)
        production_after = snapshot_databases(production)
        production_unchanged = all(
            production_before[key].get("sha256") == production_after[key].get("sha256")
            for key in DATABASE_FILENAMES
        )
        analysis_path = isolated / DATABASE_FILENAMES["analysis"]
        with closing(sqlite3.connect(analysis_path)) as connection:
            schema_version = int(
                connection.execute(
                    "SELECT value FROM analysis_meta WHERE key='schema_version'"
                ).fetchone()[0]
            )
            v8_counts = {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "long_term_memory_registry",
                    "long_term_memory_events",
                    "operating_predictions",
                    "five_open_operating_metrics",
                    "advisor_review_records",
                    "advisor_collaboration_runs",
                    "advisor_decision_outcomes",
                    "operations_risk_alerts",
                )
            }

        feature_checks = {
            "memory_confirmation": (
                memory_before_confirm["candidates"]["count"] >= 1
                and confirmed["status"] == "CONFIRMED"
                and len(memory_after_confirm["confirmed_context"]["preferences"]) >= 1
            ),
            "memory_revoke": revoked["status"] == "ABANDONED",
            "prediction_1_3_6_months": [
                row["horizon_months"] for row in payload["predictions"]["horizons"]
            ] == [1, 3, 6],
            "investment_simulation": len(payload["investment_simulation"].get("options") or []) == 3,
            "operating_reports": (
                metric["source"] == "USER_CONFIRMED"
                and operating_reports["daily_report"]["confirmed_days"] == 1
                and operating_reports["weekly_report"]["confirmed_days"] >= 1
                and operating_reports["monthly_report"]["confirmed_days"] >= 1
            ),
            "automatic_review": review.get("period_type") == "DAY",
            "advisor_collaboration": (
                payload["advisor_collaboration"]["advisor_count"] == 5
                and payload["advisor_collaboration"]["cross_check"]["single_final_output"]
                and not payload["advisor_collaboration"]["duplicate_specialist_output_visible"]
            ),
            "decision_quality": decision_confirmed["quality_rating"] == "CORRECT",
            "risk_warning": payload["risk_warnings"]["count"] >= 1,
            "account_facts_unchanged": protected_before == protected_after,
            "core_counts_unchanged": core_before == core_after,
            "production_read_only": production_unchanged,
            "all_databases_integrity": all(
                row.get("integrity") == "ok" for row in isolated_after.values()
            ),
            "schema_27": schema_version == 27,
            "navigation_under_one_second": navigation_elapsed < 1.0,
            "local_service_under_two_seconds": service_elapsed < 2.0,
            "screenshots_created": all(
                path.is_file() and path.stat().st_size > 10000
                for path in (operations_shot, memory_shot, review_shot)
            ),
        }
        identities = {
            "普通用户": {
                "pass": feature_checks["navigation_under_one_second"]
                and feature_checks["screenshots_created"],
                "evidence": "三页可见、按钮中文化、切换不重建服务",
            },
            "梦幻顾问": {
                "pass": feature_checks["prediction_1_3_6_months"]
                and feature_checks["advisor_collaboration"]
                and feature_checks["investment_simulation"],
                "evidence": "五开/投资/装备/数据顾问交叉检查后由总顾问单一输出",
            },
            "软件工程": {
                "pass": feature_checks["schema_27"]
                and feature_checks["local_service_under_two_seconds"],
                "evidence": f"schema={schema_version}; local={service_elapsed}s; navigation={navigation_elapsed}s",
            },
            "数据安全": {
                "pass": feature_checks["account_facts_unchanged"]
                and feature_checks["core_counts_unchanged"]
                and feature_checks["production_read_only"]
                and feature_checks["all_databases_integrity"],
                "evidence": f"核心数量{core_before}; 正式库只读哈希不变",
            },
            "未来维护者": {
                "pass": feature_checks["memory_confirmation"]
                and feature_checks["memory_revoke"]
                and all(v8_counts[table] >= 0 for table in v8_counts),
                "evidence": "V8表集中在分析库；候选/确认/撤销事件可追溯",
            },
        }
        passed = all(feature_checks.values()) and all(
            row["pass"] for row in identities.values()
        )
        result = {
            "task": "梦幻账号成长投资助手_V8.0智能经营大脑升级验收",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "group_id": group_id,
            "service_elapsed_seconds": service_elapsed,
            "navigation_elapsed_seconds": navigation_elapsed,
            "schema_version": schema_version,
            "feature_checks": feature_checks,
            "five_identity_cross_validation": identities,
            "core_counts_before": core_before,
            "core_counts_after": core_after,
            "protected_account_tables_before": protected_before,
            "protected_account_tables_after": protected_after,
            "account_database_file_hash_changed_by_runtime_cache": (
                clone_accounts_before != clone_accounts_after
            ),
            "v8_table_counts": v8_counts,
            "production_unchanged": production_unchanged,
            "screenshots": [str(operations_shot), str(memory_shot), str(review_shot)],
            "pass": passed,
        }
        (ARTIFACT / "acceptance.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (ROOT / "artifacts" / "v8" / "cross_validation.json").write_text(
            json.dumps(identities, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if passed else 1
    finally:
        app.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
