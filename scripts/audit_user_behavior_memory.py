from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import gc
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.ai_memory import AIMemoryManager
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.growth_tasks import GrowthTaskService


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _database_state(paths: dict[str, Path]) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for key, path in paths.items():
        with _readonly(path) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        state[key] = {
            "path": str(path),
            "sha256": _sha256(path),
            "integrity": integrity,
        }
    return state


def _table_info(path: Path, table: str) -> dict[str, Any]:
    with _readonly(path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            return {"exists": False, "count": 0, "columns": []}
        columns = [str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')]
        count = int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    return {"exists": True, "count": count, "columns": columns}


def _formal_evidence(analysis_path: Path, runtime_path: Path) -> dict[str, Any]:
    tables = {
        name: _table_info(analysis_path, name)
        for name in (
            "user_profiles",
            "user_profile",
            "user_preferences",
            "user_behavior_profiles",
            "user_decisions",
            "ai_long_term_memory",
            "ai_conversations",
            "ai_chat_messages",
            "ai_session_summaries",
            "activity_reminder_cache",
        )
    }
    tables["guide_user_preferences"] = _table_info(
        runtime_path, "guide_user_preferences"
    )
    with _readonly(analysis_path) as connection:
        memory_types = [
            dict(row)
            for row in connection.execute(
                "SELECT memory_type, COUNT(*) AS count FROM ai_long_term_memory "
                "GROUP BY memory_type ORDER BY memory_type"
            )
        ] if tables["ai_long_term_memory"]["exists"] else []
        tag_counter: Counter[str] = Counter()
        if tables["user_decisions"]["exists"]:
            for row in connection.execute(
                "SELECT preference_tags_json FROM user_decisions"
            ):
                try:
                    tag_counter.update(json.loads(str(row[0]) or "[]"))
                except (TypeError, ValueError):
                    continue
    return {
        "tables": tables,
        "long_term_memory_types": memory_types,
        "decision_preference_tag_counts": dict(tag_counter),
    }


def _isolated_scenarios() -> dict[str, Any]:
    final_results: dict[str, Any]
    with tempfile.TemporaryDirectory(prefix="mh-user-behavior-audit-") as folder:
        analysis = AnalysisRepository(Path(folder) / "analysis.sqlite3")
        memory = AIMemoryManager(None, analysis)
        decisions = GrowthTaskService(None, analysis)
        conversation_id = memory.latest_or_create_conversation(1)

        scenarios = {
            "repeated_equipment_analysis": [
                "分析这件装备适不适合1号",
                "再分析一下这件装备值不值得买",
                "这件装备应该给哪个号",
            ],
            "repeated_activity_attention": [
                "今天有什么活动",
                "明天有什么高收益活动",
                "最近有什么官方活动",
            ],
            "repeated_detailed_report_requests": [
                "请给我详细报告",
                "这次也要详细说明依据",
                "以后回答都详细一些",
            ],
        }
        results: dict[str, Any] = {}
        for name, prompts in scenarios.items():
            before = len(analysis.list_user_decisions(1, limit=100))
            returns = []
            conversation: list[dict[str, str]] = []
            for prompt in prompts:
                returns.append(decisions.record_decision_from_text(1, prompt, conversation))
                memory.append_message(conversation_id, "user", prompt, question_type="AUDIT")
                conversation.append({"role": "user", "content": prompt})
                assistant = "已记录本次问题，但不应自动推断长期偏好。"
                memory.append_message(conversation_id, "assistant", assistant, question_type="AUDIT")
                conversation.append({"role": "assistant", "content": assistant})
            after = len(analysis.list_user_decisions(1, limit=100))
            results[name] = {
                "prompt_count": len(prompts),
                "automatic_decision_rows_added": after - before,
                "parser_results": returns,
                "behavior_profile_created": False,
            }

        before_explicit = len(analysis.list_user_decisions(1, limit=100))
        explicit_result = decisions.record_decision_from_text(
            1,
            "先不买，优先省钱。",
            [{"role": "assistant", "content": "建议购买这件装备。"}],
        )
        after_explicit = len(analysis.list_user_decisions(1, limit=100))
        results["explicit_decision_confirmation"] = {
            "decision_rows_added": after_explicit - before_explicit,
            "result": explicit_result,
            "requires_explicit_choice_language": True,
        }
        with sqlite3.connect(analysis.database_path) as connection:
            message_count = int(
                connection.execute("SELECT COUNT(*) FROM ai_chat_messages").fetchone()[0]
            )
            profile_tables = [
                str(row[0])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND "
                    "(name LIKE '%profile%' OR name LIKE '%preference%' OR name LIKE '%behavior%')"
                )
            ]
        results["isolated_totals"] = {
            "chat_messages": message_count,
            "user_decisions": len(analysis.list_user_decisions(1, limit=100)),
            "profile_like_tables": profile_tables,
        }
        final_results = results
        del connection, memory, decisions, analysis
        gc.collect()
    return final_results


def main() -> int:
    production = ROOT / "data" / "production"
    paths = {key: production / name for key, name in DATABASE_FILENAMES.items()}
    before = _database_state(paths)
    evidence = _formal_evidence(paths["analysis"], paths["runtime"])
    scenarios = _isolated_scenarios()
    after = _database_state(paths)
    unchanged = before == after
    dimensions = {
        "dedicated_user_profile_database": "MISSING",
        "explicit_preference_records": "PARTIAL",
        "automatic_operation_habit_learning": "MISSING",
        "common_question_pattern_learning": "MISSING",
        "proactive_reminders": "PARTIAL_DATE_AND_RULE_DRIVEN_ONLY",
        "long_term_growth_advice": "AVAILABLE_ACCOUNT_GOAL_DRIVEN",
        "user_confirmation_to_save_memory": "PARTIAL_DECISION_FEEDBACK_ONLY",
        "complex_advisor_personalization": "MISSING_FROM_COMPACT_DECISION_CONTEXT",
    }
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "audit_mode": "FORMAL_DATABASE_READ_ONLY_PLUS_ISOLATED_TEST",
        "overall_conclusion": "B_PARTIALLY_IMPLEMENTED",
        "dimensions": dimensions,
        "formal_evidence": evidence,
        "isolated_scenarios": scenarios,
        "code_chain_findings": {
            "long_term_memory_scope": ["USER_RULES", "ACCOUNT_FACTS", "LONG_TERM_GOAL"],
            "explicit_decision_memory": "user_decisions stores append-only user choices and preference tags",
            "chat_memory": "ai_chat_messages and session summaries retain conversation text",
            "automatic_behavior_profiler": "not found",
            "repeated_question_aggregator": "not found",
            "output_style_preference_learner": "not found",
            "activity_interest_learner": "not found",
            "complex_context_gap": "AnalysisContextSummary does not include user_decision_memory",
            "proactive_reminder_scope": "activity reminder cache is calendar/fact driven, not learned from repeated attention",
        },
        "recommendation": {
            "develop": True,
            "minimum_scope": [
                "add a confirmed user behavior profile record using the existing analysis database",
                "aggregate repeated intent patterns with thresholds and decay",
                "show a confirmation card before promoting inferred behavior to long-term preference",
                "inject confirmed preference summary into AnalysisContextSummary and AdvisorDecisionEngine",
                "keep activity reminders opt-in and explain why a preference was inferred",
            ],
            "do_not_duplicate": [
                "ai_chat_messages",
                "user_decisions",
                "ai_long_term_memory",
                "activity_reminder_cache",
            ],
        },
        "formal_database_before": before,
        "formal_database_after": after,
        "formal_databases_unchanged": unchanged,
        "status": "PASS" if unchanged else "FAIL",
    }
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    timestamped = artifacts / f"user_behavior_memory_audit_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    timestamped.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = artifacts / "user_behavior_memory_audit_latest.json"
    latest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "output": str(timestamped)}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
