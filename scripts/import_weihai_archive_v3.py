from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import traceback

from mh_growth_assistant.knowledge_repository import KnowledgeRepository
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.weihai_archive_v3 import WeihaiArchiveV3Service, sha256_file


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = (
    Path.home() / "AppData" / "Local" / "梦幻账号成长投资助手" / "data" / "production"
)
DEFAULT_BACKUP_DIR = Path.home() / "Desktop" / "梦幻西游知识库备份"
DEFAULT_LATEST_DIR = Path.home() / "Desktop" / "最新的账号属性，只有三个账号"

DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
)


def _hash(path: Path) -> str:
    return sha256_file(path)


def _integrity(path: Path) -> str:
    with sqlite3.connect(path) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def _tables(path: Path) -> dict[str, int]:
    with sqlite3.connect(path) as connection:
        names = [
            str(row[0]) for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        output: dict[str, int] = {}
        for name in names:
            try:
                output[name] = int(connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            except sqlite3.DatabaseError:
                continue
        return output


def _asset_baseline(database: Path) -> dict[str, object]:
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        registry = [
            dict(row) for row in connection.execute(
                "SELECT asset_id, asset_type, origin_key, status, current_account_id, state_fingerprint "
                "FROM asset_registry ORDER BY asset_id"
            )
        ]
        history = [
            dict(row) for row in connection.execute(
                "SELECT asset_event_id, asset_id, event_type, from_account_id, to_account_id, snapshot_id "
                "FROM asset_history_events ORDER BY asset_event_id"
            )
        ]
        investments = [
            dict(row) for row in connection.execute(
                "SELECT * FROM investment_records ORDER BY investment_id"
            )
        ]
    return {"registry": registry, "history": history, "investments": investments}


def _database_audit(data_dir: Path) -> dict[str, object]:
    rows: dict[str, object] = {}
    for name in DATABASE_NAMES:
        path = data_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"正式数据库缺失：{path}")
        rows[name] = {
            "path": str(path), "sha256": _hash(path), "integrity": _integrity(path),
            "tables": _tables(path),
        }
    return rows


def _sqlite_backup(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_connection, sqlite3.connect(target) as target_connection:
        source_connection.backup(target_connection)
    if _integrity(target) != "ok":
        raise RuntimeError(f"备份完整性失败：{target}")


def _restore_all(backup_dir: Path, data_dir: Path) -> None:
    for name in DATABASE_NAMES:
        source = backup_dir / name
        target = data_dir / name
        if source.is_file():
            shutil.copy2(source, target)


def _knowledge_counts(database: Path) -> dict[str, int]:
    wanted = (
        "knowledge_documents", "personal_documents", "personal_document_sources",
        "model_design_documents", "model_design_rule_references",
    )
    tables = _tables(database)
    return {name: int(tables.get(name, 0)) for name in wanted}


def _main_counts(database: Path) -> dict[str, int]:
    wanted = (
        "account_groups", "accounts", "account_snapshots", "account_current_states",
        "asset_registry", "asset_current_states", "asset_history_events",
        "investment_records", "data_lineage_records", "account_history_events",
    )
    tables = _tables(database)
    return {name: int(tables.get(name, 0)) for name in wanted}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--backup-source", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--latest-source", type=Path, default=DEFAULT_LATEST_DIR)
    parser.add_argument("--group-id", type=int, default=2)
    parser.add_argument("--preview-only", action="store_true")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifact_dir = ROOT / "artifacts" / f"weihai_archive_v3_{stamp}"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    output_path = artifact_dir / "acceptance.json"
    latest_output = ROOT / "artifacts" / "weihai_archive_v3_latest.json"

    main_database = data_dir / DATABASE_NAMES[0]
    knowledge_database = data_dir / "梦幻账号成长投资助手_资料库.sqlite3"
    content_analysis_database = data_dir / "梦幻账号成长投资助手_资料分析库.sqlite3"
    repository = GrowthRepository(main_database)
    knowledge = KnowledgeRepository(
        knowledge_database, content_analysis_database_path=content_analysis_database
    )
    service = WeihaiArchiveV3Service(
        repository, knowledge, data_dir / "weihai_archive_v3_originals"
    )
    preview = service.preview(
        backup_dir=args.backup_source, latest_dir=args.latest_source, group_id=args.group_id
    )
    preview_path = artifact_dir / "prewrite_preview.json"
    preview_path.write_text(
        json.dumps(preview.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.preview_only:
        result = {
            "status": "PREVIEW_ONLY", "pass": True, "preview": preview.as_dict(),
            "preview_path": str(preview_path),
        }
        output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        latest_output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "pass": True, "preview_only": True, "document_count": len(preview.documents),
            "account_count": len(preview.accounts), "latest_matches": list(preview.latest_matches),
            "preview": str(preview_path),
        }, ensure_ascii=False, indent=2))
        return 0

    backup_dir = data_dir.parent / "backups" / f"weihai-archive-v3-{stamp}"
    pre_audit = _database_audit(data_dir)
    pre_main = _main_counts(main_database)
    pre_knowledge = _knowledge_counts(knowledge_database)
    pre_assets = _asset_baseline(main_database)
    for name in DATABASE_NAMES:
        _sqlite_backup(data_dir / name, backup_dir / name)
    backup_readable = all(_integrity(backup_dir / name) == "ok" for name in DATABASE_NAMES)
    result: dict[str, object] = {}
    rolled_back = False
    error = ""
    try:
        result = service.apply(preview)
        post_audit = _database_audit(data_dir)
        post_main = _main_counts(main_database)
        post_knowledge = _knowledge_counts(knowledge_database)
        post_assets = _asset_baseline(main_database)
        asset_registry_unchanged = pre_assets["registry"] == post_assets["registry"]
        asset_history_unchanged = pre_assets["history"] == post_assets["history"]
        investments_unchanged = pre_assets["investments"] == post_assets["investments"]
        all_integrity_ok = all(
            str(row["integrity"]) == "ok" for row in post_audit.values()
        )
        safety = {
            "backup_readable": backup_readable,
            "all_nine_integrity_ok": all_integrity_ok,
            "accounts_unchanged": pre_main["accounts"] == post_main["accounts"],
            "snapshot_delta": post_main["account_snapshots"] - pre_main["account_snapshots"],
            "expected_snapshot_delta": 6,
            "asset_registry_unchanged": asset_registry_unchanged,
            "asset_history_unchanged": asset_history_unchanged,
            "investments_unchanged": investments_unchanged,
            "archive_file_count": len(list((data_dir / "weihai_archive_v3_originals").rglob("*.*"))),
        }
        passed = (
            backup_readable and all_integrity_ok and safety["accounts_unchanged"]
            and safety["snapshot_delta"] == 6 and asset_registry_unchanged
            and asset_history_unchanged and investments_unchanged
            and int(result.get("document_count") or 0) == len(preview.documents)
            and int(result.get("account_count") or 0) == 6
        )
        if not passed:
            raise RuntimeError("正式导入后安全断言失败，准备恢复整套9库备份")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        _restore_all(backup_dir, data_dir)
        rolled_back = True
        post_audit = _database_audit(data_dir)
        post_main = _main_counts(main_database)
        post_knowledge = _knowledge_counts(knowledge_database)
        safety = {
            "backup_readable": backup_readable,
            "all_nine_integrity_ok": all(
                str(row["integrity"]) == "ok" for row in post_audit.values()
            ),
            "accounts_unchanged": pre_main["accounts"] == post_main["accounts"],
            "snapshot_delta": post_main["account_snapshots"] - pre_main["account_snapshots"],
            "expected_snapshot_delta": 0,
            "asset_registry_unchanged": pre_assets["registry"] == _asset_baseline(main_database)["registry"],
            "asset_history_unchanged": pre_assets["history"] == _asset_baseline(main_database)["history"],
            "investments_unchanged": pre_assets["investments"] == _asset_baseline(main_database)["investments"],
        }
        passed = False

    final_payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "pass": bool(passed), "rolled_back": rolled_back, "error": error,
        "data_dir": str(data_dir), "backup_dir": str(backup_dir),
        "source_backup_dir": str(args.backup_source.resolve()),
        "source_latest_dir": str(args.latest_source.resolve()),
        "preview_path": str(preview_path), "preview": preview.as_dict(),
        "result": result, "pre_audit": pre_audit, "post_audit": post_audit,
        "pre_main_counts": pre_main, "post_main_counts": post_main,
        "pre_knowledge_counts": pre_knowledge, "post_knowledge_counts": post_knowledge,
        "safety": safety,
    }
    output_path.write_text(json.dumps(final_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_output.write_text(json.dumps(final_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "pass": bool(passed), "rolled_back": rolled_back,
        "document_count": int(result.get("document_count") or 0),
        "account_count": int(result.get("account_count") or 0),
        "snapshot_delta": safety.get("snapshot_delta"),
        "asset_registry_unchanged": safety.get("asset_registry_unchanged"),
        "asset_history_unchanged": safety.get("asset_history_unchanged"),
        "investments_unchanged": safety.get("investments_unchanged"),
        "backup_dir": str(backup_dir), "artifact": str(output_path),
        "error": error.splitlines()[0] if error else "",
    }, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

