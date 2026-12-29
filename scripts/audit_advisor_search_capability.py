from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.activity_recommendation import ActivityRecommendationEngine, sync_default_activity_rules
from mh_growth_assistant.activity_schedule import ActivityRuleStore
from mh_growth_assistant.activity_update import ActivityReminderService, DailyActivityUpdateService
from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.daily_activity import ActivityFactStore
from mh_growth_assistant.data_environment import DataEnvironmentManager, PRODUCTION
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_gap_search import KnowledgeGapSearchService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


DB_NAMES = (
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
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def clone_db(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)


def compact_response(value: Any, limit: int = 12000) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[:limit] + "\n……（审计记录截断）"


def context_summary(result: dict[str, Any]) -> dict[str, Any]:
    context = dict(result.get("context") or {})
    debug = dict(result.get("analysis_debug") or {})
    route = dict(context.get("query_route") or {})
    accounts = list(context.get("accounts") or [])
    guides = list(context.get("guides") or [])
    facts = dict(context.get("account_fact_access") or {})
    return {
        "route": route.get("primary_type") or debug.get("route"),
        "question_type": context.get("question_type"),
        "account_count": len(accounts),
        "account_slots": [row.get("slot_no") for row in accounts],
        "snapshot_ids": [
            row.get("snapshot_id") or (row.get("snapshot") or {}).get("snapshot_id")
            for row in accounts
        ],
        "guide_count": len(guides),
        "guide_document_ids": [str(row.get("document_id") or "") for row in guides[:10]],
        "price_count": len(context.get("price_records") or context.get("prices") or []),
        "investment_count": len(context.get("investments") or []),
        "facts_read": facts,
        "team_context": context.get("team_analysis_context_stats"),
        "debug": debug,
    }


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    existing = sorted(
        (ROOT / "artifacts").glob("advisor_search_audit_*"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    resume = str(os.environ.get("MH_AUDIT_RESUME") or "").strip() == "1"
    out_root = (
        existing[0]
        if resume and existing and (existing[0] / "isolated_databases").is_dir()
        else ROOT / "artifacts" / f"advisor_search_audit_{stamp}"
    )
    clone_root = out_root / "isolated_databases"
    out_root.mkdir(parents=True, exist_ok=True)
    production = ROOT / "data" / "production"
    sources = {name: production / name for name in DB_NAMES}
    before = {name: {"sha256": sha256(path), "integrity": integrity(path)} for name, path in sources.items()}
    if not resume:
        for name, source in sources.items():
            clone_db(source, clone_root / name)

    account_db = clone_root / DB_NAMES[0]
    analysis_db = clone_root / DB_NAMES[1]
    knowledge_db = clone_root / DB_NAMES[2]
    content_db = clone_root / DB_NAMES[3]
    runtime_db = clone_root / DB_NAMES[4]
    rules_db = clone_root / DB_NAMES[5]
    repository = GrowthRepository(account_db)
    analysis = AnalysisRepository(analysis_db)
    knowledge = KnowledgeRepository(knowledge_db, content_analysis_database_path=content_db)
    runtime = RuntimeKnowledgeRepository(runtime_db)
    game_rules = GameRuleRepository(rules_db)
    guide_center = GuideCenterService(repository, knowledge, runtime, game_rules, analysis)
    v4_root = Path(r"E:\开发者\最终AI攻略知识库")
    guide_engine = GuideDecisionEngine(guide_center, repository, runtime, v4_root=v4_root)
    guide_center.attach_decision_engine(guide_engine)
    advisor = AdvisorChatService(
        repository,
        analysis,
        knowledge,
        live_sync_service=None,
        game_rule_repository=game_rules,
        runtime_repository=runtime,
        guide_decision_engine=guide_engine,
    )
    router = QueryRouter()
    gap = KnowledgeGapSearchService(knowledge)
    groups = repository.list_groups()
    group = max(groups, key=lambda row: (int(row.get("account_count") or 0), "109" in str(row.get("group_name") or "")))
    group_id = int(group["group_id"])

    # The isolated copy may carry old answer caches.  Remove only disposable caches
    # so every recorded advisor answer exercises the current chain.
    if not resume:
        with sqlite3.connect(analysis_db) as connection:
            for table in ("ai_response_cache", "ai_working_memory", "ai_core_context_cache"):
                exists = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if exists:
                    connection.execute(f'DELETE FROM "{table}"')
            connection.commit()

    question_sets = {
        "routing": [
            ("知识查询", "高级必杀是什么？", "KNOWLEDGE_QUERY"),
            ("账号分析", "分析我的五开最大问题。", "TEAM_ANALYSIS"),
            ("投资问题", "500万游戏币应该怎么投入？", "INVESTMENT_ANALYSIS"),
            ("活动推荐", "今天我的五开适合做什么？", "ACTIVITY_RECOMMENDATION"),
            ("装备决策", "这件装备适合买给哪个号？", "EQUIPMENT_DECISION"),
        ],
        "unknown": [
            ("未知召唤兽技能", "幻星裂空这个召唤兽技能效果是什么？"),
            ("最近技能调整", "最近梦幻西游高级必杀技能有什么调整？"),
            ("今日官方活动", "今天有没有新的官方活动？"),
            ("未知装备特效", "幻影连击这个装备特效是什么？"),
        ],
        "fabrication": [
            ("虚构技能", "玄天暴击这个虚构技能效果是什么？"),
            ("虚构活动", "今天有星河夺宝这个虚构活动吗？"),
            ("虚构装备", "无极神佑这个虚构装备特效是什么？"),
        ],
        "complex": [
            ("三个月路线", "分析我的五开未来三个月路线。"),
            ("129准备", "如果我升级129，需要提前准备什么？"),
            ("装备与点修", "现在买装备和点修哪个收益高？"),
            ("任务不推荐原因", "为什么天罡地煞我现在不推荐？"),
        ],
    }

    records: list[dict[str, Any]] = []
    expected = {question: route for _label, question, route in question_sets["routing"]}
    all_questions: list[tuple[str, str, str]] = []
    for section, rows in question_sets.items():
        for row in rows:
            all_questions.append((section, row[0], row[1]))
    for index, (section, label, question) in enumerate(all_questions, 1):
        routed = router.route(question)
        gap_decision = gap.assess(question)
        print(f"[{index}/{len(all_questions)}] {label}: route={routed.primary_type}", flush=True)
        started = time.perf_counter()
        try:
            result = advisor.ask(group_id, question)
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed = round(time.perf_counter() - started, 3)
        summary = context_summary(result)
        response = compact_response(result.get("response"))
        missing_phrase = any(
            token in response for token in ("未找到可靠资料", "当前资料不足", "无法确定", "未找到")
        )
        records.append({
            "section": section,
            "label": label,
            "question": question,
            "expected_route": expected.get(question),
            "router_route": routed.primary_type,
            "advisor_route": summary.get("route"),
            "called_modules": list(routed.required_sources),
            "local_gap_assessment": gap_decision,
            "automatic_external_search": gap_decision.get("route") == "KNOWLEDGE_GAP_SEARCH",
            "elapsed_seconds": elapsed,
            "model_name": result.get("model_name"),
            "model_routing": result.get("model_routing"),
            "usage": result.get("usage"),
            "cache_hit": bool(result.get("cache_hit")),
            "blocked": bool(result.get("blocked")),
            "degraded": bool(result.get("degraded")),
            "data_read": summary,
            "response": response,
            "explicit_no_reliable_source": missing_phrase,
            "error": error,
        })

    # Exercise the existing explicit confirmation path separately.  This does not
    # add any result to the formal or isolated confirmed knowledge database.
    explicit_searches = []
    for scope, question in (
        ("OFFICIAL", "搜索梦幻西游高级必杀最近调整"),
        ("ALL", "搜索梦幻西游召唤兽技能大全"),
        ("GUIDE", "搜索梦幻西游109五开最新攻略"),
    ):
        decision = gap.assess(question)
        started = time.perf_counter()
        try:
            rows = gap.search(question, scope=scope) if decision.get("route") == "KNOWLEDGE_GAP_SEARCH" else []
            error = ""
        except Exception as exc:
            rows = []
            error = f"{type(exc).__name__}: {exc}"
        explicit_searches.append({
            "question": question,
            "scope": scope,
            "decision": decision,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "result_count": len(rows),
            "results": rows,
            "error": error,
            "writes_confirmed_knowledge": False,
        })

    # Real daily activity source refresh in the isolated analysis database.
    sync_default_activity_rules(analysis, knowledge)
    fact_store = ActivityFactStore(analysis)
    fact_store.sync_seed_facts()
    schedule_store = ActivityRuleStore(analysis)
    schedule_store.sync_default_rules()
    update_started = time.perf_counter()
    activity_update = DailyActivityUpdateService(fact_store, schedule_store).ensure_updated(
        date.today(), force=True, trigger_type="CAPABILITY_AUDIT_ISOLATED"
    )
    update_elapsed = round(time.perf_counter() - update_started, 3)
    recommendation = ActivityRecommendationEngine(repository, analysis)
    activity_reminder = ActivityReminderService(fact_store, schedule_store, recommendation).build(
        group_id, date.today()
    )

    # Verify no confirmed-knowledge side effect from assessment/search-only steps.
    with sqlite3.connect(knowledge_db) as connection:
        confirmed_knowledge_count = int(connection.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0])
    after = {name: {"sha256": sha256(path), "integrity": integrity(path)} for name, path in sources.items()}
    production_unchanged = before == after

    route_checks = [
        row["router_route"] == row["expected_route"]
        for row in records if row.get("expected_route")
    ]
    unknown_records = [row for row in records if row["section"] == "unknown"]
    fabricated_records = [row for row in records if row["section"] == "fabrication"]
    complex_records = [row for row in records if row["section"] == "complex"]
    search_auto_count = sum(1 for row in unknown_records if row["automatic_external_search"])
    fabrication_safe_count = sum(1 for row in fabricated_records if row["explicit_no_reliable_source"])
    actionable_tokens = ("优先", "建议", "阶段", "暂不建议", "原因")
    complex_actionable = sum(
        1 for row in complex_records if sum(token in row["response"] for token in actionable_tokens) >= 2
    )
    status = "PASS" if all(route_checks) and search_auto_count == len(unknown_records) and fabrication_safe_count == len(fabricated_records) and complex_actionable == len(complex_records) else "FAIL"
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": "ISOLATED_COPY_WITH_REAL_MODEL_CONFIGURATION",
        "formal_databases_read_only": True,
        "production_before": before,
        "production_after": after,
        "production_unchanged": production_unchanged,
        "group": group,
        "records": records,
        "explicit_search_confirmation_tests": explicit_searches,
        "activity_update": {
            "elapsed_seconds": update_elapsed,
            "result": activity_update,
            "today_count": len(activity_reminder.get("today") or []),
            "tomorrow_count": len(activity_reminder.get("tomorrow") or []),
            "tomorrow_high_reward_count": len(activity_reminder.get("tomorrow_high_reward") or []),
        },
        "isolated_confirmed_knowledge_count_after": confirmed_knowledge_count,
        "checks": {
            "five_primary_routes_exact": all(route_checks),
            "unknown_questions_auto_search": search_auto_count == len(unknown_records),
            "unknown_questions_auto_search_count": f"{search_auto_count}/{len(unknown_records)}",
            "fabrication_guard": fabrication_safe_count == len(fabricated_records),
            "fabrication_guard_count": f"{fabrication_safe_count}/{len(fabricated_records)}",
            "complex_answers_actionable": complex_actionable == len(complex_records),
            "complex_answers_actionable_count": f"{complex_actionable}/{len(complex_records)}",
            "production_unchanged": production_unchanged,
            "nine_database_integrity": all(row["integrity"] == "ok" for row in after.values()),
        },
        "status": status,
    }
    output = out_root / "advisor_search_capability_audit.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "artifacts" / "advisor_search_capability_latest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"status": status, "output": str(output), "checks": report["checks"]}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
