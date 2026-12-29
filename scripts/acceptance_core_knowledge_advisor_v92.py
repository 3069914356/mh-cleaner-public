from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.account_diagnostics import AccountDataDiagnosticService
from mh_growth_assistant.activity_recommendation import ActivityRecommendationEngine
from mh_growth_assistant.activity_schedule import ActivityRuleStore
from mh_growth_assistant.activity_update import (
    ActivityReminderService,
    DailyActivityUpdateService,
)
from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.daily_activity import ActivityFactStore
from mh_growth_assistant.equipment_knowledge import EquipmentKnowledgeService
from mh_growth_assistant.game_knowledge_catalog import GameKnowledgeCatalogService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


DATABASES = {
    "accounts": "梦幻账号成长投资助手.sqlite3",
    "knowledge": "梦幻账号成长投资助手_资料库.sqlite3",
    "analysis": "梦幻账号成长投资助手_分析库.sqlite3",
    "batch_import": "梦幻账号成长投资助手_导入库.sqlite3",
    "content_analysis": "梦幻账号成长投资助手_资料分析库.sqlite3",
    "runtime": "梦幻账号成长投资助手_实时知识库.sqlite3",
    "rules": "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "level_strategy": "梦幻账号成长投资助手_等级生态库.sqlite3",
    "formulas": "梦幻账号成长投资助手_公式库.sqlite3",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def integrity(path: Path) -> str:
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def clone_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(
        f"file:{source.resolve().as_posix()}?mode=ro", uri=True
    ) as source_connection, sqlite3.connect(target) as target_connection:
        source_connection.backup(target_connection)


def table_count(path: Path, table: str) -> int:
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]) if exists else 0


