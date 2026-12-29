from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.ai_provider import AIProviderManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter, StructuredAccountAPI
from mh_growth_assistant.combat_assets import CombatAssetRepository
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.growth_route import DynamicGrowthRoutePlanner
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def integrity(path: Path) -> str:
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def clone_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_uri = f"file:{source.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(source_uri, uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def text_ok(response: str) -> bool:
    value = str(response or "").strip()
    return len(value) >= 80 and "【" in value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", type=Path, default=PROJECT_ROOT / "data" / "production")
    parser.add_argument("--v4-root", type=Path, required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    args = parser.parse_args()

    production = args.production.resolve()
    v4_root = args.v4_root.resolve()
    artifact_dir = args.artifact_dir.resolve()
    clone_dir = artifact_dir / "isolated_databases"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    sources = {name: production / name for name in DATABASE_NAMES}
    missing = [str(path) for path in sources.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("正式数据库缺失：" + "；".join(missing))

    before = {
        name: {
            "sha256": sha256(path),
            "integrity": integrity(path),
            "size": path.stat().st_size,
        }
        for name, path in sources.items()
    }
    for name, source in sources.items():
        clone_sqlite(source, clone_dir / name)

    main_db = clone_dir / DATABASE_NAMES[0]
    analysis_db = clone_dir / DATABASE_NAMES[1]
    knowledge_db = clone_dir / DATABASE_NAMES[2]
    content_db = clone_dir / DATABASE_NAMES[3]
    runtime_db = clone_dir / DATABASE_NAMES[4]
    game_rule_db = clone_dir / DATABASE_NAMES[5]

    repository = GrowthRepository(main_db)
    analysis_repository = AnalysisRepository(analysis_db)
    existing_usage = analysis_repository.list_model_usage(limit=1)
    usage_baseline_id = int(existing_usage[0]["model_usage_id"]) if existing_usage else 0
    knowledge_repository = KnowledgeRepository(
        knowledge_db, content_analysis_database_path=content_db
    )
    runtime_repository = RuntimeKnowledgeRepository(runtime_db)
    game_rule_repository = GameRuleRepository(game_rule_db)
    guide_center = GuideCenterService(
        repository,
        knowledge_repository,
        runtime_repository,
        game_rule_repository,
        analysis_repository,
    )
    guide_engine = GuideDecisionEngine(
        guide_center, repository, runtime_repository, v4_root=v4_root
    )
    guide_center.attach_decision_engine(guide_engine)
    advisor = AdvisorChatService(
        repository,
        analysis_repository,
        knowledge_repository,
        live_sync_service=None,
        game_rule_repository=game_rule_repository,
        runtime_repository=runtime_repository,
        guide_decision_engine=guide_engine,
    )

    model_smoke: dict[str, Any] = {}
    provider_manager = AIProviderManager()
    for profile in analysis_repository.list_model_profiles():
        model_id = str(profile.get("model_id") or profile.get("model_name") or "")
        if model_id not in {"deepseek-v4-flash", "deepseek-v4-pro"}:
            continue
        smoke_profile = dict(profile)
        smoke_profile["timeout_seconds"] = 30
        smoke_profile["retry_count"] = 0
        smoke_profile["thinking_mode"] = "disabled"
        smoke_profile["reasoning_effort"] = ""
        key = analysis_repository.get_model_api_key(int(profile["current_version_id"]))
        attempts: list[dict[str, Any]] = []
        for attempt_no in (1, 2):
            started = time.perf_counter()
            try:
                result = provider_manager.chat(
                    smoke_profile,
                    key,
                    (
                        {"role": "system", "content": "只输出最终答案，不展示推理过程。"},
                        {"role": "user", "content": "只回复：连接成功"},
                    ),
                    max_output_tokens=1000,
                    temperature=0,
                )
                attempts.append(
                    {
                        "attempt_no": attempt_no,
                        "ok": bool(str(result.get("content") or "").strip()),
                        "response_model": result.get("response_model"),
                        "usage": result.get("usage"),
                        "elapsed_seconds": round(time.perf_counter() - started, 3),
                    }
                )
                if attempts[-1]["ok"]:
                    break
            except Exception as exc:
                attempts.append(
                    {
                        "attempt_no": attempt_no,
                        "ok": False,
                        "elapsed_seconds": round(time.perf_counter() - started, 3),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
        successful = next((row for row in attempts if row.get("ok")), None)
        model_smoke[model_id] = {
            "ok": successful is not None,
            "response_model": (successful or {}).get("response_model"),
            "usage": (successful or {}).get("usage"),
            "attempts": attempts,
        }

    groups = repository.list_groups()
    if not groups:
        raise RuntimeError("隔离库没有五开组合")
    selected_group = max(
        groups,
        key=lambda row: (
            int(row.get("account_count") or 0),
            "109" in str(row.get("group_name") or ""),
        ),
    )
    group_id = int(selected_group["group_id"])
    accounts = repository.list_accounts(group_id)
    account_api = StructuredAccountAPI(repository)
    team_bundle = account_api.get_team_bundle(group_id)
    snapshots = {
        str(item.get("slot_no")): int(
            (repository.get_latest_snapshot(int(item["account_id"])) or {}).get("snapshot_id") or 0
        )
        for item in accounts
    }

    manifest = json.loads((v4_root / "assistant_import_manifest.json").read_text(encoding="utf-8"))
    rules = json.loads((v4_root / manifest["decision_rules"]).read_text(encoding="utf-8"))
    themes = json.loads((v4_root / manifest["theme_index"]).read_text(encoding="utf-8"))
    source_document_lines = sum(
        1 for line in (v4_root / manifest["source_index"]).open("r", encoding="utf-8") if line.strip()
    )
    fusion_report_text = (v4_root / "梦幻西游AI攻略知识体系融合报告.md").read_text(
        encoding="utf-8"
    )
    valid_match = re.search(r"\|\s*有效主文档\s*\|\s*(\d+)\s*\|", fusion_report_text)
    valid_document_count = int(valid_match.group(1)) if valid_match else 0
    guide_packet = guide_engine.analyze_question(
        group_id, "分析我的五开下一步提升什么？"
    )

    query_router = QueryRouter()
    routing_cases = {
        "高级必杀技能效果是什么？": "KNOWLEDGE_QUERY",
        "详细分析每个账号还缺什么资料。": "ACCOUNT_DIAGNOSTIC",
        "分析我的五开下一步提升什么？": "TEAM_ANALYSIS",
        "500万游戏币应该怎么投入？": "INVESTMENT_ANALYSIS",
        "哪些任务适合我现在做？": "ACTIVITY_RECOMMENDATION",
        "这把100级武器伤害380命中450四孔，适合买哪个号？": "EQUIPMENT_DECISION",
    }
    routing_results = {
        question: query_router.route(question).primary_type for question in routing_cases
    }

    knowledge_questions = (
        "梦幻西游高级必杀技能效果是什么？",
        "梦幻西游高级偷袭技能效果是什么？",
        "须弥真言技能效果是什么？",
        "梦幻西游装备特效有哪些效果？",
    )
    knowledge_results: dict[str, Any] = {}
    for question in knowledge_questions:
        started = time.perf_counter()
        result = advisor.ask(group_id, question)
        knowledge_results[question] = {
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "route": (result.get("context") or {}).get("query_route", {}).get("primary_type"),
            "blocked": bool(result.get("blocked")),
            "response": result.get("response"),
            "document_ids": [
                str(item.get("document_id") or "")
                for item in (result.get("context") or {}).get("guides") or []
            ],
        }

    diagnostic_started = time.perf_counter()
    diagnostic = advisor.ask(group_id, "详细分析每个账号还缺什么资料。")
    diagnostic_elapsed = time.perf_counter() - diagnostic_started

    team_results: list[dict[str, Any]] = []
    for run_no in range(1, 4):
        started = time.perf_counter()
        result = advisor.ask(group_id, "分析我的五开下一步提升什么？")
        elapsed = time.perf_counter() - started
        usage = dict(result.get("usage") or {})
        context = dict(result.get("context") or {})
        team_results.append(
            {
                "run_no": run_no,
                "elapsed_seconds": round(elapsed, 3),
                "cache_hit": bool(result.get("cache_hit")),
                "blocked": bool(result.get("blocked")),
                "degraded": bool(result.get("degraded")),
                "model_name": result.get("model_name"),
                "model_routing": result.get("model_routing"),
                "usage": usage,
                "team_context": context.get("team_analysis_context_stats"),
                "response": result.get("response"),
            }
        )

    decision_questions = {
        "single_account": "龙V下一步提升什么？",
        "investment": "500万游戏币应该怎么投入？",
        "activity": "哪些任务适合我现在做？",
        "equipment": "这把100级武器伤害380命中450四孔，适合买哪个号？",
    }
    decision_results: dict[str, Any] = {}
    for key, question in decision_questions.items():
        started = time.perf_counter()
        result = advisor.ask(group_id, question)
        decision_results[key] = {
            "question": question,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "route": (result.get("context") or {}).get("query_route", {}).get("primary_type"),
            "blocked": bool(result.get("blocked")),
            "degraded": bool(result.get("degraded")),
            "model_name": result.get("model_name"),
            "model_routing": result.get("model_routing"),
            "usage": result.get("usage"),
            "response": result.get("response"),
        }

    combat_repository = CombatAssetRepository(main_db)
    combat_assets = combat_repository.list_assets(group_id=group_id, limit=1000)
    combat_summary = {
        "profile_count": len(combat_assets),
        "asset_count": len(combat_assets),
        "loadout_count": sum(
            len(combat_repository.list_loadouts(int(account["account_id"])))
            for account in accounts
        ),
        "team_bundle_asset_count": sum(
            len((bundle or {}).get("combat_assets") or [])
            for bundle in (team_bundle.get("accounts") or [])
        ),
    }
    growth_route = DynamicGrowthRoutePlanner(
        repository, advisor.level_strategy_repository, guide_center
    ).build(group_id)

    model_usage = analysis_repository.list_model_usage(limit=100)
    new_model_usage = [
        row for row in model_usage
        if int(row.get("model_usage_id") or 0) > usage_baseline_id
    ]
    team_requested_pro = any(
        str(row.get("task_type") or "") == "TEAM_ANALYSIS"
        and "pro" in str(row.get("requested_model_id") or row.get("model_id") or "").casefold()
        for row in new_model_usage
    )

    after = {
        name: {
            "sha256": sha256(path),
            "integrity": integrity(path),
            "size": path.stat().st_size,
        }
        for name, path in sources.items()
    }
    production_unchanged = all(before[name] == after[name] for name in DATABASE_NAMES)

    checks = {
        "all_nine_database_integrity_ok": all(row["integrity"] == "ok" for row in before.values()),
        "production_unchanged": production_unchanged,
        "routing_exact": all(routing_results[q] == expected for q, expected in routing_cases.items()),
        "v4_schema": manifest.get("schema") == "mh_guide_knowledge_v4",
        "v4_source_documents_922": source_document_lines == 922,
        "v4_valid_documents_892": valid_document_count == 892,
        "v4_themes_100": len(themes) == 100,
        "v4_rules_4288": len(rules) == 4288,
        "v4_rules_reach_advisor": str(guide_packet.get("engine_version")) == "MH_GUIDE_KNOWLEDGE_V4"
        and bool((guide_packet.get("knowledge_layer") or {}).get("selected_rule_ids")),
        "equipment_effect_entity_answered": not bool(
            knowledge_results["梦幻西游装备特效有哪些效果？"]["blocked"]
        )
        and "DOC-V4-0853" in knowledge_results["梦幻西游装备特效有哪些效果？"]["document_ids"],
        "xumi_official_entity_answered": not bool(
            knowledge_results["须弥真言技能效果是什么？"]["blocked"]
        )
        and any(
            value.startswith("OFFICIAL-XYQ-")
            for value in knowledge_results["须弥真言技能效果是什么？"]["document_ids"]
        )
        and "法力" in str(knowledge_results["须弥真言技能效果是什么？"]["response"] or ""),
        "team_first_under_30s": bool(team_results) and team_results[0]["elapsed_seconds"] < 30,
        "team_three_under_30s": len(team_results) == 3
        and all(row["elapsed_seconds"] < 30 for row in team_results),
        "team_never_empty": all(text_ok(row["response"]) for row in team_results),
        "flash_real_connection_ok": bool(
            (model_smoke.get("deepseek-v4-flash") or {}).get("ok")
        ),
        "pro_real_connection_ok": bool(
            (model_smoke.get("deepseek-v4-pro") or {}).get("ok")
        ),
        "team_requested_pro": team_requested_pro,
        "diagnostic_complete": len((diagnostic.get("context") or {}).get("accounts") or []) == 6,
        "decision_answers_nonempty": all(text_ok(row["response"]) for row in decision_results.values()),
        "combat_assets_visible_to_ai": combat_summary["team_bundle_asset_count"] > 0,
        "growth_route_generated": bool(
            growth_route.get("focuses") or growth_route.get("account_routes")
        ),
    }
    p0_failures = [key for key, passed in checks.items() if not passed]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": "ISOLATED_CLONE_WITH_REAL_ACCOUNT_DATA_AND_REAL_MODEL_CONFIGURATION",
        "production_dir": str(production),
        "clone_dir": str(clone_dir),
        "group": selected_group,
        "accounts": accounts,
        "current_snapshot_ids": snapshots,
        "v4": {
            "root": str(v4_root),
            "manifest": manifest,
            "source_documents": source_document_lines,
            "valid_documents": valid_document_count,
            "themes": len(themes),
            "rules": len(rules),
            "guide_packet": {
                "engine_version": guide_packet.get("engine_version"),
                "selected_rule_ids": (guide_packet.get("knowledge_layer") or {}).get("selected_rule_ids"),
                "source_documents": guide_packet.get("source_documents"),
                "cache_hit": guide_packet.get("cache_hit"),
            },
        },
        "routing": routing_results,
        "knowledge_queries": knowledge_results,
        "account_diagnostic": {
            "elapsed_seconds": round(diagnostic_elapsed, 3),
            "response": diagnostic.get("response"),
            "accounts": (diagnostic.get("context") or {}).get("accounts"),
        },
        "team_analysis_three_runs": team_results,
        "model_real_connection": model_smoke,
        "decision_results": decision_results,
        "combat_assets": combat_summary,
        "growth_route": growth_route,
        "model_usage_sample": new_model_usage[:20],
        "database_before": before,
        "database_after": after,
        "checks": checks,
        "p0_failures": p0_failures,
        "status": "PASS" if not p0_failures else "P0_BLOCKED",
    }
    output = artifact_dir / "v46_final_acceptance.json"
    output.write_text(jdump(report), encoding="utf-8")
    print(jdump({"status": report["status"], "p0_failures": p0_failures, "output": str(output)}))
    return 0 if not p0_failures else 2


if __name__ == "__main__":
    raise SystemExit(main())
