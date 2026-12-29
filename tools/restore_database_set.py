from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from prepare_workbuddy_formal_import import identify_databases, logical_database_hash


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", required=True)
    parser.add_argument("--backup", required=True)
    args = parser.parse_args()
    production_root = Path(args.production).resolve()
    backup_root = Path(args.backup).resolve()
    production = identify_databases(production_root)
    backup = identify_databases(backup_root)
    if set(production) != set(backup) or len(production) != 7:
        raise RuntimeError("恢复集合不是同一套7库")
    results = {}
    for key in sorted(production):
        target = production[key].resolve()
        source = backup[key].resolve()
        if target.parent != production_root:
            raise RuntimeError(f"恢复目标越界：{target}")
        with sqlite3.connect(source) as source_connection:
            with sqlite3.connect(target) as target_connection:
                source_connection.backup(target_connection)
                target_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        with sqlite3.connect(target) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        matched = logical_database_hash(target) == logical_database_hash(source)
        if integrity.lower() != "ok" or not matched:
            raise RuntimeError(f"恢复后校验失败：{key}")
        results[key] = {"integrity": integrity, "logical_matched": matched}
    print(json.dumps({"restored": True, "database_count": 7, "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
