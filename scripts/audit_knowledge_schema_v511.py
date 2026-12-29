from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3


ROOT = Path(__file__).resolve().parents[1]
USER_ROOT = Path.home() / "AppData" / "Local" / "梦幻账号成长投资助手"
USER_PRODUCTION = USER_ROOT / "data" / "production"
KNOWLEDGE_NAME = "梦幻账号成长投资助手_资料库.sqlite3"
DATABASE_NAMES = (
    "梦幻账号成长投资助手.sqlite3",
    KNOWLEDGE_NAME,
    "梦幻账号成长投资助手_分析库.sqlite3",
    "梦幻账号成长投资助手_导入库.sqlite3",
    "梦幻账号成长投资助手_资料分析库.sqlite3",
    "梦幻账号成长投资助手_实时知识库.sqlite3",
    "梦幻账号成长投资助手_游戏规则库.sqlite3",
    "梦幻账号成长投资助手_等级生态库.sqlite3",
    "梦幻账号成长投资助手_公式库.sqlite3",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit_database(path: Path) -> dict:
    if not path.is_file():
        return {"path": str(path), "exists": False}
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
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
        schema_version = None
        if "knowledge_meta" in tables:
            row = connection.execute(
                "SELECT value FROM knowledge_meta WHERE key='schema_version'"
            ).fetchone()
            schema_version = int(row[0]) if row else None
    return {
        "path": str(path),
        "exists": True,
        "size": path.stat().st_size,
        "sha256": sha256(path),
        "integrity": integrity,
        "schema_version": schema_version,
        "table_count": len(tables),
        "tables": tables,
        "table_counts": counts,
    }


def backup_knowledge(source: Path) -> dict:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = USER_ROOT / "data" / "backups" / f"knowledge-schema-v511-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)
    destination = backup_dir / KNOWLEDGE_NAME
    source_uri = f"file:{source.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(source_uri, uri=True) as source_connection:
        with sqlite3.connect(destination) as destination_connection:
            source_connection.backup(destination_connection)
    result = audit_database(destination)
    if result.get("integrity") != "ok":
        raise RuntimeError("知识库备份完整性检查失败")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("pre", "post"), required=True)
    args = parser.parse_args()

    user_knowledge = USER_PRODUCTION / KNOWLEDGE_NAME
    seeds = {
        "installed_seed": Path(r"C:\Program Files\梦幻账号成长投资助手\seed_data\production") / KNOWLEDGE_NAME,
        "release_seed": ROOT / "release" / "梦幻账号成长投资助手" / "seed_data" / "production" / KNOWLEDGE_NAME,
        "project_production": ROOT / "data" / "production" / KNOWLEDGE_NAME,
    }
    databases = {name: audit_database(USER_PRODUCTION / name) for name in DATABASE_NAMES}
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": args.phase,
        "user_production": str(USER_PRODUCTION),
        "knowledge": audit_database(user_knowledge),
        "backup": backup_knowledge(user_knowledge) if args.phase == "pre" else None,
        "seeds": {key: audit_database(path) for key, path in seeds.items()},
        "databases": databases,
        "database_count": len(databases),
        "all_databases_integrity_ok": all(
            row.get("integrity") == "ok" for row in databases.values()
        ),
    }
    payload["pass"] = bool(
        payload["knowledge"].get("schema_version") == 3
        and payload["knowledge"].get("integrity") == "ok"
        and payload["all_databases_integrity_ok"]
        and (args.phase != "pre" or (payload["backup"] or {}).get("integrity") == "ok")
    )
    output = ROOT / "artifacts" / f"knowledge_schema_v511_{args.phase}_audit.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pass": payload["pass"], "output": str(output), "backup": (payload.get("backup") or {}).get("path")}, ensure_ascii=False))
    return 0 if payload["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
