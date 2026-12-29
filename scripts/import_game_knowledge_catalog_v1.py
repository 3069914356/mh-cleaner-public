from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.data_environment import (  # noqa: E402
    PRODUCTION,
    TEST,
    DataEnvironmentManager,
)
from mh_growth_assistant.game_knowledge_catalog import GameKnowledgeCatalogService  # noqa: E402
from mh_growth_assistant.game_rule_database import GameRuleRepository  # noqa: E402


PRODUCTION_CONFIRMATION = "正式导入游戏知识目录"


def main() -> int:
    parser = argparse.ArgumentParser(description="导入来源绑定的梦幻西游游戏知识目录")
    parser.add_argument("--environment", choices=(TEST, PRODUCTION), default=TEST)
    parser.add_argument("--official", action="store_true", help="读取受控的网易官方资料清单")
    parser.add_argument("--local-reviewed", action="append", default=[], help="导入用户确认的本地Markdown结构化资料")
    parser.add_argument("--confirm", default="", help="正式环境二次确认文字")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "artifacts" / "core_knowledge_closure" / "game_knowledge_import.json",
    )
    args = parser.parse_args()
    if not args.official and not args.local_reviewed:
        parser.error("至少选择--official或--local-reviewed")
    if args.environment == PRODUCTION and args.confirm != PRODUCTION_CONFIRMATION:
        parser.error(f"正式环境确认文字必须是：{PRODUCTION_CONFIRMATION}")

    manager = DataEnvironmentManager(ROOT / "data")
    manager.ensure_layout()
    paths = manager.paths_for(args.environment)
    before = manager.status_check(args.environment)
    backup = manager.backup_environment(
        args.environment,
        reason="统一游戏知识目录V1正式导入前备份",
    )
    GameRuleRepository(paths.rules)
    service = GameKnowledgeCatalogService(paths.rules)
    result: dict[str, object] = {
        "schema": "mh_game_knowledge_catalog_import_v1",
        "environment": args.environment,
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "backup": backup,
        "official": None,
        "local_reviewed": [],
    }
    if args.official:
        result["official"] = service.import_official_catalog()
    for raw_path in args.local_reviewed:
        result["local_reviewed"].append(
            service.import_reviewed_local_markdown(Path(raw_path))
        )
    result["coverage"] = service.refresh_coverage()
    result["after"] = manager.status_check(args.environment)
    result["before"] = before
    result["completed_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "environment": args.environment,
        "output": str(args.output.resolve()),
        "backup": backup["backup_path"],
        "official_sources": len((result.get("official") or {}).get("sources") or []),
        "official_failures": len((result.get("official") or {}).get("failures") or []),
        "local_sources": len(result["local_reviewed"]),
        "coverage": result["coverage"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

