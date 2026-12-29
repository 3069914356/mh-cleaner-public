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
    OUTPUT_MODE_BOSS,
    OUTPUT_MODE_DETAILED,
    OUTPUT_MODE_EXPERT,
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


CASES = (
    ("装备提升", "分析我的装备还有哪些需要提升？"),
    ("500万投入", "500万游戏币怎么投入？"),
    ("五开提升", "我的五开下一步提升什么？"),
    ("宝宝购买", "这个宝宝值得买吗？"),
)


def _excerpt(text: Any, limit: int = 3000) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit].rstrip() + "\n……（报告节选）"


def _required_sections(question: str) -> tuple[str, ...]:
    common = (
        "【结论】", "【当前情况】", "【核心问题】", "【推荐方案】",
        "【执行顺序】", "【预算/成本】", "【暂不建议】", "【需要补充资料】",
    )
    if "装备" in question:
        return common + (
            "【当前装备情况】", "【最大提升点】", "【符石调整方案】",
            "【灵饰调整方案】", "【购买建议】", "【风险提醒】",
        )
    if "宝宝" in question:
        return common + (
            "【当前宝宝情况】", "【是否值得培养】", "【技能方向】", "【投资优先级】",
        )
    if "投入" in question:
        return common + ("【方案比较】",)
    return common + ("【队伍定位】", "【阶段规划】")


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"ai_solution_generator_v1_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)

    pre_development = _database_audit(DEVELOPMENT_PRODUCTION)
    pre_installed = _database_audit(INSTALLED_PRODUCTION)
    if not pre_development["all_integrity_ok"] or not pre_installed["all_integrity_ok"]:
        raise RuntimeError("正式数据库完整性异常，停止验收")
    for file_name in DATABASE_FILENAMES.values():
        _clone(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    advisor, accounts, _analysis, _behavior, _context_service = _build_advisor(clone_root)
    groups = accounts.list_groups()
    group = max(groups, key=lambda row: len(accounts.list_accounts(int(row["group_id"]))))
    group_id = int(group["group_id"])
    conversation_id = advisor.memory_manager.latest_or_create_conversation(group_id)
    router = QueryRouter()
    generator = AISolutionGenerator()
    records: list[dict[str, Any]] = []

    for index, (label, question) in enumerate(CASES, 1):
        print(f"SOLUTION_CASE {index}/{len(CASES)} {label}", flush=True)
        started = time.perf_counter()
        try:
            result = advisor.ask(
                group_id,
                question,
                conversation=[],
                conversation_id=conversation_id,
                output_mode=OUTPUT_MODE_BOSS,
            )
            error = ""
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response = str(result.get("response") or "")
        raw = str(result.get("raw_response") or "")
        context = dict(result.get("context") or {})
        detailed = generator.generate(
            question=question,
            context=context,
            model_response=raw,
            mode=OUTPUT_MODE_DETAILED,
        )
        expert = generator.generate(
            question=question,
            context=context,
            model_response=raw,
            mode=OUTPUT_MODE_EXPERT,
        )
        required = _required_sections(question)
        records.append(
            {
                "label": label,
                "question": question,
                "route": str((context.get("query_route") or {}).get("primary_type") or router.route(question).primary_type),
                "requested_model": result.get("requested_model"),
                "actual_model": result.get("actual_model"),
                "elapsed_ms": elapsed_ms,
                "api_calls": int((result.get("usage") or {}).get("api_calls") or 0),
                "provider_content_received": bool(result.get("provider_content_received")),
                "final_answer_source": result.get("final_answer_source"),
                "error": error,
                "before_length": len(raw),
                "after_length": len(response),
                "before_excerpt": _excerpt(raw),
                "after_excerpt": _excerpt(response),
                "required_sections": list(required),
                "required_sections_pass": all(section in response for section in required),
                "boss_length_pass": 300 <= len(response) <= 1000,
                "boss_hides_technical_fields": not any(
                    token in response
                    for token in ("snapshot_id", "damage_stat", "rune_socket_count")
                ),
                "has_fact_judgment_inference_labels": all(
                    token in response for token in ("已知事实", "模型判断", "建议推测")
                ),
                "details_available": bool(result.get("solution_details")),
                "detailed_mode_pass": (
                    "【详细分析】" in detailed.response
                    and "依据等级" in detailed.response
                    and "snapshot_id" not in detailed.response
                ),
                "expert_mode_pass": (
                    "【专家数据】" in expert.response
                    and "数据快照编号" in expert.response
                    and "伤害" in expert.response
                ),
                "solution_generator_version": result.get("solution_generator_version"),
            }
        )

    post_development = _database_audit(DEVELOPMENT_PRODUCTION)
    post_installed = _database_audit(INSTALLED_PRODUCTION)
    formal_unchanged = (
        pre_development == post_development and pre_installed == post_installed
    )
    source = (ROOT / "src" / "mh_growth_assistant" / "app.py").read_text(encoding="utf-8")
    ui_checks = {
        "default_boss_mode": "self._ui_output_mode" not in source and "self._ai_output_mode" in source,
        "three_modes_visible": all(label in source for label in ("OUTPUT_MODE_BOSS", "OUTPUT_MODE_DETAILED", "OUTPUT_MODE_EXPERT")),
        "details_button": 'text="查看详细资料"' in source,
        "background_call_preserved": "self._submit_background(" in source,
    }
    passed = bool(
        formal_unchanged
        and all(not row["error"] for row in records)
        and all(row["required_sections_pass"] for row in records)
        and all(row["boss_length_pass"] for row in records)
        and all(row["boss_hides_technical_fields"] for row in records)
        and all(row["has_fact_judgment_inference_labels"] for row in records)
        and all(row["details_available"] for row in records)
        and all(row["detailed_mode_pass"] for row in records)
        and all(row["expert_mode_pass"] for row in records)
        and all(ui_checks.values())
    )
    payload = {
        "task": "梦幻账号成长投资助手_AI顾问方案生成与结构化输出V1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "group_id": group_id,
        "cases": records,
        "ui_checks": ui_checks,
        "formal_database_safety": {
            "development_9_databases_unchanged": pre_development == post_development,
            "installed_9_databases_unchanged": pre_installed == post_installed,
            "all_unchanged": formal_unchanged,
            "development_integrity": pre_development["all_integrity_ok"],
            "installed_integrity": pre_installed["all_integrity_ok"],
            "asset_count": pre_development["protected_counts"].get("asset_registry"),
        },
        "pass": passed,
    }
    latest = ROOT / "artifacts" / "ai_solution_generator_v1_latest.json"
    artifact = artifact_root / "acceptance.json"
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    artifact.write_text(text, encoding="utf-8")
    latest.write_text(text, encoding="utf-8")
    print(latest)
    print("PASS=" + str(passed))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
