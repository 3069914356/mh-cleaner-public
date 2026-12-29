from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.advisor_chat import AdvisorChatService
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.behavior_profiles import UserBehaviorProfileService
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.knowledge_gap_search import KnowledgeGapSearchService
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.v8_advisor import LongTermMemoryCenterService


PRODUCTION = ROOT / "data" / "production"
OUT = ROOT / "artifacts" / "v923" / "user_fixes"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clone(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


class InvalidEquipmentModel:
    def __init__(self) -> None:
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, _profile, _api_key, messages, on_delta=None):
        self.calls.append(list(messages))
        return {
            "content": "【结论】只输出无依据字段。",
            "response_model": "isolated-invalid-model",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    isolated = OUT / "isolated"
    if isolated.exists():
        shutil.rmtree(isolated)
    isolated.mkdir(parents=True)
    formal_before = {name: sha256(PRODUCTION / name) for name in DATABASE_NAMES}
    for name in DATABASE_NAMES:
        clone(PRODUCTION / name, isolated / name)

    repository = GrowthRepository(isolated / DATABASE_NAMES[0])
    analysis = AnalysisRepository(isolated / DATABASE_NAMES[2])
    knowledge = KnowledgeRepository(
        isolated / DATABASE_NAMES[1],
        content_analysis_database_path=isolated / DATABASE_NAMES[4],
    )
    rules = GameRuleRepository(isolated / DATABASE_NAMES[6])
    group = max(repository.list_groups(), key=lambda row: int(row.get("account_count") or 0))
    group_id = int(group["group_id"])

    advisor = AdvisorChatService(
        repository,
        analysis,
        knowledge,
        game_rule_repository=rules,
        client_factory=lambda: model,
    )
    advisor.invalidate_analysis_caches(group_id)

    missing_question = "现在我的五开账号还有哪些账号没有角色的属性？"
    missing = advisor.ask(group_id, missing_question, output_mode="BOSS")

    equipment_question = (
        "分析我的装备分配情况，有没有不合理的地方？我现有所有角色带的装备，"
        "有没有不合理的地方？把不合理的地方指出来，或者你重新分配。"
    )
    gap_decision = KnowledgeGapSearchService(knowledge).assess(equipment_question)
    analysis.get_model_profile = lambda *_args, **_kwargs: {
        "current_version_id": 1,
        "model_name": "isolated-equipment-model",
        "api_base_url": "https://example.invalid/v1",
        "temperature": 0.1,
        "max_output_tokens": 1400,
        "timeout_seconds": 30,
        "retry_count": 0,
        "extra_parameters": {},
    }
    analysis.get_model_api_key = lambda *_args, **_kwargs: "sk-isolated"
    model = InvalidEquipmentModel()
    equipment = advisor.ask(group_id, equipment_question, output_mode="BOSS")
    prompt = "\n".join(
        str(item.get("content") or "") for item in (model.calls[0] if model.calls else [])
    )

    memory_service = LongTermMemoryCenterService(
        analysis, UserBehaviorProfileService(analysis)
    )
    memory = memory_service.build(group_id)
    formal_after = {name: sha256(PRODUCTION / name) for name in DATABASE_NAMES}

    checks = {
        "missing_route_local": (
            (missing.get("analysis_debug") or {}).get("route") == "ACCOUNT_DIAGNOSTIC"
            and int((missing.get("usage") or {}).get("api_calls") or 0) == 0
        ),
        "missing_accounts_correct": all(
            name in str(missing.get("response") or "")
            for name in ("1号执念莫有情", "2号龙V傲云0003", "5号曼歌引情ε")
        ),
        "equipment_does_not_search": (
            gap_decision.get("route") == "ADVISOR"
            and not gap_decision.get("search_requires_confirmation")
        ),
        "equipment_route": (
            (equipment.get("analysis_debug") or {}).get("route") == "EQUIPMENT_DECISION"
            and "EQUIPMENT_REALLOCATION" in (
                (equipment.get("analysis_debug") or {}).get("analysis_modes") or []
            )
        ),
        "equipment_prompt_complete_and_bounded": (
            "EQUIPMENT_REALLOCATION_CONTEXT_V1" in prompt
            and prompt.count("已知数字") >= 38
            and len(prompt) < 15000
        ),
        "equipment_fallback_concise": (
            "5个参战号共38件当前装备" in str(equipment.get("response") or "")
            and "方案A：零人民币方案" not in str(equipment.get("response") or "")
            and "【预算/成本】" not in str(equipment.get("response") or "")
            and len(str(equipment.get("response") or "")) < 1800
        ),
        "memory_rules_visible": len(memory.get("system_user_rules") or []) >= 10,
        "memory_history_visible": len(memory.get("requirement_history") or []) >= 2,
        "formal_databases_unchanged": formal_before == formal_after,
    }
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "passed": all(checks.values()),
        "group_id": group_id,
        "checks": checks,
        "missing_attribute": {
            "route": (missing.get("analysis_debug") or {}).get("route"),
            "api_calls": int((missing.get("usage") or {}).get("api_calls") or 0),
            "response": missing.get("response"),
        },
        "equipment_reallocation": {
            "route": (equipment.get("analysis_debug") or {}).get("route"),
            "analysis_modes": (equipment.get("analysis_debug") or {}).get("analysis_modes"),
            "prompt_chars": len(prompt),
            "prompt_equipment_rows": prompt.count("已知数字"),
            "response_chars": len(str(equipment.get("response") or "")),
            "response": equipment.get("response"),
            "knowledge_gap_decision": gap_decision,
        },
        "long_term_memory": {
            "system_rule_count": len(memory.get("system_user_rules") or []),
            "requirement_history_count": len(memory.get("requirement_history") or []),
            "system_rule_titles": [
                row.get("title") for row in (memory.get("system_user_rules") or [])
            ],
        },
        "formal_database_hashes_unchanged": formal_before == formal_after,
        "formal_database_count": len(formal_before),
    }
    (OUT / "acceptance.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
