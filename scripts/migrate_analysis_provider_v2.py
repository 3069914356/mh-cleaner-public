from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.data_environment import DATABASE_FILENAMES


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def backup_sqlite(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{source.resolve().as_posix()}?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def integrity(path: Path) -> str:
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
        return str(connection.execute("PRAGMA integrity_check").fetchone()[0])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", type=Path, required=True)
    parser.add_argument("--backup-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    production = args.production.resolve()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = args.backup_root.resolve() / f"provider-v2-{stamp}"
    paths = {name: production / filename for name, filename in DATABASE_FILENAMES.items()}
    before = {name: {"sha256": sha(path), "integrity": integrity(path)} for name, path in paths.items()}
    for name, path in paths.items():
        backup_sqlite(path, backup / path.name)

    analysis_path = paths["analysis"]
    try:
        repository = AnalysisRepository(analysis_path)
        profiles = repository.list_model_profiles()
        key_checks = []
        for row in profiles:
            key_checks.append({
                "profile": row["profile_name"],
                "provider": row["provider_name"],
                "model": row["model_name"],
                "api_key_decryptable": bool(repository.get_model_api_key(int(row["current_version_id"]))),
            })
        after = {name: {"sha256": sha(path), "integrity": integrity(path)} for name, path in paths.items()}
        unchanged = {
            name: before[name]["sha256"] == after[name]["sha256"]
            for name in paths if name != "analysis"
        }
        if not all(row["integrity"] == "ok" for row in after.values()) or not all(unchanged.values()):
            raise RuntimeError("迁移后数据库完整性或非分析库哈希校验失败")
        payload = {
            "status": "COMMITTED",
            "backup": str(backup),
            "before": before,
            "after": after,
            "non_analysis_databases_unchanged": unchanged,
            "profiles": key_checks,
            "provider_credentials": len(repository.list_provider_credentials()),
        }
    except Exception as exc:
        for path in paths.values():
            shutil.copy2(backup / path.name, path)
        payload = {"status": "ROLLED_BACK", "backup": str(backup), "error": str(exc)}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["status"] == "COMMITTED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
