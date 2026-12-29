from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.architecture_v1 import QueryRouter
from mh_growth_assistant.data_environment import DATABASE_FILENAMES

from acceptance_v51_final_user_v7 import (
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    _build_advisor,
    _clone,
    _database_audit,
)


PRIOR_ACCEPTANCE = ROOT / "artifacts" / "v51_final_user_v7_latest.json"
CASES = (
    (
        "V7方案适配",
        "我的109五开适合执行终极方案V7吗？",
        "TEAM_ANALYSIS",
        ("DOCUMENT_ADAPTATION_ANALYSIS",),
    ),
    (
        "多账号优先级",
        "哪个账号最需要优先提升？",
        "TEAM_ANALYSIS",
        ("MULTI_ACCOUNT_PRIORITY",),
    ),
    (
        "仓库资源利用",
        "仓库里面哪些资源可以利用？",
        "INVESTMENT_ANALYSIS",
        ("ASSET_REFERENCE",),
    ),
    (
        "500万投入",
        "500万游戏币应该怎么投入？",
        "INVESTMENT_ANALYSIS",
        (),
    ),
    (
        "五开最大短板",
        "我的五开最大短板是什么？",
        "TEAM_ANALYSIS",
        (),
    ),
)


def _token_value(value: Any, key: str) -> int:
    if isinstance(value, Mapping):
        direct = value.get(key)
        if isinstance(direct, (int, float)):
            return int(direct)
        return max((_token_value(item, key) for item in value.values()), default=0)
    if isinstance(value, list):
        return max((_token_value(item, key) for item in value), default=0)
    return 0


