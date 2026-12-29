from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import time
from datetime import datetime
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _clone(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with _readonly(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def _integrity(path: Path) -> str:
    with _readonly(path) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _compact(text: Any, limit: int = 9000) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n……（验收记录截断）"


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    production = ROOT / "data" / "production"
    artifact_root = ROOT / "artifacts" / f"weihai_archive_v3_ai_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)
    formal_paths = {
        key: production / file_name for key, file_name in DATABASE_FILENAMES.items()
    }
    before_hashes = {key: _sha256(path) for key, path in formal_paths.items()}
    before_integrity = {key: _integrity(path) for key, path in formal_paths.items()}
    if not all(value == "ok" for value in before_integrity.values()):
        raise RuntimeError("正式9库完整性检查失败")
    for key, source in formal_paths.items():
        _clone(source, clone_root / source.name)

    accounts = GrowthRepository(clone_root / DATABASE_FILENAMES["accounts"])
    analysis = AnalysisRepository(clone_root / DATABASE_FILENAMES["analysis"])
    knowledge = KnowledgeRepository(
        clone_root / DATABASE_FILENAMES["knowledge"],
        content_analysis_database_path=clone_root / DATABASE_FILENAMES["content_analysis"],
    )
    runtime = RuntimeKnowledgeRepository(clone_root / DATABASE_FILENAMES["runtime"])
    rules = GameRuleRepository(clone_root / DATABASE_FILENAMES["rules"])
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
    china_profile = ChinaUserDecisionProfile()
    context_service = AIAdvisorContextService(
        accounts,
        StructuredAccountAPI(accounts),
        daily,
        behavior,
        growth_route_planner=growth_route,
        investment_dashboard_service=InvestmentDashboardService(accounts, analysis, runtime),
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
        advisor_context_service=context_service,
    )
    group_id = 2
    current_snapshot_ids = [
        int(accounts.get_latest_snapshot(int(row["account_id"]))["snapshot_id"])
        for row in accounts.list_accounts(group_id)
    ]
    expected_snapshot_ids = [89, 90, 91, 92, 93, 94]
    cases = [
        ("账号完整资料", "查询1号执念莫有情完整资料。"),
        ("五开最大短板", "分析我的五开最大短板。"),
        ("推荐原因", "为什么推荐提升这个方向？"),
        ("装备宝宝优先", "我现在应该优先提升装备还是宝宝？"),
        ("升级路线", "分析我的五开从109到129的成长路线。"),
        ("仓库资源", "查询仓库是否有可利用资源，并说明自用还是出售。"),
        ("资料不足改善", "详细分析六个账号当前已有资料和仍缺少的资料。"),
    ]
    router = QueryRouter()
    conversation_id = advisor.memory_manager.latest_or_create_conversation(group_id)
    conversation: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []
    for index, (label, question) in enumerate(cases, 1):
        print(f"[{index}/{len(cases)}] {label}", flush=True)
        started = time.perf_counter()
        try:
            result = advisor.ask(
                group_id,
                question,
                conversation=conversation,
                conversation_id=conversation_id,
            )
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response = str(result.get("response") or "")
        context = dict(result.get("context") or {})
        debug = dict(result.get("analysis_debug") or {})
        used_ids = list(
            context.get("all_snapshot_ids")
            or debug.get("snapshot_ids")
            or (context.get("team_bundle") or {}).get("snapshot_ids")
            or []
        )
        records.append(
            {
                "label": label,
                "question": question,
                "router": router.route(question).primary_type,
                "actual_route": debug.get("route")
                or (context.get("query_route") or {}).get("primary_type")
                or "",
                "used_snapshot_ids": used_ids,
                "requested_model": result.get("requested_model_name"),
                "actual_model": result.get("actual_model_name"),
                "provider_content_received": bool(result.get("provider_content_received")),
                "final_answer_source": result.get("final_answer_source"),
                "usage": result.get("usage") or {},
                "elapsed_ms": elapsed_ms,
                "response_length": len(response),
                "response": _compact(response),
                "blocked": bool(result.get("blocked")),
                "error": error,
            }
        )
        conversation.extend(
            [
                {"role": "user", "content": question},
                {"role": "assistant", "content": response},
            ]
        )

    after_hashes = {key: _sha256(path) for key, path in formal_paths.items()}
    after_integrity = {key: _integrity(path) for key, path in formal_paths.items()}
    nonempty = all(row["response_length"] > 0 and not row["error"] for row in records)
    provider_cases = sum(bool(row["provider_content_received"]) for row in records)
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "production_root": str(production),
        "isolated_clone_root": str(clone_root),
        "current_snapshot_ids": current_snapshot_ids,
        "expected_snapshot_ids": expected_snapshot_ids,
        "records": records,
        "provider_case_count": provider_cases,
        "formal_database_integrity_before": before_integrity,
        "formal_database_integrity_after": after_integrity,
        "formal_database_hashes_unchanged": before_hashes == after_hashes,
        "pass": bool(
            current_snapshot_ids == expected_snapshot_ids
            and nonempty
            and provider_cases >= 1
            and before_hashes == after_hashes
            and all(value == "ok" for value in after_integrity.values())
        ),
    }
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "artifacts" / "weihai_archive_v3_ai_latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "pass": payload["pass"],
                "snapshot_ids": current_snapshot_ids,
                "provider_case_count": provider_cases,
                "nonempty_responses": sum(row["response_length"] > 0 for row in records),
                "formal_database_hashes_unchanged": payload["formal_database_hashes_unchanged"],
                "artifact": str(output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
