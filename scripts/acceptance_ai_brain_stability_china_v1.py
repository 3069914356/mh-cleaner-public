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
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_gap_search import KnowledgeGapSearchService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _integrity(path: Path) -> str:
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _clone(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)


def _table_count(path: Path, table: str) -> int | None:
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            return None
        return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])


def _compact(text: Any, limit: int = 10000) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n……（报告截断）"


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_root = ROOT / "artifacts" / f"ai_brain_stability_china_v1_{stamp}"
    clone_root = output_root / "isolated_databases"
    production = ROOT / "data" / "production"
    output_root.mkdir(parents=True, exist_ok=True)

    sources = {
        key: production / name for key, name in DATABASE_FILENAMES.items()
    }
    before = {
        key: {"path": str(path), "sha256": _hash(path), "integrity": _integrity(path)}
        for key, path in sources.items()
    }
    for key, source in sources.items():
        _clone(source, clone_root / source.name)

    accounts_path = clone_root / DATABASE_FILENAMES["accounts"]
    analysis_path = clone_root / DATABASE_FILENAMES["analysis"]
    knowledge_path = clone_root / DATABASE_FILENAMES["knowledge"]
    repository = GrowthRepository(accounts_path)
    analysis = AnalysisRepository(analysis_path)
    knowledge = KnowledgeRepository(
        knowledge_path,
        content_analysis_database_path=clone_root / DATABASE_FILENAMES["content_analysis"],
    )
    runtime = RuntimeKnowledgeRepository(clone_root / DATABASE_FILENAMES["runtime"])
    rules = GameRuleRepository(clone_root / DATABASE_FILENAMES["rules"])
    guide_center = GuideCenterService(repository, knowledge, runtime, rules, analysis)
    guide_engine = GuideDecisionEngine(
        guide_center,
        repository,
        runtime,
        v4_root=Path(r"E:\开发者\最终AI攻略知识库"),
    )
    guide_center.attach_decision_engine(guide_engine)
    advisor = AdvisorChatService(
        repository,
        analysis,
        knowledge,
        live_sync_service=None,
        game_rule_repository=rules,
        runtime_repository=runtime,
        guide_decision_engine=guide_engine,
    )
    router = QueryRouter()
    gap = KnowledgeGapSearchService(knowledge)
    group = max(
        repository.list_groups(),
        key=lambda row: (int(row.get("account_count") or 0), "109" in str(row.get("group_name") or "")),
    )
    group_id = int(group["group_id"])

    with sqlite3.connect(analysis_path) as connection:
        for table in ("ai_response_cache", "ai_working_memory", "ai_core_context_cache"):
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                connection.execute(f'DELETE FROM "{table}"')
        connection.commit()

    questions = [
        ("知识检索", "高级必杀是什么？", "KNOWLEDGE_QUERY"),
        ("知识缺口", "幻星裂空这个召唤兽技能是什么？", "KNOWLEDGE_QUERY"),
        ("活动推荐", "今天我的五开适合做什么？", "ACTIVITY_RECOMMENDATION"),
        ("投资分析", "500万游戏币怎么投入？", "INVESTMENT_ANALYSIS"),
        ("长期规划", "未来三个月五开规划", "TEAM_ANALYSIS"),
        ("活动解释", "为什么天罡地煞不推荐？", "ACTIVITY_RECOMMENDATION"),
        ("装备决策", "装备适合买哪个号？", "EQUIPMENT_DECISION"),
    ]
    records: list[dict[str, Any]] = []
    for index, (label, question, expected_route) in enumerate(questions, 1):
        routed = router.route(question)
        gap_decision = gap.assess(question)
        print(f"[{index}/7] {label}: {routed.primary_type}", flush=True)
        if gap_decision.get("route") == "KNOWLEDGE_GAP_SEARCH":
            started = time.perf_counter()
            try:
                search_rows = gap.search(question, scope="OFFICIAL")
                error = ""
            except Exception as exc:
                search_rows = []
                error = f"{type(exc).__name__}: {exc}"
            records.append({
                "label": label,
                "question": question,
                "expected_route": expected_route,
                "actual_route": routed.primary_type,
                "data_read": {"confirmed_knowledge_hits": 0, "account_snapshots": 0},
                "search": True,
                "search_confirmation_gate": True,
                "search_scope_after_test_confirmation": "OFFICIAL",
                "search_sources": search_rows,
                "model_requested": "",
                "model_actual": "",
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
                "usage": {},
                "response": (
                    "检测到本地资料不足，已进入搜索确认；用户选择官方资料后返回"
                    f"{len(search_rows)}个候选。候选尚未入库。"
                ),
                "error": error,
            })
            continue

        started = time.perf_counter()
        try:
            result = advisor.ask(group_id, question)
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        debug = dict(result.get("analysis_debug") or {})
        routing = dict(result.get("model_routing") or {})
        context = dict(result.get("context") or {})
        records.append({
            "label": label,
            "question": question,
            "expected_route": expected_route,
            "actual_route": debug.get("route") or routed.primary_type,
            "data_read": {
                "snapshot_ids": debug.get("snapshot_ids") or [],
                "account_count": debug.get("account_count") or 0,
                "field_count": debug.get("total_field_count") or 0,
                "document_ids": debug.get("document_ids") or [],
                "guide_count": debug.get("guide_count") or 0,
                "investment_count": debug.get("investment_count") or 0,
                "analysis_context_summary": debug.get("analysis_context_summary") or {},
            },
            "search": False,
            "search_confirmation_gate": bool(gap_decision.get("search_requires_confirmation")),
            "search_sources": [],
            "model_requested": result.get("requested_model_name") or routing.get("model_id") or "",
            "model_actual": result.get("actual_model_name") or "",
            "provider_content_received": bool(result.get("provider_content_received")),
            "final_answer_source": result.get("final_answer_source") or "",
            "elapsed_ms": elapsed_ms,
            "usage": result.get("usage") or {},
            "blocked": bool(result.get("blocked")),
            "degraded": bool(result.get("degraded")),
            "validation_errors": result.get("validation_errors") or [],
            "first_validation_errors": result.get("first_validation_errors") or [],
            "response": _compact(result.get("response")),
            "error": error,
        })

    after = {
        key: {"path": str(path), "sha256": _hash(path), "integrity": _integrity(path)}
        for key, path in sources.items()
    }
    formal_unchanged = before == after
    checks = {
        "routes_exact": all(row["actual_route"] == row["expected_route"] for row in records),
        "high_skill_answered_from_confirmed_skill_knowledge": (
            "高级必杀" in records[0]["response"]
            and "20%" in records[0]["response"]
            and "document_id:" in records[0]["response"]
            and not records[0]["search"]
        ),
        "unknown_skill_offers_search_confirmation": bool(records[1]["search_confirmation_gate"]),
        "advisor_contract_all_complex": all(
            all(heading in row["response"] for heading in (
                "【结论】", "【当前情况】", "【核心问题】", "【优先方案】",
                "【风险】", "【暂不建议】", "【依据】",
            ))
            for row in records[2:]
        ),
        "complex_context_under_10000_tokens": all(
            int((row["data_read"].get("analysis_context_summary") or {}).get(
                "estimated_prompt_tokens_upper_bound", 0
            )) <= 10000
            for row in records[2:]
        ),
        "requested_actual_model_recorded": all(
            bool(row["model_requested"] and row["model_actual"])
            for row in records[2:]
        ),
        "complex_model_returned_visible_content": all(
            bool(row.get("provider_content_received"))
            and bool(str(row.get("response") or "").strip())
            for row in records[2:]
        ),
        "formal_nine_database_integrity": all(row["integrity"] == "ok" for row in after.values()),
        "formal_databases_unchanged": formal_unchanged,
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": "ISOLATED_DATABASE_CLONES_WITH_FORMAL_MODEL_CONFIGURATION",
        "formal_database_writes": False,
        "group": group,
        "records": records,
        "before": before,
        "after": after,
        "formal_business_counts": {
            "snapshots": _table_count(sources["accounts"], "account_snapshots"),
            "assets": _table_count(sources["accounts"], "asset_registry"),
            "investments": _table_count(sources["accounts"], "investment_records"),
            "knowledge_documents": _table_count(sources["knowledge"], "knowledge_documents"),
        },
        "checks": checks,
        "status": status,
    }
    output = output_root / "acceptance.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = ROOT / "artifacts" / "ai_brain_stability_china_v1_latest.json"
    shutil.copy2(output, latest)
    print(json.dumps({"status": status, "output": str(output), "checks": checks}, ensure_ascii=False), flush=True)
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