def _prior_routes() -> dict[str, dict[str, Any]]:
    if not PRIOR_ACCEPTANCE.exists():
        return {}
    payload = json.loads(PRIOR_ACCEPTANCE.read_text(encoding="utf-8"))
    label_map = {
        "V7适配": "V7方案适配",
        "优先账号": "多账号优先级",
        "仓库资源": "仓库资源利用",
        "500万投入": "500万投入",
        "五开最大短板": "五开最大短板",
    }
    return {
        label_map[row["label"]]: {
            "route": row.get("actual_route"),
            "requested_model": row.get("requested_model"),
            "actual_model": row.get("actual_model"),
            "prompt_tokens": _token_value(row.get("usage") or {}, "prompt_tokens"),
            "elapsed_ms": row.get("elapsed_ms"),
        }
        for row in payload.get("ai_records") or []
        if row.get("label") in label_map
    }


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"v52_route_context_p0_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)

    formal_before = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    if not all(row["all_integrity_ok"] for row in formal_before.values()):
        raise RuntimeError("正式数据库完整性检查失败，停止验收")
    for key, file_name in DATABASE_FILENAMES.items():
        _clone(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    advisor, _accounts, _analysis, _behavior, _context_service = _build_advisor(
        clone_root
    )
    router = QueryRouter()
    prior = _prior_routes()
    conversation_id = advisor.memory_manager.latest_or_create_conversation(2)
    records: list[dict[str, Any]] = []
    for index, (label, question, expected_route, expected_modes) in enumerate(CASES, 1):
        print(f"REAL_CASE {index}/{len(CASES)} {label}", flush=True)
        route = router.route(question).as_dict()
        started = time.perf_counter()
        try:
            result = advisor.ask(
                2,
                question,
                conversation=[],
                conversation_id=conversation_id,
                model_preference="AUTO",
            )
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        context = dict(result.get("context") or {})
        debug = dict(result.get("analysis_debug") or {})
        usage = dict(result.get("usage") or {})
        actual_route = str(
            debug.get("route")
            or (context.get("query_route") or {}).get("primary_type")
            or ""
        )
        actual_modes = list(
            debug.get("analysis_modes")
            or (context.get("query_route") or {}).get("analysis_modes")
            or []
        )
        prompt_tokens = _token_value(usage, "prompt_tokens")
        completion_tokens = _token_value(usage, "completion_tokens")
        total_tokens = _token_value(usage, "total_tokens")
        requested_model = str(
            result.get("requested_model")
            or result.get("requested_model_name")
            or ""
        )
        actual_model = str(
            result.get("actual_model")
            or result.get("actual_model_name")
            or ""
        )
        response = str(result.get("response") or "")
        record = {
            "label": label,
            "question": question,
            "old": prior.get(label) or {},
            "new_router": route,
            "expected_route": expected_route,
            "expected_modes": list(expected_modes),
            "actual_route": actual_route,
            "actual_modes": actual_modes,
            "requested_model": requested_model,
            "actual_model": actual_model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "prompt_chars": int(result.get("prompt_chars") or 0),
            "elapsed_ms": elapsed_ms,
            "provider_content_received": bool(result.get("provider_content_received")),
            "final_answer_source": result.get("final_answer_source"),
            "snapshot_ids": debug.get("snapshot_ids") or [],
            "document_ids": debug.get("document_ids") or [],
            "document_adaptation_ids": debug.get("document_adaptation_ids") or [],
            "asset_reference_count": int(debug.get("asset_reference_count") or 0),
            "asset_price_reference_count": int(
                debug.get("asset_price_reference_count") or 0
            ),
            "planner_called": bool(debug.get("planner_called")),
            "context_stats": debug.get("analysis_context_summary") or {},
            "response_chars": len(response),
            "response_excerpt": response[:5000],
            "error": error,
        }
        record["route_pass"] = actual_route == expected_route
        record["mode_pass"] = all(mode in actual_modes for mode in expected_modes)
        record["model_trace_pass"] = bool(
            requested_model
            and actual_model
            and f"requested_model: {requested_model}" in response
            and f"actual_model: {actual_model}" in response
        )
        record["token_pass"] = bool(prompt_tokens and prompt_tokens < 10000)
        record["answer_pass"] = bool(response.strip() and not error)
        records.append(record)

    diagnostic_question = "详细分析每个账号还缺什么资料。"
    diagnostic_started = time.perf_counter()
    diagnostic = advisor.ask(
        2,
        diagnostic_question,
        conversation=[],
        conversation_id=conversation_id,
    )
    diagnostic_elapsed = int((time.perf_counter() - diagnostic_started) * 1000)
    diagnostic_record = {
        "question": diagnostic_question,
        "route": (diagnostic.get("analysis_debug") or {}).get("route"),
        "api_calls": int((diagnostic.get("usage") or {}).get("api_calls") or 0),
        "prompt_tokens": _token_value(diagnostic.get("usage") or {}, "prompt_tokens"),
        "elapsed_ms": diagnostic_elapsed,
        "response_chars": len(str(diagnostic.get("response") or "")),
        "pass": (
            (diagnostic.get("analysis_debug") or {}).get("route") == "ACCOUNT_DIAGNOSTIC"
            and int((diagnostic.get("usage") or {}).get("api_calls") or 0) == 0
        ),
    }

    formal_after = {
        "development": _database_audit(DEVELOPMENT_PRODUCTION),
        "installed": _database_audit(INSTALLED_PRODUCTION),
    }
    formal_unchanged = formal_before == formal_after
    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": "V5.2_ROUTE_CONTEXT_P0",
        "policy": "正式库全程只读；聊天、路由日志与缓存仅写入9库隔离副本",
        "prior_acceptance": str(PRIOR_ACCEPTANCE),
        "records": records,
        "diagnostic_record": diagnostic_record,
        "formal_before": formal_before,
        "formal_after": formal_after,
        "formal_databases_unchanged": formal_unchanged,
        "summary": {
            "case_count": len(records),
            "route_pass": sum(row["route_pass"] for row in records),
            "mode_pass": sum(row["mode_pass"] for row in records),
            "model_trace_pass": sum(row["model_trace_pass"] for row in records),
            "token_pass": sum(row["token_pass"] for row in records),
            "answer_pass": sum(row["answer_pass"] for row in records),
            "max_prompt_tokens": max((row["prompt_tokens"] for row in records), default=0),
            "diagnostic_pass": diagnostic_record["pass"],
            "formal_databases_unchanged": formal_unchanged,
        },
    }
    payload["pass"] = bool(
        formal_unchanged
        and diagnostic_record["pass"]
        and all(
            row["route_pass"]
            and row["mode_pass"]
            and row["model_trace_pass"]
            and row["token_pass"]
            and row["answer_pass"]
            for row in records
        )
    )
    output = artifact_root / "acceptance.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = ROOT / "artifacts" / "v52_route_context_p0_latest.json"
    shutil.copy2(output, latest)
    print(json.dumps({"pass": payload["pass"], **payload["summary"], "artifact": str(output)}, ensure_ascii=False, indent=2))
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
