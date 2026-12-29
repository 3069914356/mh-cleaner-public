from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.ai_solution_generator import (  # noqa: E402
    AI_SOLUTION_GENERATOR_VERSION,
    BOSS_FORBIDDEN_FIELDS,
    OUTPUT_MODE_BOSS,
    AISolutionGenerator,
)
from mh_growth_assistant.architecture_v1 import QueryRouter  # noqa: E402
from mh_growth_assistant.data_environment import DATABASE_FILENAMES  # noqa: E402

from acceptance_v51_final_user_v7 import (  # noqa: E402
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    _build_advisor,
    _clone,
    _database_audit,
)


QUESTION = "我的符石组合还没有真正配好，详细分析一下。"
REQUIRED_HEADINGS = (
    "【结论】", "【当前装备情况】", "【最大提升点】",
    "【符石调整方案】", "【灵饰调整方案】", "【购买建议】",
    "【执行顺序】", "【风险提醒】",
)


def _excerpt(value: Any, limit: int = 4000) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "\n……（验收节选）"


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"ai_solution_filter_route_v12_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)

    pre_development = _database_audit(DEVELOPMENT_PRODUCTION)
    pre_installed = _database_audit(INSTALLED_PRODUCTION)
    if not pre_development["all_integrity_ok"] or not pre_installed["all_integrity_ok"]:
        raise RuntimeError("正式数据库完整性异常，停止验收")
    for file_name in DATABASE_FILENAMES.values():
        _clone(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    advisor, accounts, _analysis, _behavior, _context_service = _build_advisor(clone_root)
    group = max(
        accounts.list_groups(),
        key=lambda row: len(accounts.list_accounts(int(row["group_id"]))),
    )
    group_id = int(group["group_id"])
    conversation_id = advisor.memory_manager.latest_or_create_conversation(group_id)

    started = time.perf_counter()
    first = advisor.ask(
        group_id,
        QUESTION,
        conversation=[],
        conversation_id=conversation_id,
        output_mode=OUTPUT_MODE_BOSS,
    )
    first_elapsed_ms = int((time.perf_counter() - started) * 1000)
    response = str(first.get("response") or "")
    context = dict(first.get("context") or {})
    route = str(
        (context.get("query_route") or {}).get("primary_type")
        or QueryRouter().route(QUESTION).primary_type
    )

    started = time.perf_counter()
    second = advisor.ask(
        group_id,
        QUESTION,
        conversation=[],
        conversation_id=conversation_id,
        output_mode=OUTPUT_MODE_BOSS,
    )
    second_elapsed_ms = int((time.perf_counter() - started) * 1000)

    partial_context = dict(context)
    partial_context["_solution_partial"] = True
    partial_context["unconfirmed_data_gaps"] = [
        "当前符石组合",
        "灵饰属性",
        "可靠价格样本",
    ]
    partial = AISolutionGenerator().generate(
        question="这个账号资料不足，怎么优化装备？",
        context=partial_context,
        model_response="snapshot_id:47 damage_stat=380 document_id:DOC-109",
        mode=OUTPUT_MODE_BOSS,
    )

    source = (ROOT / "src" / "mh_growth_assistant" / "app.py").read_text(
        encoding="utf-8"
    )
    post_development = _database_audit(DEVELOPMENT_PRODUCTION)
    post_installed = _database_audit(INSTALLED_PRODUCTION)
    formal_unchanged = (
        pre_development == post_development and pre_installed == post_installed
    )
    record = {
        "question": QUESTION,
        "route": route,
        "analysis_modes": list(
            (context.get("query_route") or {}).get("analysis_modes") or []
        ),
        "requested_model": first.get("requested_model"),
        "actual_model": first.get("actual_model"),
        "first_elapsed_ms": first_elapsed_ms,
        "first_api_calls": int((first.get("usage") or {}).get("api_calls") or 0),
        "provider_content_received": bool(first.get("provider_content_received")),
        "response_length": len(response),
        "response_excerpt": _excerpt(response),
        "required_headings_pass": all(item in response for item in REQUIRED_HEADINGS),
        "forbidden_fields_absent": all(
            item not in response for item in BOSS_FORBIDDEN_FIELDS
        ),
        "details_available": bool(first.get("solution_details")),
        "second_elapsed_ms": second_elapsed_ms,
        "second_cache_hit": bool(second.get("cache_hit")),
        "second_api_calls": int((second.get("usage") or {}).get("api_calls") or 0),
        "cache_response_identical": str(second.get("response") or "") == response,
        "cache_forbidden_fields_absent": all(
            item not in str(second.get("response") or "")
            for item in BOSS_FORBIDDEN_FIELDS
        ),
    }
    partial_headings = [
        line for line in partial.response.splitlines() if line.startswith("【")
    ]
    partial_record = {
        "response": partial.response,
        "response_length": len(partial.response),
        "headings": partial_headings,
        "three_section_format": partial_headings
        == ["【当前判断】", "【缺少资料】", "【补充后】"],
        "no_known_fact_dump": "snapshot_id" not in partial.response
        and "damage_stat" not in partial.response,
    }
    ui_checks = {
        "boss_default": "OUTPUT_MODE_BOSS" in source,
        "details_button": 'text="查看详细资料"' in source,
        "background_call_preserved": "self._submit_background(" in source,
    }
    passed = bool(
        route == "EQUIPMENT_DECISION"
        and "AI_SOLUTION_GENERATOR" in record["analysis_modes"]
        and record["required_headings_pass"]
        and record["forbidden_fields_absent"]
        and record["details_available"]
        and record["second_cache_hit"]
        and record["second_api_calls"] == 0
        and record["cache_response_identical"]
        and record["cache_forbidden_fields_absent"]
        and partial_record["three_section_format"]
        and partial_record["no_known_fact_dump"]
        and all(ui_checks.values())
        and formal_unchanged
    )
    payload = {
        "task": "梦幻账号成长投资助手_AI顾问输出过滤与方案路由优化V1.2",
        "generated_at": datetime.now().astimezone().isoformat(),
        "solution_generator_version": AI_SOLUTION_GENERATOR_VERSION,
        "group_id": group_id,
        "main_case": record,
        "partial_case": partial_record,
        "ui_checks": ui_checks,
        "formal_database_safety": {
            "development_9_databases_unchanged": pre_development == post_development,
            "installed_9_databases_unchanged": pre_installed == post_installed,
            "development_integrity": pre_development["all_integrity_ok"],
            "installed_integrity": pre_installed["all_integrity_ok"],
            "asset_count": pre_development["protected_counts"].get("asset_registry"),
        },
        "pass": passed,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    artifact = artifact_root / "acceptance.json"
    latest = ROOT / "artifacts" / "ai_solution_filter_route_v12_latest.json"
    artifact.write_text(text, encoding="utf-8")
    latest.write_text(text, encoding="utf-8")
    print(latest)
    print("PASS=" + str(passed))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
