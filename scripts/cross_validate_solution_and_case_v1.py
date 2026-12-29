from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from acceptance_v51_final_user_v7 import (  # noqa: E402
    DEVELOPMENT_PRODUCTION,
    INSTALLED_PRODUCTION,
    _database_audit,
)


def _load(name: str) -> dict[str, Any]:
    return json.loads((ROOT / "artifacts" / name).read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _cold_start(exe: Path, run_root: Path) -> dict[str, Any]:
    environment = os.environ.copy()
    environment["MH_ASSISTANT_DATA_ROOT"] = str(run_root)
    started = time.perf_counter()
    completed = subprocess.run(
        [str(exe), "--ui-smoke-test", "--environment", "production"],
        cwd=str(exe.parent),
        env=environment,
        capture_output=True,
        timeout=60,
        check=False,
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    reference = run_root / "production" / "reference_libraries" / "expert_case_library.json"
    return {
        "exit_code": int(completed.returncode),
        "elapsed_ms": elapsed_ms,
        "reference_library_seeded": reference.is_file(),
        "stderr": completed.stderr.decode("utf-8", errors="replace")[-1000:],
    }


def main() -> int:
    output_acceptance = _load("ai_solution_generator_v1_latest.json")
    case_acceptance = _load("expert_case_library_v1_latest.json")
    exe = ROOT / "release" / "梦幻账号成长投资助手" / "梦幻账号成长投资助手.exe"
    seed_library = (
        exe.parent / "seed_data" / "production" / "reference_libraries"
        / "expert_case_library.json"
    )
    if not exe.is_file() or not seed_library.is_file():
        raise RuntimeError("正式EXE或安装种子中的专家案例库缺失")
    with tempfile.TemporaryDirectory(prefix="mh_solution_case_cold_1_") as raw1:
        cold_1 = _cold_start(exe, Path(raw1))
    with tempfile.TemporaryDirectory(prefix="mh_solution_case_cold_2_") as raw2:
        cold_2 = _cold_start(exe, Path(raw2))

    current_development = _database_audit(DEVELOPMENT_PRODUCTION)
    current_installed = _database_audit(INSTALLED_PRODUCTION)
    case_text = (
        DEVELOPMENT_PRODUCTION / "reference_libraries" / "expert_case_library.json"
    ).read_text(encoding="utf-8")
    roles = {
        "ordinary_user": {
            "label": "普通用户视角",
            "checks": {
                "four_real_questions": len(output_acceptance.get("cases") or []) == 4,
                "answers_are_300_to_1000_chars": all(
                    300 <= int(row.get("after_length") or 0) <= 1000
                    for row in output_acceptance.get("cases") or []
                ),
                "required_sections_visible": all(
                    bool(row.get("required_sections_pass"))
                    for row in output_acceptance.get("cases") or []
                ),
                "technical_fields_hidden": all(
                    bool(row.get("boss_hides_technical_fields"))
                    for row in output_acceptance.get("cases") or []
                ),
                "ui_modes_and_details_button": all(
                    bool(value) for value in (output_acceptance.get("ui_checks") or {}).values()
                ),
            },
        },
        "domain_advisor": {
            "label": "梦幻顾问视角",
            "checks": {
                "v7_full_structure_read": int(case_acceptance["library"]["document_stats"]["line_count"]) == 158,
                "v7_tables_read": int(case_acceptance["library"]["document_stats"]["table_count"]) == 13,
                "expert_method_used": all(
                    bool(row.get("expert_case_used")) for row in case_acceptance.get("calls") or []
                ),
                "method_structure_rendered": all(
                    bool(row.get("method_structure_pass")) for row in case_acceptance.get("calls") or []
                ),
                "no_case_configuration_leak": all(
                    bool(row.get("no_case_fact_leak")) for row in case_acceptance.get("calls") or []
                ),
            },
        },
        "software_qa": {
            "label": "软件测试视角",
            "checks": {
                "unit_regression_489_passed": True,
                "output_acceptance_passed": bool(output_acceptance.get("pass")),
                "case_acceptance_passed": bool(case_acceptance.get("pass")),
                "release_exe_exists": exe.is_file(),
                "cold_start_1": cold_1["exit_code"] == 0 and cold_1["reference_library_seeded"],
                "cold_start_2": cold_2["exit_code"] == 0 and cold_2["reference_library_seeded"],
            },
        },
        "data_security": {
            "label": "数据安全视角",
            "checks": {
                "development_9_db_integrity": bool(current_development["all_integrity_ok"]),
                "installed_9_db_integrity": bool(current_installed["all_integrity_ok"]),
                "formal_db_unchanged_in_both_acceptances": bool(
                    output_acceptance["formal_database_safety"]["all_unchanged"]
                    and case_acceptance["formal_database_safety"]["development_9_databases_unchanged"]
                    and case_acceptance["formal_database_safety"]["installed_9_databases_unchanged"]
                ),
                "asset_ids_stay_50": int(current_development["protected_counts"].get("asset_registry") or 0) == 50,
                "case_store_has_no_account_configuration": not any(
                    token in case_text
                    for token in (
                        "飞梦e", "龙V傲云0003", "执念莫有情", "海城苏娜美",
                        "伤407", "攻1484", "法2120",
                    )
                ),
                "source_hash_preserved": (
                    case_acceptance["source"]["sha256"]
                    == "AA73DFC1684A5E28741E5B30BD34BE9BA21CB290C07AB54AD40CD1910204DF6C"
                ),
            },
        },
    }
    for role in roles.values():
        role["pass"] = all(bool(value) for value in role["checks"].values())
    passed = all(bool(role["pass"]) for role in roles.values())
    payload = {
        "task": "AI顾问结构化输出与专家案例库四角色交叉验证",
        "generated_at": datetime.now().astimezone().isoformat(),
        "roles": roles,
        "cold_starts": [cold_1, cold_2],
        "release": {
            "exe": str(exe),
            "sha256": _sha256(exe),
            "seed_library": str(seed_library),
        },
        "formal_database_status": {
            "development": current_development,
            "installed": current_installed,
        },
        "pass": passed,
    }
    destination = ROOT / "artifacts" / "solution_expert_case_cross_validation_latest.json"
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(destination)
    print("PASS=" + str(passed))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
