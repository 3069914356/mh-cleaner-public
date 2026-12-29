from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository

from prepare_workbuddy_formal_import import (
    MIGRATION_KEY,
    TARGET_GROUP_NAME,
    account_db_context,
    apply_staging,
    count_state,
    database_state,
    identify_databases,
    logical_database_hash,
    read_only,
    sha256_file,
    source_file_state,
    subtract_counts,
    utc_now,
)


EXPECTED_PLANNED_COUNTS = {
    "account_fact_snapshots": 6,
    "abnormal_snapshots_rejected": 38,
    "historical_events": 19,
    "equipment_history": 11,
    "pet_history_facts": 1,
    "investments_grade_a": 8,
    "prices_total": 42,
    "ai_history_plans": 6,
    "plan_reference_documents": 10,
    "guide_documents": 8,
    "game_rule_candidates": 1,
}


def fail(message: str) -> None:
    raise RuntimeError(message)


def assert_equal(actual: Any, expected: Any, message: str) -> None:
    if actual != expected:
        fail(f"{message}：实际={actual!r}，预期={expected!r}")


def table_record_counts(paths: Mapping[str, Path]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, path in sorted(paths.items()):
        tables: dict[str, int] = {}
        with read_only(path) as connection:
            names = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            for name in names:
                try:
                    tables[name] = int(
                        connection.execute(
                            f'SELECT COUNT(*) FROM "{name.replace(chr(34), chr(34) * 2)}"'
                        ).fetchone()[0]
                    )
                except sqlite3.DatabaseError:
                    tables[name] = -1
        result[key] = {
            "database_path": str(path),
            "total_records": sum(value for value in tables.values() if value >= 0),
            "table_counts": tables,
        }
    return result


def table_count_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in sorted(after):
        before_tables = before[key]["table_counts"]
        after_tables = after[key]["table_counts"]
        changed = []
        for table in sorted(set(before_tables) | set(after_tables)):
            old = int(before_tables.get(table, 0))
            new = int(after_tables.get(table, 0))
            if old != new:
                changed.append({"table": table, "before": old, "after": new, "delta": new - old})
        result[key] = {
            "before_total_records": int(before[key]["total_records"]),
            "after_total_records": int(after[key]["total_records"]),
            "delta_total_records": int(after[key]["total_records"]) - int(before[key]["total_records"]),
            "changed_tables": changed,
        }
    return result


def assert_no_nonempty_wal(paths: Mapping[str, Path]) -> None:
    nonempty = []
    for path in paths.values():
        wal = Path(str(path) + "-wal")
        if wal.exists() and wal.stat().st_size:
            nonempty.append(f"{wal} ({wal.stat().st_size} bytes)")
    if nonempty:
        fail("检测到非空WAL，禁止直接复制备份：" + "；".join(nonempty))


def create_exact_backup(paths: Mapping[str, Path], backup_root: Path) -> dict[str, Any]:
    if backup_root.exists():
        fail(f"本次执行备份目录已存在：{backup_root}")
    backup_root.mkdir(parents=True)
    assert_no_nonempty_wal(paths)
    copied: dict[str, Path] = {}
    for key, source in paths.items():
        target = backup_root / source.name
        shutil.copy2(source, target)
        copied[key] = target
    state = database_state(copied)
    checks: dict[str, Any] = {}
    for key in paths:
        checks[key] = {
            "raw_sha256_matched": sha256_file(paths[key]) == sha256_file(copied[key]),
            "logical_sha256_matched": logical_database_hash(paths[key]) == logical_database_hash(copied[key]),
            "integrity": state[key]["integrity"],
        }
        if not all(
            (
                checks[key]["raw_sha256_matched"],
                checks[key]["logical_sha256_matched"],
                str(checks[key]["integrity"]).lower() == "ok",
            )
        ):
            fail(f"本次执行备份校验失败：{key}")
    return {"path": str(backup_root), "database_count": len(copied), "checks": checks}


def restore_exact_backup(
    production_paths: Mapping[str, Path], backup_root: Path
) -> dict[str, Any]:
    production_parent = next(iter(production_paths.values())).parent.resolve()
    restored: dict[str, Any] = {}
    for key, target in production_paths.items():
        resolved = target.resolve()
        if resolved.parent != production_parent:
            fail(f"恢复目标不在正式数据目录：{resolved}")
        source = backup_root / target.name
        if not source.is_file():
            fail(f"恢复备份缺失：{source}")
        with sqlite3.connect(source) as source_connection:
            with sqlite3.connect(target) as target_connection:
                source_connection.backup(target_connection)
                target_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        logical_matched = logical_database_hash(target) == logical_database_hash(source)
        if not logical_matched:
            fail(f"整套恢复后逻辑内容不一致：{key}")
        restored[key] = {
            "sha256": sha256_file(target),
            "logical_matched_backup": logical_matched,
        }
    state = database_state(production_paths)
    return {
        "restored": True,
        "databases": restored,
        "all_integrity_ok": all(
            str(item["integrity"]).lower() == "ok" for item in state.values()
        ),
    }


def verify_original_backup(report: Mapping[str, Any]) -> dict[str, Any]:
    backup_root = Path(str(report["backup_path"])).resolve()
    backup_dbs = identify_databases(backup_root)
    state = database_state(backup_dbs)
    if len(backup_dbs) != 7:
        fail("确认报告备份不是7个数据库")
    if not all(str(item["integrity"]).lower() == "ok" for item in state.values()):
        fail("确认报告备份存在完整性错误")
    for key, check in report["backup_logical_checks"].items():
        if not bool(check["matched"]):
            fail(f"确认报告中的备份逻辑校验未通过：{key}")
    return {"path": str(backup_root), "database_count": 7, "state": state}


def verify_preconditions(
    report: Mapping[str, Any], production_dbs: Mapping[str, Path], strategy_root: Path
) -> dict[str, Any]:
    assert_equal(bool(report.get("ready_for_user_confirmation")), True, "确认报告未允许正式导入")
    assert_equal(bool(report.get("formal_database_written")), False, "确认报告已标记正式写入")
    assert_equal(report.get("migration_key"), MIGRATION_KEY, "迁移批次键不一致")
    assert_equal(report.get("planned_counts"), EXPECTED_PLANNED_COUNTS, "计划数量不一致")
    assert_equal(report.get("scope", {}).get("B"), "SKIP_MISSING_EXACT_PATH", "B项边界不一致")
    if strategy_root.exists():
        fail("B项指定路径目前存在；本次规则要求继续跳过，禁止自动读取")

    current_state = database_state(production_dbs)
    baseline_checks: dict[str, Any] = {}
    for key, expected in report["production_database_state_after"].items():
        current = current_state[key]
        assert_equal(str(current["integrity"]).lower(), "ok", f"正式数据库完整性异常：{key}")
        raw_matched = current["sha256"] == expected["sha256"]
        logical_expected = report["backup_logical_checks"][key]["production_logical_sha256"]
        logical_matched = logical_database_hash(production_dbs[key]) == logical_expected
        if not raw_matched and not logical_matched:
            fail(f"正式数据库自报告后发生业务内容变化：{key}")
        baseline_checks[key] = {
            "raw_sha256_matched_report": raw_matched,
            "logical_sha256_matched_report_baseline": logical_matched,
            "note": (
                "原始文件哈希一致"
                if raw_matched
                else "第一次失败尝试后已从整套备份逻辑恢复；物理页布局变化但业务内容一致"
            ),
        }

    current_sources = source_file_state(Path(item["path"]) for item in report["source_files_after"])
    expected_sources = {item["path"]: item["sha256"] for item in report["source_files_after"]}
    actual_sources = {item["path"]: item["sha256"] for item in current_sources}
    assert_equal(actual_sources, expected_sources, "原始来源文件自报告后发生变化")

    group, _ = account_db_context(production_dbs["accounts"])
    current_counts = count_state(production_dbs, int(group["group_id"]))
    assert_equal(current_counts, report["production_counts_before"], "正式库业务数量不再是报告基线")

    with read_only(production_dbs["accounts"]) as connection:
        migrated_snapshots = int(connection.execute(
            "SELECT COUNT(*) FROM account_snapshots WHERE import_batch_key=?", (MIGRATION_KEY,)
        ).fetchone()[0])
        migrated_investments = int(connection.execute(
            "SELECT COUNT(*) FROM investment_records WHERE notes LIKE ?", (f"%{MIGRATION_KEY}%",)
        ).fetchone()[0])
    with read_only(production_dbs["knowledge"]) as connection:
        migrated_personal = int(connection.execute(
            "SELECT COUNT(*) FROM personal_documents WHERE file_name LIKE 'Work Buddy%'"
        ).fetchone()[0])
        migrated_guides = int(connection.execute(
            "SELECT COUNT(*) FROM knowledge_documents WHERE document_id LIKE 'WB-GUIDE-%'"
        ).fetchone()[0])
    with read_only(production_dbs["analysis"]) as connection:
        migrated_prices = int(connection.execute(
            "SELECT COUNT(*) FROM price_records WHERE source LIKE ?", (f"%{MIGRATION_KEY}%",)
        ).fetchone()[0])
    if any((migrated_snapshots, migrated_investments, migrated_personal, migrated_guides, migrated_prices)):
        fail("检测到本迁移批次已有正式记录，禁止重复导入")

    assert_equal(len(report["account_facts"]), 6, "账号事实数量")
    assert_equal(len({int(item["slot_no"]) for item in report["account_facts"]}), 6, "账号事实号位唯一性")
    assert_equal(int(report["abnormal_history"]["count"]), 38, "异常历史数量")
    assert_equal(len(report["pending_items"]), 2, "待确认事项数量")
    assert_equal(float(report["package"]["purchase_total_wan"]), 475.0, "真实投资总额")
    return {
        "production_database_state": current_state,
        "database_baseline_checks": baseline_checks,
        "source_file_count": len(current_sources),
        "production_counts": current_counts,
        "strategy_path_skipped": str(strategy_root),
        "no_prior_migration_records": True,
    }


def verify_post_import(
    report: Mapping[str, Any],
    production_dbs: Mapping[str, Path],
    group: Mapping[str, Any],
    accounts: Mapping[int, Mapping[str, Any]],
    result: Mapping[str, Any],
    before_state: Mapping[str, Any],
) -> dict[str, Any]:
    group_id = int(group["group_id"])
    after_state = database_state(production_dbs)
    if not all(str(item["integrity"]).lower() == "ok" for item in after_state.values()):
        fail("正式导入后数据库完整性检查失败")
    after_counts = count_state(production_dbs, group_id)
    assert_equal(after_counts, report["staging_counts_after"], "正式导入后的业务数量与副本演练不一致")

    snapshot_ids = [int(value) for value in result["accounts"]["new_snapshot_ids"]]
    assert_equal(len(snapshot_ids), 6, "新事实快照数量")
    abnormal_ids = sorted(int(row["snapshot_id"]) for row in report["abnormal_history"]["rows"])
    snapshot_previews: list[dict[str, Any]] = []
    latest_ids: list[int] = []
    repository = GrowthRepository(production_dbs["accounts"])
    for fact in sorted(report["account_facts"], key=lambda item: int(item["slot_no"])):
        slot = int(fact["slot_no"])
        latest = repository.get_latest_snapshot(int(accounts[slot]["account_id"]))
        if latest is None:
            fail(f"{slot}号没有最新快照")
        latest_ids.append(int(latest["snapshot_id"]))
        assert_equal(latest["source_type"], "ACCOUNT_FACT", f"{slot}号最新快照类型")
        assert_equal(latest["confirmation_status"], "CONFIRMED", f"{slot}号最新快照确认状态")
        assert_equal(latest["import_batch_key"], MIGRATION_KEY, f"{slot}号最新快照批次")
        source_links = latest.get("source_links") or []
        if len(source_links) != 1:
            fail(f"{slot}号最新快照来源链接数量异常：{len(source_links)}")
        assert_equal(
            Path(source_links[0]["source_file_path"]).resolve(),
            Path(fact["source_file"]).resolve(),
            f"{slot}号最新事实来源文件",
        )
        snapshot_previews.append(
            {
                "slot_no": slot,
                "account_id": int(accounts[slot]["account_id"]),
                "character_name": fact["character_name"],
                "snapshot_id": int(latest["snapshot_id"]),
                "fact_version_no": latest.get("fact_version_no"),
                "source_file": fact["source_file"],
                "source_hash": fact["source_hash"],
                "equipment_count": len(latest.get("equipment") or []),
                "pet_count": len(latest.get("pets") or []),
                "cultivation": latest.get("cultivation") or {},
                "resources": latest.get("resources") or {},
            }
        )
    assert_equal(sorted(latest_ids), sorted(snapshot_ids), "AI/仓储层读取的最新快照不是本次6个快照")

    with read_only(production_dbs["accounts"]) as connection:
        placeholders = ",".join("?" for _ in abnormal_ids)
        rows = connection.execute(
            f"SELECT snapshot_id, confirmation_status, snapshot_note FROM account_snapshots "
            f"WHERE snapshot_id IN ({placeholders}) ORDER BY snapshot_id",
            abnormal_ids,
        ).fetchall()
        assert_equal(len(rows), 38, "异常历史快照清单")
        for row in rows:
            assert_equal(row["confirmation_status"], "REJECTED", f"异常快照{row['snapshot_id']}状态")
            if "异常历史" not in str(row["snapshot_note"]):
                fail(f"异常快照{row['snapshot_id']}缺少异常历史说明")
        investment_rows = connection.execute(
            "SELECT investment_id, account_id, target_name, game_coin_cost_wan, notes "
            "FROM investment_records WHERE notes LIKE ? ORDER BY investment_id",
            (f"%{MIGRATION_KEY}%",),
        ).fetchall()
        assert_equal(len(investment_rows), 8, "A级投资写入数量")
        assert_equal(round(sum(float(row["game_coin_cost_wan"]) for row in investment_rows), 4), 475.0, "A级投资金额")

    with read_only(production_dbs["analysis"]) as connection:
        price_rows = connection.execute(
            "SELECT price_record_id, credibility_grade, history_category AS source_kind, "
            "game_coin_amount_wan AS game_coin_wan, source AS source_position "
            "FROM price_records WHERE source LIKE ? ORDER BY price_record_id",
            (f"%{MIGRATION_KEY}%",),
        ).fetchall()
        assert_equal(len(price_rows), 42, "价格写入数量")
        grades = {grade: sum(row["credibility_grade"] == grade for row in price_rows) for grade in ("A", "B", "C", "D")}
        assert_equal(grades, {"A": 8, "B": 34, "C": 0, "D": 0}, "价格可信等级")

    with read_only(production_dbs["knowledge"]) as connection:
        ai_rows = connection.execute(
            "SELECT personal_document_id, file_name, source, source_type, reference_role, tags "
            "FROM personal_documents WHERE file_name LIKE 'Work Buddy AI历史方案%' ORDER BY personal_document_id"
        ).fetchall()
        assert_equal(len(ai_rows), 6, "Work Buddy AI历史方案数量")
        for row in ai_rows:
            assert_equal(row["source"], "Work Buddy", f"AI历史方案{row['personal_document_id']}来源")
            assert_equal(row["source_type"], "AI历史方案", f"AI历史方案{row['personal_document_id']}类型")
            assert_equal(row["reference_role"], "REFERENCE_ONLY", f"AI历史方案{row['personal_document_id']}参考属性")
        executed_count = int(connection.execute(
            "SELECT COUNT(*) FROM personal_documents WHERE file_name LIKE 'Work Buddy历史方案执行记录%' "
            "AND reference_role='REFERENCE_ONLY'"
        ).fetchone()[0])
        plan_count = int(connection.execute(
            "SELECT COUNT(*) FROM personal_documents WHERE tags LIKE '%Work Buddy%' AND tags LIKE '%PLAN%' "
            "AND file_name NOT LIKE 'Work Buddy历史方案执行记录%'"
        ).fetchone()[0])
        assert_equal(executed_count, 8, "已执行方案历史数量")
        assert_equal(plan_count, 10, "PLAN计划与推荐参考数量")
        guide_rows = connection.execute(
            "SELECT document_id, file_name, file_path FROM knowledge_documents "
            "WHERE document_id LIKE 'WB-GUIDE-%' ORDER BY document_id"
        ).fetchall()
        assert_equal(len(guide_rows), 8, "新增攻略文档数量")

    with read_only(production_dbs["runtime"]) as connection:
        candidate_rows = connection.execute(
            "SELECT c.knowledge_candidate_id, c.status, c.title, c.structured_payload_json, "
            "s.source_name FROM knowledge_candidates c "
            "LEFT JOIN knowledge_candidate_sources s USING(knowledge_candidate_id) "
            "WHERE c.title='装备与召唤兽属性大全（Work Buddy迁移候选）'"
        ).fetchall()
        assert_equal(len(candidate_rows), 1, "游戏规则候选数量")
        payload = json.loads(candidate_rows[0]["structured_payload_json"] or "{}")
        assert_equal(payload.get("status"), "PENDING_REVIEW", "游戏规则候选业务状态")
        assert_equal(bool(payload.get("formal_core_rule_written")), False, "游戏规则候选核心写入状态")

    assert_equal(after_state["rules"]["sha256"], before_state["rules"]["sha256"], "核心游戏规则数据库发生变化")

    analysis_repository = AnalysisRepository(production_dbs["analysis"])
    knowledge_repository = KnowledgeRepository(
        production_dbs["knowledge"], content_analysis_database_path=production_dbs["content_analysis"]
    )
    advisor = AdvisorChatService(repository, analysis_repository, knowledge_repository)
    context = advisor._collect_context(group_id, "分析我的五开", "账号分析")
    assert_equal(sorted(int(value) for value in context["all_snapshot_ids"]), sorted(snapshot_ids), "AI上下文没有读取本次最新事实")
    if any(
        not bool(item.get("reference_only"))
        for item in context.get("personal_library", [])
        if str(item.get("source_type") or "") == "AI历史方案"
    ):
        fail("AI上下文把历史AI方案当成了事实")

    return {
        "database_state": after_state,
        "business_counts": after_counts,
        "business_deltas": subtract_counts(report["production_counts_before"], after_counts),
        "snapshot_previews": snapshot_previews,
        "abnormal_snapshot_ids": abnormal_ids,
        "investments": [dict(row) for row in investment_rows],
        "investment_total_wan": 475.0,
        "prices": {"records": len(price_rows), "grades": grades, "record_ids": [int(row["price_record_id"]) for row in price_rows]},
        "ai_history": [dict(row) for row in ai_rows],
        "executed_plan_history_count": executed_count,
        "plan_reference_count": plan_count,
        "guides": [dict(row) for row in guide_rows],
        "guide_dedup": report["guides"],
        "rule_candidate": {
            "knowledge_candidate_id": int(candidate_rows[0]["knowledge_candidate_id"]),
            "workflow_status": candidate_rows[0]["status"],
            "business_status": payload["status"],
            "core_rules_changed": False,
            "source_name": candidate_rows[0]["source_name"],
        },
        "pending_items": report["pending_items"],
        "ai_current_fact_read": {
            "passed": True,
            "all_snapshot_ids": context["all_snapshot_ids"],
            "combat_snapshot_ids": context["combat_snapshot_ids"],
            "fact_priority_policy": context["fact_priority_policy"],
            "historical_ai_policy": context["personal_policy"],
            "model_called": False,
        },
    }


def run_tests(project_root: Path) -> dict[str, Any]:
    python = project_root / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        fail(f"项目测试Python不存在：{python}")
    completed = subprocess.run(
        [str(python), "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=project_root,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                [str(project_root / "src"), str(project_root / "tools")]
            ),
        },
    )
    tail = "\n".join((completed.stdout + "\n" + completed.stderr).splitlines()[-20:])
    if completed.returncode != 0:
        fail("完整回归测试失败：\n" + tail)
    return {"passed": True, "returncode": completed.returncode, "output_tail": tail}


