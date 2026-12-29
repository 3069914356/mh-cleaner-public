from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.batch_import import BatchImportService
from mh_growth_assistant.formula_database import FormulaRepository
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.level_strategy import LevelStrategyRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


FILES = {
    "accounts": "梦幻账号成长投资助手.sqlite3",
    "knowledge": "梦幻账号成长投资助手_资料库.sqlite3",
    "analysis": "梦幻账号成长投资助手_分析库.sqlite3",
    "batch": "梦幻账号成长投资助手_导入库.sqlite3",
    "content": "梦幻账号成长投资助手_资料分析库.sqlite3",
    "runtime": "梦幻账号成长投资助手_实时知识库.sqlite3",
    "rules": "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "formula": "梦幻账号成长投资助手_公式库.sqlite3",
    "level": "梦幻账号成长投资助手_等级生态库.sqlite3",
}


def inspect_database(path: Path) -> dict:
    with sqlite3.connect(path) as connection:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts = {
            table: int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            for table in tables
        }
        assets: list[str] = []
        if "asset_registry" in tables:
            assets = [
                str(row[0])
                for row in connection.execute("SELECT asset_id FROM asset_registry ORDER BY asset_id")
            ]
        return {"integrity": integrity, "counts": counts, "asset_ids": assets}


def inspect_root(root: Path) -> dict:
    return {
        key: inspect_database(root / file_name)
        for key, file_name in FILES.items()
    }


def migrate(root: Path) -> None:
    paths = {key: root / file_name for key, file_name in FILES.items()}
    growth = GrowthRepository(paths["accounts"])
    knowledge = KnowledgeRepository(
        paths["knowledge"], content_analysis_database_path=paths["content"]
    )
    analysis = AnalysisRepository(paths["analysis"])
    BatchImportService(
        paths["batch"], growth, knowledge,
        content_analysis_database_path=paths["content"],
        analysis_repository=analysis,
    )
    RuntimeKnowledgeRepository(paths["runtime"])
    GameRuleRepository(paths["rules"])
    FormulaRepository(paths["formula"], paths["knowledge"])
    LevelStrategyRepository(paths["level"], paths["knowledge"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--migrate", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    baseline = args.baseline.resolve() if args.baseline else root
    before = inspect_root(baseline)
    if args.migrate:
        migrate(root)
    after = inspect_root(root)
    changed_counts: dict[str, dict] = {}
    for key in FILES:
        before_counts = before[key]["counts"]
        after_counts = after[key]["counts"]
        changes = {
            table: {"before": before_counts.get(table, 0), "after": after_counts.get(table, 0)}
            for table in sorted(set(before_counts) | set(after_counts))
            if before_counts.get(table, 0) != after_counts.get(table, 0)
        }
        if changes:
            changed_counts[key] = changes
    result = {
        "root": str(root),
        "baseline": str(baseline),
        "database_count": len(FILES),
        "all_integrity_ok": all(item["integrity"].lower() == "ok" for item in after.values()),
        "integrity": {key: value["integrity"] for key, value in after.items()},
        "asset_ids_unchanged": before["accounts"]["asset_ids"] == after["accounts"]["asset_ids"],
        "asset_id_count_before": len(before["accounts"]["asset_ids"]),
        "asset_id_count_after": len(after["accounts"]["asset_ids"]),
        "changed_counts": changed_counts,
        "before": {key: value["counts"] for key, value in before.items()},
        "after": {key: value["counts"] for key, value in after.items()},
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["all_integrity_ok"] or not result["asset_ids_unchanged"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
