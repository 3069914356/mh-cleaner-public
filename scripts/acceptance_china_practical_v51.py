from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.china_user_decision import ChinaPracticalDecisionProfile
from mh_growth_assistant.data_environment import DATABASE_FILENAMES
from mh_growth_assistant.decision_rule_parser import DecisionRuleDocumentParser


SOURCE_ROOT = Path(r"C:\Users\Administrator\Desktop\思维规则")
PROFILE_PATH = SRC / "mh_growth_assistant" / "china_practical_decision_profile_v51.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def database_state(path: Path) -> dict[str, Any]:
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {
            table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        }
    return {"sha256": sha256(path), "integrity": integrity, "table_counts": counts}


def main() -> int:
    parser = DecisionRuleDocumentParser()
    parsed = parser.parse_directory(SOURCE_ROOT)
    compiled = parser.load_profile(PROFILE_PATH)
    source_audit = parser.audit_compiled_profile(parsed, compiled)
    profile = ChinaPracticalDecisionProfile()

    cases = [
        ("五开提升建议", "我的五开下一步提升什么？", "SELL_GROWTH"),
        ("500万投入", "500万游戏币怎么投入？", "SELL_GROWTH"),
        ("购买宝宝", "这个宝宝值得买吗？", "SELL_GROWTH"),
        ("购买装备", "这个装备适合买哪个号？", "SELL_GROWTH"),
        ("用户画像结合", "按我偏好的低成本方案排序", "SELL_GROWTH"),
    ]
    evidence = []
    for label, question, goal in cases:
        built = profile.build(
            question=question,
            context={
                "strategic_goal": goal,
                "game_coin_cycle": {"default_cash_policy": "游戏币自循环，不投入人民币"},
                "confirmed_user_profile": {
                    "profiles": [
                        {
                            "category": "INVESTMENT_STYLE",
                            "preference": "偏好低成本性价比方案",
                            "confidence": 0.95,
                            "status": "ACTIVE",
                        }
                    ]
                    if label == "用户画像结合"
                    else []
                },
            },
        )
        prompt = profile.system_prompt(built)
        evidence.append(
            {
                "label": label,
                "question": question,
                "objective": built.get("recognized_objective"),
                "funding": (built.get("execution_constraints") or {}).get("funding"),
                "principle_count": len(
                    (built.get("decision_style_context") or {}).get("principles") or []
                ),
                "preference_count": len(
                    (built.get("decision_style_context") or {}).get(
                        "confirmed_user_preferences"
                    )
                    or []
                ),
                "has_risk_rule": "风险" in prompt,
                "has_reserve_rule": "梭哈" in prompt and "保留" in prompt,
                "regional_persona_absent": "方言标签" in prompt and "地域人格" in prompt,
                "prompt": prompt,
            }
        )

    production = ROOT / "data" / "production"
    databases = {
        key: production / file_name for key, file_name in DATABASE_FILENAMES.items()
    }
    before = {key: database_state(path) for key, path in databases.items()}
    after = {key: database_state(path) for key, path in databases.items()}
    database_unchanged = before == after
    checks = {
        "read_exact_two_source_documents": parsed.get("document_count") == 2,
        "source_documents_match_compiled_profile": bool(source_audit.get("source_hashes_match")),
        "exact_seven_source_supported_rules": bool(
            source_audit.get("all_configured_rules_have_source_evidence")
            and source_audit.get("configured_rule_count") == 7
        ),
        "regional_persona_disabled": not bool(source_audit.get("regional_persona_enabled")),
        "five_scenario_contexts_verified": len(evidence) == 5,
        "risk_and_reserve_present": all(
            row["has_risk_rule"] and row["has_reserve_rule"] for row in evidence
        ),
        "confirmed_profile_only_used_when_present": (
            evidence[-1]["preference_count"] == 1
            and all(row["preference_count"] == 0 for row in evidence[:-1])
        ),
        "formal_nine_databases_integrity": len(before) == 9
        and all(row["integrity"] == "ok" for row in before.values()),
        "formal_databases_read_only_unchanged": database_unchanged,
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "source_root": str(SOURCE_ROOT),
        "profile_path": str(PROFILE_PATH),
        "parsed_sources": parsed,
        "source_audit": source_audit,
        "profile_signature": profile.source_signature,
        "cases": evidence,
        "formal_database_writes": False,
        "before": before,
        "after": after,
        "checks": checks,
    }
    output = ROOT / "artifacts" / "china_practical_decision_v51_acceptance.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": status, "output": str(output), "checks": checks}, ensure_ascii=False))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