def compact_result(result: Mapping[str, Any], elapsed: float) -> dict[str, Any]:
    context = dict(result.get("context") or {})
    debug = dict(result.get("analysis_debug") or {})
    response = str(result.get("response") or "")
    return {
        "route": (context.get("query_route") or {}).get("primary_type"),
        "blocked": bool(result.get("blocked")),
        "degraded": bool(result.get("degraded")),
        "cache_hit": bool(result.get("cache_hit")),
        "requested_model": (result.get("model_routing") or {}).get("requested_model")
        or result.get("model_name"),
        "actual_model": result.get("actual_model") or debug.get("actual_model")
        or result.get("model_name"),
        "usage": dict(result.get("usage") or {}),
        "elapsed_seconds": round(elapsed, 3),
        "response_length": len(response),
        "contains_internal_ids": any(
            token in response
            for token in ("snapshot_id", "document_id", "damage_stat", "item_level")
        ),
        "has_action_advice": any(
            token in response for token in ("【推荐方案】", "【提升优先级】", "【执行顺序】")
        ),
        "response": response,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", type=Path, default=ROOT / "data" / "production")
    parser.add_argument("--v4-root", type=Path, default=Path(r"E:\开发者\最终AI攻略知识库"))
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=ROOT / "artifacts" / "core_knowledge_advisor_v92_acceptance",
    )
    args = parser.parse_args()
    production = args.production.resolve()
    artifact_dir = args.artifact_dir.resolve()
    isolated = artifact_dir / "isolated_databases"
    if artifact_dir.exists():
        shutil.rmtree(artifact_dir)
    isolated.mkdir(parents=True)

    formal_paths = {key: production / name for key, name in DATABASES.items()}
    missing = [str(path) for path in formal_paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("正式数据库缺失：" + "；".join(missing))
    formal_before = {
        key: {"sha256": sha256(path), "integrity": integrity(path), "size": path.stat().st_size}
        for key, path in formal_paths.items()
    }
    for key, source in formal_paths.items():
        clone_database(source, isolated / DATABASES[key])

    paths = {key: isolated / name for key, name in DATABASES.items()}
    repository = GrowthRepository(paths["accounts"])
    analysis = AnalysisRepository(paths["analysis"])
    knowledge = KnowledgeRepository(
        paths["knowledge"], content_analysis_database_path=paths["content_analysis"]
    )
    runtime = RuntimeKnowledgeRepository(paths["runtime"])
    rules = GameRuleRepository(paths["rules"])
    catalog = GameKnowledgeCatalogService(paths["rules"])
    equipment = EquipmentKnowledgeService(
        paths["rules"], game_knowledge_catalog_service=catalog
    )
    behavior = UserBehaviorProfileService(analysis)
    guide_center = GuideCenterService(repository, knowledge, runtime, rules, analysis)
    guide_engine = GuideDecisionEngine(
        guide_center, repository, runtime, v4_root=args.v4_root.resolve()
    )
    guide_center.attach_decision_engine(guide_engine)
    advisor = AdvisorChatService(
        repository,
        analysis,
        knowledge,
        game_rule_repository=rules,
        runtime_repository=runtime,
        guide_decision_engine=guide_engine,
        equipment_knowledge_service=equipment,
        behavior_profile_service=behavior,
        game_knowledge_catalog_service=catalog,
    )

    groups = repository.list_groups()
    if not groups:
        raise RuntimeError("隔离库没有账号组合")
    group = max(groups, key=lambda row: int(row.get("account_count") or 0))
    group_id = int(group["group_id"])

    diagnostic = AccountDataDiagnosticService(repository).diagnose_group(group_id)
    diagnostic_summary = [
        {
            "slot_no": row.get("slot_no"),
            "character_name": row.get("character_name"),
            "read_status": row.get("read_status"),
            "ai_readable_percent": row.get("ai_readable_percent"),
            "person_missing": (row.get("person") or {}).get("missing_fields"),
            "equipment_count": (row.get("equipment") or {}).get("count"),
            "accessory_known": ((row.get("equipment") or {}).get("accessories") or {}).get("known"),
            "pet_count": (row.get("pets") or {}).get("count"),
            "cultivation_missing": (row.get("cultivation") or {}).get("missing_fields"),
        }
        for row in diagnostic.get("accounts") or []
    ]

    knowledge_questions = (
        "高级必杀是什么？",
        "吸血鬼资质和技能是什么？",
        "破血狂攻特技有什么效果？",
        "乌鸡国副本怎么做？",
    )
    knowledge_results: dict[str, Any] = {}
    for question in knowledge_questions:
        started = time.perf_counter()
        result = advisor.ask(group_id, question, output_mode="BOSS")
        knowledge_results[question] = compact_result(result, time.perf_counter() - started)

    quality = equipment.evaluate(
        {
            "item_name": "测试100级武器",
            "item_level": 100,
            "slot": "武器",
            "production_method": "强化",
            "damage_stat": 410,
            "hit": 480,
            "price_wan": 500,
        }
    )
    bargain = equipment.evaluate(
        {
            "item_name": "测试100级武器",
            "item_level": 100,
            "slot": "武器",
            "production_method": "强化",
            "damage_stat": 410,
            "hit": 480,
            "price_wan": 400,
            "market_median_wan": 500,
        }
    )

    decision_questions = {
        "team": "分析我的五开下一步最优先提升什么？",
        "investment": "500万游戏币应该怎么投入？",
        "activity": "今天我的五开适合做哪些任务和副本？",
        "equipment": "这把100级武器伤害410命中480，卖500万，适合买给哪个号？",
    }
    decision_results: dict[str, Any] = {}
    for key, question in decision_questions.items():
        started = time.perf_counter()
        result = advisor.ask(group_id, question, output_mode="BOSS")
        decision_results[key] = compact_result(result, time.perf_counter() - started)

    fact_store = ActivityFactStore(analysis)
    fact_store.sync_seed_facts()
    rule_store = ActivityRuleStore(analysis)
    rule_store.sync_default_rules()
    activity_update = DailyActivityUpdateService(fact_store, rule_store).ensure_updated(
        date.today(), trigger_type="V92_ISOLATED_ACCEPTANCE", force=True
    )
    reminders = ActivityReminderService(
        fact_store,
        rule_store,
        ActivityRecommendationEngine(repository, analysis),
        behavior,
    ).build(group_id, date.today())

    # Long-term behavior memory must remain confirmation-gated.
    behavior_candidates: list[dict[str, Any]] = []
    for index in range(3):
        behavior_candidates.extend(
            behavior.observe_message(
                group_id,
                "请详细分析这件装备是否适合我的账号，优先考虑性价比。",
                conversation_id="V92-ISOLATED",
                message_id=900000 + index,
            )
        )
    active_before = behavior.active_profiles(group_id)
    confirmed_profile = None
    if behavior_candidates:
        confirmed_profile = behavior.confirm(int(behavior_candidates[-1]["profile_id"]))
    active_after = behavior.active_profiles(group_id)

    coverage = catalog.coverage_report()
    source_count = table_count(paths["rules"], "game_knowledge_sources")
    entity_count = table_count(paths["rules"], "game_knowledge_entities")
    formal_after = {
        key: {"sha256": sha256(path), "integrity": integrity(path), "size": path.stat().st_size}
        for key, path in formal_paths.items()
    }
    formal_unchanged = formal_before == formal_after

    token_limits = []
    for item in decision_results.values():
        usage = item.get("usage") or {}
        prompt_tokens = int(
            usage.get("prompt_tokens") or usage.get("input_tokens") or 0
        )
        if prompt_tokens:
            token_limits.append(prompt_tokens <= 10000)

    roles = {
        "普通玩家": all(not row["blocked"] and row["response_length"] > 30 for row in knowledge_results.values()),
        "知识管理员": source_count >= 100 and entity_count >= 1200 and all(row.get("coverage_status") != "EMPTY" for row in coverage),
        "装备鉴定师": quality.get("attribute_quality_score") is not None
        and (quality.get("bargain_evaluation") or {}).get("status") == "INSUFFICIENT_PRICE_EVIDENCE"
        and (bargain.get("bargain_evaluation") or {}).get("status") == "POSSIBLE_BARGAIN",
        "五开顾问": all(
            row["response_length"] > 60 and row["has_action_advice"]
            for row in decision_results.values()
        ),
        "活动顾问": activity_update.get("status") in {"COMPLETED", "COMPLETED_WITH_WARNINGS"}
        and bool(reminders.get("today") or reminders.get("tomorrow")),
        "长期记忆安全员": not active_before and bool(behavior_candidates) and bool(active_after),
        "真实性审计员": all(not row["contains_internal_ids"] for row in knowledge_results.values()),
        "性能审计员": all(token_limits) if token_limits else True,
        "数据安全员": formal_unchanged and all(row["integrity"] == "ok" for row in formal_after.values()),
    }
    payload = {
        "schema": "mh_core_knowledge_advisor_v92_acceptance_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "production_read_only": True,
        "isolated_database_dir": str(isolated),
        "group": group,
        "knowledge_catalog": {
            "source_count": source_count,
            "entity_count": entity_count,
            "coverage": coverage,
            "queries": knowledge_results,
        },
        "account_diagnostic": {
            "average_readable_percent": diagnostic.get("average_readable_percent"),
            "accounts": diagnostic_summary,
        },
        "equipment_evaluation": {
            "without_market_reference": quality,
            "with_market_reference": bargain,
        },
        "advisor_decisions": decision_results,
        "daily_activity": {
            "update_status": activity_update.get("status"),
            "source_results": activity_update.get("source_results"),
            "today_activity_names": activity_update.get("today_activity_names"),
            "tomorrow_activity_names": activity_update.get("tomorrow_activity_names"),
            "reminder_today_count": len(reminders.get("today") or []),
            "reminder_tomorrow_count": len(reminders.get("tomorrow") or []),
            "safety": reminders.get("safety"),
        },
        "behavior_memory": {
            "candidate_count": len(behavior_candidates),
            "active_before_confirmation": len(active_before),
            "confirmed_profile_id": (confirmed_profile or {}).get("profile_id"),
            "active_after_confirmation": len(active_after),
        },
        "cross_role_validation": roles,
        "cross_role_passed": all(roles.values()),
        "formal_before": formal_before,
        "formal_after": formal_after,
        "formal_databases_unchanged": formal_unchanged,
    }
    output = artifact_dir / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "sources": source_count,
                "entities": entity_count,
                "formal_unchanged": formal_unchanged,
                "roles": roles,
                "passed": payload["cross_role_passed"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if payload["cross_role_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
