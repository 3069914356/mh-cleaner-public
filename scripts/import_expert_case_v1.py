from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.ai_solution_generator import OUTPUT_MODE_BOSS  # noqa: E402
from mh_growth_assistant.expert_case_library import ExpertCaseLibrary  # noqa: E402

from acceptance_v51_final_user_v7 import (  # noqa: E402
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    V7_DOCUMENT,
    _build_advisor,
    _clone,
    _database_audit,
)
from mh_growth_assistant.data_environment import DATABASE_FILENAMES  # noqa: E402


QUESTIONS = (
    "如何分析我的五开装备提升？",
    "如何制定五开提升计划？",
)


def _copy_library(source: Path, destination_root: Path) -> Path:
    destination = destination_root / "reference_libraries" / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return destination


def main() -> int:
    if not V7_DOCUMENT.is_file():
        raise FileNotFoundError(f"指定专家案例原始文件不存在：{V7_DOCUMENT}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_root = ROOT / "artifacts" / f"expert_case_library_v1_{stamp}"
    clone_root = artifact_root / "isolated_databases"
    artifact_root.mkdir(parents=True, exist_ok=True)

    pre_development = _database_audit(DEVELOPMENT_PRODUCTION)
    pre_installed = _database_audit(INSTALLED_PRODUCTION)
    if not pre_development["all_integrity_ok"] or not pre_installed["all_integrity_ok"]:
        raise RuntimeError("正式数据库完整性异常，停止专家案例导入")
    for file_name in DATABASE_FILENAMES.values():
        _clone(DEVELOPMENT_PRODUCTION / file_name, clone_root / file_name)

    development_library = ExpertCaseLibrary(
        DEVELOPMENT_PRODUCTION / "reference_libraries" / "expert_case_library.json"
    )
    imported = development_library.import_v7_case(V7_DOCUMENT)
    installed_library = ExpertCaseLibrary(
        INSTALLED_PRODUCTION / "reference_libraries" / "expert_case_library.json"
    )
    installed_imported = installed_library.import_v7_case(V7_DOCUMENT)
    installed_library_path = installed_library.library_path

    isolated_library_path = _copy_library(
        development_library.library_path, clone_root
    )
    advisor, accounts, _analysis, _behavior, _context_service = _build_advisor(clone_root)
    advisor.expert_case_library = ExpertCaseLibrary(isolated_library_path)
    group = max(
        accounts.list_groups(),
        key=lambda row: len(accounts.list_accounts(int(row["group_id"]))),
    )
    group_id = int(group["group_id"])
    conversation_id = advisor.memory_manager.latest_or_create_conversation(group_id)
    calls: list[dict[str, Any]] = []
    for question in QUESTIONS:
        started = time.perf_counter()
        result = advisor.ask(
            group_id,
            question,
            conversation=[],
            conversation_id=conversation_id,
            output_mode=OUTPUT_MODE_BOSS,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response = str(result.get("response") or "")
        reference = dict(result.get("expert_case_reference") or {})
        calls.append(
            {
                "question": question,
                "route": str((result.get("context") or {}).get("query_route", {}).get("primary_type") or ""),
                "requested_model": result.get("requested_model"),
                "actual_model": result.get("actual_model"),
                "elapsed_ms": elapsed_ms,
                "expert_case_id": reference.get("case_id"),
                "expert_case_used": bool(reference),
                "method_structure_pass": all(
                    heading in response
                    for heading in (
                        "【结论】", "【当前情况】", "【问题分析】", "【优化方案】",
                        "【执行顺序】", "【预算/成本】", "【风险提醒】", "【需要确认】",
                    )
                ),
                "no_case_fact_leak": not any(
                    token in response
                    for token in (
                        "伤407", "攻1484", "法2120", "愤怒腰带", "试剑石9×2",
                        "行云流水(绿黄红紫)",
                    )
                ),
                "response_length": len(response),
                "response_excerpt": response[:3500],
            }
        )

    library_payload = json.loads(
        development_library.library_path.read_text(encoding="utf-8")
    )
    library_text = json.dumps(library_payload, ensure_ascii=False)
    source_fact_isolation = not any(
        token in library_text
        for token in ("飞梦e", "龙V傲云0003", "执念莫有情", "海城苏娜美", "伤407", "攻1484", "法2120")
    )
    post_development = _database_audit(DEVELOPMENT_PRODUCTION)
    post_installed = _database_audit(INSTALLED_PRODUCTION)
    databases_unchanged = (
        pre_development == post_development and pre_installed == post_installed
    )
    cases = development_library.list_cases()
    view_test = {
        "query": "查看案例库",
        "case_count": len(cases),
        "case_names": [row.get("case_name") for row in cases],
        "v7_is_expert_case": all(row.get("source_type") == "EXPERT_CASE" for row in cases),
        "v7_is_not_account_fact": source_fact_isolation,
    }
    passed = bool(
        databases_unchanged
        and source_fact_isolation
        and len(cases) == 1
        and all(row["expert_case_used"] for row in calls)
        and all(row["method_structure_pass"] for row in calls)
        and all(row["no_case_fact_leak"] for row in calls)
    )
    payload = {
        "task": "梦幻账号成长投资助手_专家方案案例库导入V1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "source": {
            "path": str(V7_DOCUMENT),
            "file_name": V7_DOCUMENT.name,
            "sha256": imported["source_file_sha256"],
            "archived_file": imported["archived_file"],
        },
        "library": {
            "development_path": str(development_library.library_path),
            "installed_path": str(installed_library_path),
            "installed_archive": installed_imported["archived_file"],
            "case_count": len(cases),
            "case_id": imported["case_id"],
            "tags": imported["tags"],
            "applicable_scenarios": imported["applicable_scenarios"],
            "document_stats": imported["analysis_method"]["extraction_evidence"],
            "source_fact_isolation": source_fact_isolation,
        },
        "calls": calls,
        "view_case_library_test": view_test,
        "formal_database_safety": {
            "development_9_databases_unchanged": pre_development == post_development,
            "installed_9_databases_unchanged": pre_installed == post_installed,
            "all_integrity_ok": pre_development["all_integrity_ok"] and pre_installed["all_integrity_ok"],
            "asset_count": pre_development["protected_counts"].get("asset_registry"),
        },
        "pass": passed,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    artifact = artifact_root / "acceptance.json"
    latest = ROOT / "artifacts" / "expert_case_library_v1_latest.json"
    artifact.write_text(text, encoding="utf-8")
    latest.write_text(text, encoding="utf-8")
    print(latest)
    print("PASS=" + str(passed))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