def execute(args: argparse.Namespace) -> dict[str, Any]:
    project_root = Path(args.project_root).resolve()
    prewrite_path = Path(args.prewrite_report).resolve()
    report = json.loads(prewrite_path.read_text(encoding="utf-8"))
    production_dbs = identify_databases(project_root / "data" / "production")
    strategy_root = Path(args.strategy_root).resolve()
    rule_path = Path(report["rule_candidate"]["source_file"]).resolve()

    execution_report: dict[str, Any] = {
        "report_type": "WORK_BUDDY_FORMAL_IMPORT",
        "started_at": utc_now(),
        "migration_key": MIGRATION_KEY,
        "formal_import_confirmed": True,
        "ai_analysis_run": False,
        "success": False,
        "rollback": {"performed": False, "reason": ""},
    }
    previous_failure = project_root / "reports" / "workbuddy_formal_import_attempt1_failed_2026-08-11.json"
    if previous_failure.is_file():
        previous = json.loads(previous_failure.read_text(encoding="utf-8"))
        execution_report["prior_failed_attempt"] = {
            "record_file": str(previous_failure),
            "error": previous.get("error"),
            "rollback": previous.get("rollback"),
            "subsequent_manual_restore": "7库已使用本次执行前备份完成逻辑恢复并通过完整性检查",
        }
    execution_backup: Path | None = None
    try:
        original_backup = verify_original_backup(report)
        preconditions = verify_preconditions(report, production_dbs, strategy_root)
        before_tables = table_record_counts(production_dbs)
        before_state = preconditions["production_database_state"]

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        execution_backup = project_root / "data" / "backups" / "production" / f"workbuddy-formal-{stamp}"
        backup_result = create_exact_backup(production_dbs, execution_backup)

        group, accounts = account_db_context(production_dbs["accounts"])
        assert_equal(str(group["group_name"]), str(report["target_group"]["current_name"]), "五开组合基线名称")
        formal_result = apply_staging(
            production_dbs,
            group=group,
            accounts=accounts,
            facts=report["account_facts"],
            abnormal=report["abnormal_history"],
            package=report["package"],
            source_plans=report["source_plan_documents"],
            pending=report["pending_items"],
            rule_path=rule_path,
            guides=report["guides"],
        )
        after_group, after_accounts = account_db_context(production_dbs["accounts"])
        assert_equal(str(after_group["group_name"]), TARGET_GROUP_NAME, "正式导入后的五开组合名称")
        verification = verify_post_import(
            report, production_dbs, after_group, after_accounts, formal_result, before_state
        )
        after_tables = table_record_counts(production_dbs)
        table_deltas = table_count_delta(before_tables, after_tables)
        tests = run_tests(project_root)

        final_sources = source_file_state(Path(item["path"]) for item in report["source_files_after"])
        expected_sources = {item["path"]: item["sha256"] for item in report["source_files_after"]}
        actual_sources = {item["path"]: item["sha256"] for item in final_sources}
        assert_equal(actual_sources, expected_sources, "正式导入后原始来源文件发生变化")

        execution_report.update(
            {
                "completed_at": utc_now(),
                "success": True,
                "formal_database_written": True,
                "original_backup_check": original_backup,
                "preconditions": preconditions,
                "execution_backup": backup_result,
                "formal_result": formal_result,
                "verification": verification,
                "database_record_counts_before": before_tables,
                "database_record_counts_after": after_tables,
                "database_record_deltas": table_deltas,
                "tests": tests,
                "source_files_after": final_sources,
                "source_files_unchanged": True,
                "strategy_path": {"path": str(strategy_root), "status": "SKIPPED_NO_SEARCH"},
                "final_status": "正式导入成功；AI分析未运行",
            }
        )
    except BaseException as exc:
        execution_report["error"] = f"{type(exc).__name__}: {exc}"
        execution_report["completed_at"] = utc_now()
        if execution_backup is not None and execution_backup.exists():
            try:
                restored = restore_exact_backup(production_dbs, execution_backup)
                execution_report["rollback"] = {
                    "performed": True,
                    "reason": str(exc),
                    "restore_result": restored,
                }
            except BaseException as restore_exc:
                execution_report["rollback"] = {
                    "performed": True,
                    "reason": str(exc),
                    "restore_error": f"{type(restore_exc).__name__}: {restore_exc}",
                }
        execution_report["formal_database_written"] = False
        execution_report["final_status"] = "正式导入失败；已尝试整套恢复"
        output = Path(args.output_json).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(execution_report, ensure_ascii=False, indent=2), encoding="utf-8")
        raise

    output = Path(args.output_json).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(execution_report, ensure_ascii=False, indent=2), encoding="utf-8")
    return execution_report


def main() -> int:
    parser = argparse.ArgumentParser(description="执行Work Buddy正式迁移并完成整套恢复保护")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--prewrite-report", required=True)
    parser.add_argument("--strategy-root", required=True)
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()
    result = execute(args)
    print(
        json.dumps(
            {
                "success": result["success"],
                "formal_database_written": result["formal_database_written"],
                "backup_path": result["execution_backup"]["path"],
                "snapshot_ids": result["verification"]["ai_current_fact_read"]["all_snapshot_ids"],
                "business_deltas": result["verification"]["business_deltas"],
                "tests": result["tests"],
                "ai_analysis_run": result["ai_analysis_run"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
