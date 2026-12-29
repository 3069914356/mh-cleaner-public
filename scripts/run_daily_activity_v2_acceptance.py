from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.activity_recommendation import (
    ActivityRecommendationEngine,
    sync_default_activity_rules,
)
from mh_growth_assistant.activity_schedule import ActivityRuleStore
from mh_growth_assistant.activity_update import (
    ActivityReminderService,
    DailyActivityUpdateService,
)
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.daily_activity import ActivityFactStore, DailyActivityService
from mh_growth_assistant.data_environment import DataEnvironmentManager, PRODUCTION
from mh_growth_assistant.game_rule_database import GameRuleRepository
from mh_growth_assistant.guide_center import GuideCenterService
from mh_growth_assistant.guide_decision import GuideDecisionEngine
from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.runtime_database import RuntimeKnowledgeRepository


ALLOWED_ANALYSIS_TABLES = {
    "analysis_meta",
    "activity_rules",
    "activity_recommendation_runs",
    "activity_recommendation_results",
    "activity_facts",
    "activity_guide_links",
    "activity_daily_cache",
    "activity_fact_audit",
    "activity_schedule_rules",
    "activity_search_sources",
    "activity_update_runs",
    "activity_reminder_cache",
}


def _value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"blob": value.hex()}
    return value


def _table_hash(connection: sqlite3.Connection, table: str) -> str:
    digest = hashlib.sha256()
    columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
    quoted = ",".join(f'"{name}"' for name in columns)
    rows = connection.execute(f'SELECT {quoted} FROM "{table}"').fetchall()
    material = [json.dumps([_value(value) for value in row], ensure_ascii=False, sort_keys=True) for row in rows]
    for row in sorted(material):
        digest.update(row.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def audit_database(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {
            "path": str(path),
            "integrity": integrity,
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "tables": {
                table: {
                    "count": int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]),
                    "hash": _table_hash(connection, table),
                }
                for table in tables
            },
        }
    finally:
        connection.close()


def backup_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_connection = sqlite3.connect(source)
    target_connection = sqlite3.connect(target)
    try:
        source_connection.backup(target_connection)
    finally:
        target_connection.close()
        source_connection.close()


