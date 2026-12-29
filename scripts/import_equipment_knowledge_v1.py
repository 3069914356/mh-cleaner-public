from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mh_growth_assistant.equipment_knowledge import EquipmentKnowledgeService


PRODUCTION = ROOT / "data" / "production"
SOURCE = Path(r"C:\Users\Administrator\Desktop\60-120级装备名称及属性.docx")
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_资料库.sqlite3",
)
RULE_DB_NAME = "梦幻账号成长投资助手_游戏规则库.sqlite3"
ALLOWED_RULE_TABLES = {
    "game_rule_meta",
    "equipment_knowledge_imports",
    "equipment_knowledge_items",
    "equipment_knowledge_attributes",
    "equipment_knowledge_rules",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"blob_sha256": hashlib.sha256(value).hexdigest(), "size": len(value)}
    return value


def table_digest(connection: sqlite3.Connection, table: str) -> dict[str, Any]:
    rows = connection.execute(f'SELECT * FROM "{table}"').fetchall()
    payload = [
        [json_safe(value) for value in row]
        for row in rows
    ]
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return {
        "count": len(payload),
        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def inspect_database(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        tables = [
            str(row[0]) for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            "path": str(path),
            "file_sha256": sha256(path),
            "size": path.stat().st_size,
            "integrity_check": integrity,
            "tables": {table: table_digest(connection, table) for table in tables},
        }
    finally:
        connection.close()


def backup_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_connection = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    target_connection = sqlite3.connect(target)
    try:
        source_connection.backup(target_connection)
        target_connection.commit()
    finally:
        target_connection.close()
        source_connection.close()
    check = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
    try:
        if str(check.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise RuntimeError(f"备份完整性失败：{target}")
    finally:
        check.close()


def restore_all(backup_dir: Path, paths: list[Path]) -> None:
    production_resolved = PRODUCTION.resolve()
    for destination in paths:
        resolved = destination.resolve()
        if resolved.parent != production_resolved:
            raise RuntimeError(f"拒绝恢复非正式数据目录：{resolved}")
        source = backup_dir / destination.name
        source_connection = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
        destination_connection = sqlite3.connect(destination)
        try:
            source_connection.backup(destination_connection)
            destination_connection.commit()
        finally:
            destination_connection.close()
            source_connection.close()


def main() -> int:
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    database_paths = [PRODUCTION / name for name in DATABASE_NAMES]
    missing = [str(path) for path in database_paths if not path.is_file()]
    if missing:
        raise RuntimeError("正式数据库不完整：" + "；".join(missing))

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = ROOT / "data" / "backups" / "production" / f"equipment-knowledge-v1-{stamp}"
    artifact_dir = ROOT / "artifacts" / f"equipment_knowledge_v1_{stamp}"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    before = {path.name: inspect_database(path) for path in database_paths}
    if any(row["integrity_check"] != "ok" for row in before.values()):
        raise RuntimeError("正式写入前数据库完整性检查失败")
    for path in database_paths:
        backup_sqlite(path, backup_dir / path.name)

    import_result: dict[str, Any] = {}
    restored = False
    try:
        service = EquipmentKnowledgeService(PRODUCTION / RULE_DB_NAME)
        import_result = service.import_reviewed_docx(SOURCE)
        after = {path.name: inspect_database(path) for path in database_paths}
        if any(row["integrity_check"] != "ok" for row in after.values()):
            raise RuntimeError("正式写入后数据库完整性检查失败")

        protected_changes: list[str] = []
        for name in DATABASE_NAMES:
            before_tables = before[name]["tables"]
            after_tables = after[name]["tables"]
            for table in sorted(set(before_tables).intersection(after_tables)):
                if name == RULE_DB_NAME and table in ALLOWED_RULE_TABLES:
                    continue
                if before_tables[table] != after_tables[table]:
                    protected_changes.append(f"{name}.{table}")
        if protected_changes:
            raise RuntimeError("检测到受保护表变化：" + "；".join(protected_changes))

        rule_db = PRODUCTION / RULE_DB_NAME
        connection = sqlite3.connect(f"file:{rule_db.as_posix()}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            knowledge_counts = {
                "import_batches": int(connection.execute("SELECT COUNT(*) FROM equipment_knowledge_imports").fetchone()[0]),
                "items": int(connection.execute("SELECT COUNT(*) FROM equipment_knowledge_items WHERE rule_status='CONFIRMED'").fetchone()[0]),
                "distinct_names": int(connection.execute("SELECT COUNT(DISTINCT item_name) FROM equipment_knowledge_items WHERE rule_status='CONFIRMED'").fetchone()[0]),
                "attributes": int(connection.execute("SELECT COUNT(*) FROM equipment_knowledge_attributes").fetchone()[0]),
                "rules": int(connection.execute("SELECT COUNT(*) FROM equipment_knowledge_rules WHERE rule_status='CONFIRMED'").fetchone()[0]),
            }
            level_counts = {
                str(row["equipment_level"]): int(row["amount"])
                for row in connection.execute(
                    "SELECT equipment_level, COUNT(*) amount FROM equipment_knowledge_items GROUP BY equipment_level ORDER BY equipment_level"
                ).fetchall()
            }
        finally:
            connection.close()

        accounts_before = before["梦幻账号成长投资助手.sqlite3"]["tables"]
        accounts_after = after["梦幻账号成长投资助手.sqlite3"]["tables"]
        result = {
            "task": "装备基础属性知识库正式导入V1",
            "executed_at": datetime.now().isoformat(timespec="seconds"),
            "source": {
                "path": str(SOURCE),
                "sha256": sha256(SOURCE),
                "size": SOURCE.stat().st_size,
                "review_status": "USER_CONFIRMED",
            },
            "backup_dir": str(backup_dir),
            "backup_readable_count": len(database_paths),
            "import_result": import_result,
            "knowledge_counts": knowledge_counts,
            "level_counts": level_counts,
            "database_before": before,
            "database_after": after,
            "database_integrity_ok": all(row["integrity_check"] == "ok" for row in after.values()),
            "protected_table_changes": protected_changes,
            "protected_account_tables_unchanged": True,
            "account_snapshots_before_after": {
                "before": accounts_before.get("account_snapshots"),
                "after": accounts_after.get("account_snapshots"),
            },
            "asset_registry_before_after": {
                "before": accounts_before.get("asset_registry"),
                "after": accounts_after.get("asset_registry"),
            },
            "investment_records_before_after": {
                "before": accounts_before.get("investment_records"),
                "after": accounts_after.get("investment_records"),
            },
            "restored": restored,
        }
        artifact = artifact_dir / "formal_import_audit.json"
        artifact.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        latest = ROOT / "artifacts" / "equipment_knowledge_v1_latest_audit.json"
        shutil.copy2(artifact, latest)
        print(json.dumps({
            "artifact": str(artifact),
            "backup_dir": str(backup_dir),
            "knowledge_counts": knowledge_counts,
            "level_counts": level_counts,
            "asset_registry_count": (accounts_after.get("asset_registry") or {}).get("count"),
            "protected_table_changes": protected_changes,
            "database_integrity_ok": True,
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception:
        restore_all(backup_dir, database_paths)
        restored = True
        raise


if __name__ == "__main__":
    raise SystemExit(main())

