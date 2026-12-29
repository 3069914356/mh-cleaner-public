from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_advisor_context import AIAdvisorContextService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter, StructuredAccountAPI
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.china_user_decision import ChinaUserDecisionProfile
from mh_growth_assistant.daily_decision import DailyDecisionService
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.growth_route import DynamicGrowthRoutePlanner
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository
from mh_growth_assistant.v11_services import InvestmentDashboardService


PROTECTED_TABLES = {
    "accounts": (
        "accounts", "account_snapshots", "asset_registry", "asset_current_states",
        "asset_history_events", "investments", "investment_records",
    ),
    "knowledge": ("knowledge_documents",),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def table_count(path: Path, table: str) -> int | None:
    with readonly(path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return (
            int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            if exists else None
        )


def database_state(path: Path) -> dict[str, Any]:
    with readonly(path) as connection:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {
            name: int(connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            for name in tables
        }
    return {
        "path": str(path), "sha256": sha256(path), "integrity": integrity,
        "table_counts": counts,
    }


def clone_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with readonly(source) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)


def compact(text: Any, limit: int = 8000) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n……（验收证据截断）"


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    production_root = ROOT / "data" / "production"
    output_root = ROOT / "artifacts" / f"ai_advisor_v5_{stamp}"
    clone_root = output_root / "isolated_databases"
    backup_root = ROOT / "data" / "backups" / "production" / f"ai-advisor-v5-{stamp}"
    output_root.mkdir(parents=True, exist_ok=True)

    databases = {
        key: production_root / name for key, name in DATABASE_FILENAMES.items()
    }
    missing = [str(path) for path in databases.values() if not path.exists()]
    if missing:
        raise RuntimeError("正式数据库不完整：" + "、".join(missing))
    before = {key: database_state(path) for key, path in databases.items()}
    if not all(row["integrity"] == "ok" for row in before.values()):
        raise RuntimeError("正式9库升级前完整性检查失败")

    for key, source in databases.items():
        clone_database(source, backup_root / source.name)
        clone_database(source, clone_root / source.name)
    backup = {
        key: database_state(backup_root / source.name)
        for key, source in databases.items()
    }
    if not all(row["integrity"] == "ok" for row in backup.values()):
        raise RuntimeError("正式9库备份可读性检查失败")

    account_path = clone_root / DATABASE_FILENAMES["accounts"]
    analysis_path = clone_root / DATABASE_FILENAMES["analysis"]
    knowledge_path = clone_root / DATABASE_FILENAMES["knowledge"]
    content_path = clone_root / DATABASE_FILENAMES["content_analysis"]
    runtime_path = clone_root / DATABASE_FILENAMES["runtime"]
    rules_path = clone_root / DATABASE_FILENAMES["rules"]

    accounts = GrowthRepository(account_path)
    analysis = AnalysisRepository(analysis_path)
    knowledge = KnowledgeRepository(
        knowledge_path, content_analysis_database_path=content_path
    )
    runtime = RuntimeKnowledgeRepository(runtime_path)
    rules = GameRuleRepository(rules_path)
    behavior = UserBehaviorProfileService(analysis)
    guide_center = GuideCenterService(accounts, knowledge, runtime, rules, analysis)
    guide_engine = GuideDecisionEngine(
        guide_center, accounts, runtime, v4_root=Path(r"E:\开发者\最终AI攻略知识库")
    )
    guide_center.attach_decision_engine(guide_engine)
    daily = DailyDecisionService(accounts, analysis, knowledge)
    growth_route = DynamicGrowthRoutePlanner(
        accounts, daily.level_strategy_repository, guide_center
    )
    investment_dashboard = InvestmentDashboardService(accounts, analysis, runtime)
    china_profile = ChinaUserDecisionProfile()
    advisor_context = AIAdvisorContextService(
        accounts,
        StructuredAccountAPI(accounts),
        daily,
        behavior,
        growth_route_planner=growth_route,
        investment_dashboard_service=investment_dashboard,
        china_user_decision_profile=china_profile,
    )
    advisor = AdvisorChatService(
        accounts,
        analysis,
        knowledge,
        live_sync_service=None,
        game_rule_repository=rules,
        runtime_repository=runtime,
        guide_decision_engine=guide_engine,
        behavior_profile_service=behavior,
        china_user_decision_profile=china_profile,
        advisor_context_service=advisor_context,
    )
    router = QueryRouter()

    groups = accounts.list_groups()
    if not groups:
        raise RuntimeError("隔离库没有可验收的五开组合")
    group = max(
        groups,
        key=lambda row: (
            len(accounts.list_accounts(int(row["group_id"]))),
            "109" in str(row.get("group_name") or ""),
        ),
    )
    group_id = int(group["group_id"])

    active_profiles = behavior.active_profiles(group_id)
    profile_fixture = {"created_in_isolated_clone": False, "profile_id": None}
    if not active_profiles:
        candidates = []
        for message_id in range(900001, 900004):
            candidates = behavior.observe_message(
                group_id,
                "我希望低成本性价比方案，不投入人民币",
                conversation_id="ai-advisor-v5-isolated-profile",
                message_id=message_id,
            )
        candidate = next(
            row for row in candidates if row.get("category") == "INVESTMENT_STYLE"
        )
        active_profiles = [behavior.confirm(int(candidate["profile_id"]))]
        profile_fixture = {
            "created_in_isolated_clone": True,
            "profile_id": active_profiles[0]["profile_id"],
            "category": active_profiles[0]["category"],
            "preference": active_profiles[0]["preference"],
        }

    daily_started = time.perf_counter()
    daily_context = advisor_context.build(
        group_id,
        question="生成每日顾问摘要",
        route_type="TEAM_ANALYSIS",
        force=True,
    )
    daily_elapsed = int((time.perf_counter() - daily_started) * 1000)

    cases = [
        ("五开提升", "我的五开下一步提升什么？", "TEAM_ANALYSIS"),
        ("投资分析", "500万游戏币怎么投入？", "INVESTMENT_ANALYSIS"),
        ("宝宝分析", "这个宝宝值得买吗？", "PET_DECISION"),
        ("装备分析", "这个装备适合买哪个号？", "EQUIPMENT_DECISION"),
    ]
    records: list[dict[str, Any]] = []
    for index, (label, question, expected_route) in enumerate(cases, 1):
        route = router.route(question)
        print(f"[{index}/{len(cases)}] {label} -> {route.primary_type}", flush=True)
        started = time.perf_counter()
        try:
            result = advisor.ask(group_id, question)
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        context = dict(result.get("context") or {})
        unified = dict(context.get("ai_advisor_context") or {})
        debug = dict(result.get("analysis_debug") or {})
        routing = dict(result.get("model_routing") or {})
        response = str(result.get("response") or "")
        records.append(
            {
                "label": label,
                "input": question,
                "expected_route": expected_route,
                "actual_route": debug.get("route") or route.primary_type,
                "called_modules": [
                    str(row.get("module"))
                    for row in unified.get("module_trace") or []
                    if row.get("called")
                ],
                "data_read": {
                    "snapshot_ids": (unified.get("account_facts") or {}).get("snapshot_ids") or [],
                    "combat_account_count": (unified.get("account_facts") or {}).get("combat_account_count"),
                    "confirmed_field_count": (unified.get("account_facts") or {}).get("confirmed_field_count"),
                    "profile_count": (unified.get("confirmed_user_profile") or {}).get("profile_count", 0),
                    "context_type": unified.get("context_type"),
                    "context_chars": (
                        (debug.get("analysis_context_summary") or {}).get("raw_context_chars")
                        or (debug.get("team_context") or {}).get("prompt_context_chars")
                    ),
                },
                "model": {
                    "requested": result.get("requested_model_name") or routing.get("model_id"),
                    "actual": result.get("actual_model_name"),
                    "provider_content_received": bool(result.get("provider_content_received")),
                    "final_answer_source": result.get("final_answer_source"),
                },
                "usage": result.get("usage") or {},
                "elapsed_ms": elapsed_ms,
                "response": compact(response),
                "contract_complete": all(
                    heading in response
                    for heading in (
                        "【结论】", "【当前情况】", "【核心问题】", "【推荐方案】",
                        "【暂不建议】", "【风险提醒】", "【依据】",
                    )
                ),
                "error": error,
            }
        )

    # Growth route adjustment is verified only in the isolated clone.  It
    # creates new clone snapshots while the production 9 databases remain read-only.
    route_before = dict(
        (daily_context.get("active_growth_management") or {}).get("dynamic_growth_route") or {}
    )
    upgraded_accounts = []
    for account in accounts.list_accounts(group_id):
        if int(account["slot_no"]) == 5:
            continue
        latest = accounts.get_latest_snapshot(int(account["account_id"])) or {}
        character = dict(latest.get("character") or {})
        character["level"] = 129
        saved = accounts.save_sections_snapshot(
            int(account["account_id"]),
            {"character": character},
            snapshot_note="V5隔离成长路线调整验收；不写正式库",
        )
        upgraded_accounts.append(
            {"account_id": account["account_id"], "snapshot_id": saved["snapshot_id"]}
        )
    advisor_context.invalidate(group_id)
    upgraded_context = advisor_context.build(
        group_id,
        question="账号升级后重新规划成长路线",
        route_type="TEAM_ANALYSIS",
        force=True,
    )
    route_after = dict(
        (upgraded_context.get("active_growth_management") or {}).get("dynamic_growth_route") or {}
    )
    route_adjustment = {
        "isolated_only": True,
        "updated_accounts": upgraded_accounts,
        "before_current_team_level": route_before.get("current_team_level"),
        "after_current_team_level": route_after.get("current_team_level"),
        "before_source_signature": daily_context.get("source_signature"),
        "after_source_signature": upgraded_context.get("source_signature"),
        "changed": (
            route_before.get("current_team_level") != route_after.get("current_team_level")
            and daily_context.get("source_signature") != upgraded_context.get("source_signature")
        ),
    }

    after = {key: database_state(path) for key, path in databases.items()}
    protected_counts = {
        "snapshots": table_count(databases["accounts"], "account_snapshots"),
        "assets": table_count(databases["accounts"], "asset_registry"),
        "asset_current_states": table_count(databases["accounts"], "asset_current_states"),
        "asset_history_events": table_count(databases["accounts"], "asset_history_events"),
        "investments": (
            table_count(databases["accounts"], "investments")
            if table_count(databases["accounts"], "investments") is not None
            else table_count(databases["accounts"], "investment_records")
        ),
        "knowledge_documents": table_count(databases["knowledge"], "knowledge_documents"),
    }
    formal_unchanged = all(
        before[key]["sha256"] == after[key]["sha256"]
        and before[key]["table_counts"] == after[key]["table_counts"]
        for key in databases
    )
    required_modules = {
        "AI大脑稳定性P0", "中国用户决策思维层", "账号价值分析模型",
        "装备投资分析模型", "召唤兽投资分析模型", "五开效率分析模型",
        "AI主动成长管理模型", "用户行为画像系统",
        "AI_MODEL_DESIGN_LIBRARY",
    }
    checks = {
        "backup_nine_databases_readable": len(backup) == 9 and all(
            row["integrity"] == "ok" for row in backup.values()
        ),
        "daily_advisor_context_complete": (
            daily_context.get("context_type") == "AI_ADVISOR_CONTEXT_V1"
            and required_modules.issubset(
                {
                    str(row.get("module"))
                    for row in daily_context.get("module_trace") or []
                    if row.get("called")
                }
            )
        ),
        "daily_context_read_only": bool(
            (daily_context.get("safety_policy") or {}).get("read_only")
            and not (daily_context.get("safety_policy") or {}).get("facts_mutated")
        ),
        "model_design_library_loaded": (
            int((daily_context.get("model_design_library") or {}).get("document_count") or 0) == 6
            and int((daily_context.get("model_design_library") or {}).get("covered_categories") or 0) == 7
            and len((daily_context.get("model_design_library") or {}).get("rules") or []) > 0
        ),
        "five_combat_one_auxiliary": (
            int((daily_context.get("account_facts") or {}).get("combat_account_count") or 0) == 5
            and int((daily_context.get("account_facts") or {}).get("auxiliary_account_count") or 0) == 1
        ),
        "confirmed_profile_loaded": int(
            (daily_context.get("confirmed_user_profile") or {}).get("profile_count") or 0
        ) >= 1,
        "routes_exact": all(row["expected_route"] == row["actual_route"] for row in records),
        "v5_contract_complete": all(row["contract_complete"] for row in records),
        "module_trace_complete": all(
            required_modules.issubset(set(row["called_modules"])) for row in records
        ),
        "model_choice_recorded": all(
            bool(row["model"]["requested"] and row["model"]["actual"])
            for row in records
        ),
        "all_responses_visible": all(bool(row["response"].strip()) for row in records),
        "auxiliary_account_excluded_from_pet_recommendation": not any(
            token in next(row["response"] for row in records if row["label"] == "宝宝分析")
            for token in ("先与5号", "推荐5号", "给5号主宠")
        ),
        "bounded_team_context_under_10000_tokens": all(
            not row["data_read"].get("context_chars")
            or int(row["data_read"]["context_chars"]) <= 40000
            for row in records
        ),
        "growth_route_adjusted_after_isolated_upgrade": bool(route_adjustment["changed"]),
        "formal_nine_database_integrity": all(row["integrity"] == "ok" for row in after.values()),
        "formal_databases_unchanged": formal_unchanged,
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "environment": "正式9库只读审计 + SQLite一致性备份 + 隔离副本真实模型调用",
        "formal_database_writes": False,
        "group": group,
        "backup_directory": str(backup_root),
        "isolated_database_directory": str(clone_root),
        "daily_advisor": {
            "elapsed_ms": daily_elapsed,
            "context": daily_context,
        },
        "isolated_profile_fixture": profile_fixture,
        "records": records,
        "route_adjustment": route_adjustment,
        "protected_counts": protected_counts,
        "before": before,
        "after": after,
        "checks": checks,
    }
    output = output_root / "acceptance.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(output, ROOT / "artifacts" / "ai_advisor_v5_latest.json")
    print(json.dumps({"status": status, "output": str(output), "checks": checks}, ensure_ascii=False), flush=True)
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