def main() -> None:
    now = datetime.now().astimezone()
    today = now.date()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    artifacts = ROOT / "artifacts"
    backup_root = artifacts / f"daily_activity_v2_backup_{stamp}"
    output = artifacts / f"daily_activity_v2_acceptance_{stamp}.json"
    paths = DataEnvironmentManager(ROOT / "data").paths_for(PRODUCTION)
    databases = {
        "accounts": paths.accounts,
        "knowledge": paths.knowledge,
        "analysis": paths.analysis,
        "batch_import": paths.batch_import,
        "content_analysis": paths.content_analysis,
        "runtime": paths.runtime,
        "rules": paths.rules,
        "level_strategy": paths.level_strategy,
        "formulas": paths.formulas,
    }
    before = {name: audit_database(path) for name, path in databases.items()}
    for name, path in databases.items():
        backup_database(path, backup_root / path.name)
    backup_audit = {
        name: audit_database(backup_root / path.name) for name, path in databases.items()
    }
    if not all(row["integrity"] == "ok" for row in backup_audit.values()):
        raise RuntimeError("正式写入前备份完整性检查失败")

    account_repository = GrowthRepository(paths.accounts)
    knowledge_repository = KnowledgeRepository(
        paths.knowledge, content_analysis_database_path=paths.content_analysis
    )
    analysis_repository = AnalysisRepository(paths.analysis)
    rule_sync = sync_default_activity_rules(analysis_repository, knowledge_repository)
    fact_store = ActivityFactStore(analysis_repository)
    fact_seed = fact_store.sync_seed_facts()
    schedule_store = ActivityRuleStore(analysis_repository)
    schedule_sync = schedule_store.sync_default_rules()
    facts_before_update = len(fact_store.list_facts())
    update_service = DailyActivityUpdateService(fact_store, schedule_store)
    update = update_service.ensure_updated(today, force=True, trigger_type="FORMAL_ACCEPTANCE")

    groups = account_repository.list_groups()
    group = max(
        groups,
        key=lambda row: (
            "威海卫" in str(row.get("group_name") or row.get("server_name") or ""),
            int(row.get("account_count") or 0),
        ),
    )
    group_id = int(group["group_id"])
    recommendation_engine = ActivityRecommendationEngine(
        account_repository, analysis_repository
    )
    reminder = ActivityReminderService(
        fact_store, schedule_store, recommendation_engine
    ).build(group_id, today)

    # Run the real GuideDecisionEngine against copied databases.  Some repository
    # constructors intentionally synchronize defaults, so they must not be used
    # against formal runtime/rule stores during a read-only chain acceptance.
    v4_root = Path(r"E:\开发者\最终AI攻略知识库")
    with tempfile.TemporaryDirectory(prefix="daily-activity-chain-") as sandbox_text:
        sandbox = Path(sandbox_text)
        copied = {}
        for name in ("accounts", "knowledge", "analysis", "content_analysis", "runtime", "rules"):
            copied[name] = sandbox / databases[name].name
            backup_database(databases[name], copied[name])
        sandbox_accounts = GrowthRepository(copied["accounts"])
        sandbox_analysis = AnalysisRepository(copied["analysis"])
        sandbox_knowledge = KnowledgeRepository(
            copied["knowledge"],
            content_analysis_database_path=copied["content_analysis"],
        )
        sandbox_runtime = RuntimeKnowledgeRepository(copied["runtime"])
        sandbox_rules = GameRuleRepository(copied["rules"])
        sandbox_center = GuideCenterService(
            sandbox_accounts,
            sandbox_knowledge,
            sandbox_runtime,
            sandbox_rules,
            sandbox_analysis,
        )
        sandbox_guide_engine = GuideDecisionEngine(
            sandbox_center,
            sandbox_accounts,
            sandbox_runtime,
            v4_root=v4_root if v4_root.exists() else None,
        )
        sandbox_facts = ActivityFactStore(sandbox_analysis)
        sandbox_recommendation = ActivityRecommendationEngine(
            sandbox_accounts, sandbox_analysis
        )
        detail_service = DailyActivityService(
            sandbox_facts, sandbox_recommendation, sandbox_guide_engine
        )
        ghost_fact = sandbox_facts.find_exact("DAILY_GHOST")
        exact_chain: dict[str, Any] = {
            "activity_code": "DAILY_GHOST",
            "fact_found": bool(ghost_fact),
            "database_mode": "ISOLATED_COPY",
            "engine_class": "GuideDecisionEngine",
        }
        if ghost_fact:
            links = sandbox_facts.list_guide_links(str(ghost_fact["activity_id"]))
            exact_chain["activity_id"] = ghost_fact["activity_id"]
            exact_chain["guide_links"] = links
            detail = detail_service.get_activity_detail(
                str(ghost_fact["activity_id"]), group_id=group_id, target_date=today
            )
            exact_chain.update(
                {
                    "document_id": str(
                        (detail.get("guide_link") or {}).get("guide_document_id") or ""
                    ),
                    "guide_match_verified": bool(detail.get("guide_match_verified")),
                    "v4_guide_called": bool(detail.get("v4_guide_called")),
                    "account_recommendation": detail.get("account_recommendation") or {},
                }
            )

    after = {name: audit_database(path) for name, path in databases.items()}
    protected_changes: list[str] = []
    for name in databases:
        before_tables = before[name]["tables"]
        after_tables = after[name]["tables"]
        for table in sorted(set(before_tables) | set(after_tables)):
            if name == "analysis" and table in ALLOWED_ANALYSIS_TABLES:
                continue
            if before_tables.get(table) != after_tables.get(table):
                protected_changes.append(f"{name}.{table}")

    account_tables = after["accounts"]["tables"]
    result = {
        "generated_at": now.isoformat(timespec="seconds"),
        "windows_date": today.isoformat(),
        "backup_root": str(backup_root),
        "database_before": before,
        "database_after": after,
        "backup_audit": backup_audit,
        "all_database_integrity_ok": all(row["integrity"] == "ok" for row in after.values()),
        "protected_table_changes": protected_changes,
        "accounts_asset_registry_count": account_tables.get("asset_registry", {}).get("count"),
        "rule_sync": rule_sync,
        "fact_seed": fact_seed,
        "schedule_sync": schedule_sync,
        "schedule_rule_count": len(schedule_store.list_rules()),
        "facts_before_update": facts_before_update,
        "facts_after_update": len(fact_store.list_facts()),
        "daily_update": update,
        "reminder": reminder,
        "exact_chain": exact_chain,
        "final_pass": (
            all(row["integrity"] == "ok" for row in after.values())
            and not protected_changes
            and bool(reminder.get("today"))
        ),
    }
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (artifacts / "daily_activity_v2_latest_acceptance.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(output)
    print(json.dumps({
        "final_pass": result["final_pass"],
        "schedule_rules": result["schedule_rule_count"],
        "facts_before": result["facts_before_update"],
        "facts_after": result["facts_after_update"],
        "today": [row["activity_name"] for row in reminder.get("today") or []],
        "tomorrow_high": [
            row["activity_name"] for row in reminder.get("tomorrow_high_reward") or []
        ],
        "protected_changes": protected_changes,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
