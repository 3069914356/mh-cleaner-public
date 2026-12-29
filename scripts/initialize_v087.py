from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.account_diagnostics import AccountDataDiagnosticService
from mh_growth_assistant.ai_memory import AIMemoryManager
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.formula_database import FORMULA_DATABASE, FormulaRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.level_strategy import LEVEL_STRATEGY_DATABASE, LevelStrategyRepository
from mh_growth_assistant.repository import GrowthRepository


def main() -> int:
    production = PROJECT / "data" / "production"
    account_path = production / "梦幻账号成长投资助手.sqlite3"
    analysis_path = production / "梦幻账号成长投资助手_分析库.sqlite3"
    knowledge_path = production / "梦幻账号成长投资助手_资料库.sqlite3"
    content_path = production / "梦幻账号成长投资助手_资料分析库.sqlite3"
    account = GrowthRepository(account_path)
    analysis = AnalysisRepository(analysis_path)
    knowledge = KnowledgeRepository(knowledge_path, content_analysis_database_path=content_path)
    groups = account.list_groups()
    group = max(groups, key=lambda item: len(account.list_accounts(int(item["group_id"]))))
    group_id = int(group["group_id"])

    memory = AIMemoryManager(account, analysis).ensure_long_term_memory(group_id)
    level_repository = LevelStrategyRepository(production / LEVEL_STRATEGY_DATABASE, knowledge_path)
    level_result = level_repository.synchronize()
    formula_repository = FormulaRepository(production / FORMULA_DATABASE, knowledge_path)
    formula_result = formula_repository.collect_local_candidates()
    diagnostic = AccountDataDiagnosticService(account).diagnose_group(group_id)

    integrity = {}
    for path in sorted(production.glob("*.sqlite3")):
        with sqlite3.connect(path) as connection:
            integrity[path.name] = connection.execute("PRAGMA integrity_check").fetchone()[0]
    payload = {
        "group_id": group_id,
        "group_name": group.get("group_name"),
        "current_snapshot_ids": memory["account_facts"].get("snapshot_ids") or [],
        "long_term_memory_hit": memory["memory_hit"],
        "level_strategy": level_result,
        "formula_candidates": formula_result,
        "diagnostic": diagnostic,
        "integrity": integrity,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if all(value == "ok" for value in integrity.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())

